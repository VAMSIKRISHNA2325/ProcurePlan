"""Cross-platform project operations. Destructive operations default to refusal."""

from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import urllib.request
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
COMPOSE = ["docker", "compose", "--env-file", str(ROOT / ".env"), "-f", str(ROOT / "infra/compose.yml")]


def run(args, cwd=ROOT, **kwargs):
    return subprocess.run([str(v) for v in args], cwd=cwd, check=True, **kwargs)


def private_environment():
    os.environ.setdefault("PYTHONPATH", str(ROOT / "apps/api"))
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text().splitlines():
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key, value)


def disposable(url, acknowledged):
    name = urlsplit(url.replace("postgresql+psycopg", "postgresql")).path.lstrip("/")
    if not acknowledged or not name.endswith(("_test", "_disposable")):
        raise ValueError("Refusing destructive operation: use --disposable and a database ending _test or _disposable")
    if os.environ.get("ENVIRONMENT", "development") == "production":
        raise ValueError("Refusing destructive operation in production")
    return name


def ensure_environment():
    """Create per-laptop configuration without replacing existing local secrets."""
    env = ROOT / ".env"
    if not env.exists():
        web_port = int(os.environ.get("WEB_PORT", "3140"))
        postgres_port = int(os.environ.get("POSTGRES_PORT", "55432"))
        if not all(1 <= port <= 65535 for port in (web_port, postgres_port)):
            raise ValueError("WEB_PORT and POSTGRES_PORT must be valid TCP ports")
        origin = os.environ.get("APP_ORIGIN", f"http://localhost:{web_port}")
        parsed = urlsplit(origin)
        if (parsed.scheme != "http" or parsed.hostname not in {"localhost", "127.0.0.1"}
                or parsed.port != web_port or parsed.username or parsed.password
                or parsed.path not in {"", "/"} or parsed.query or parsed.fragment):
            raise ValueError("Local startup requires APP_ORIGIN=http://localhost:WEB_PORT (or 127.0.0.1)")
        secret = secrets.token_urlsafe(36)
        env.write_text(
            f"POSTGRES_PASSWORD={secret}\nPOSTGRES_PORT={postgres_port}\n"
            f"DATABASE_URL=postgresql+psycopg://procureplan:{secret}@127.0.0.1:{postgres_port}/procureplan_dev\n"
            f"APP_ORIGIN={origin.rstrip('/')}\nWEB_PORT={web_port}\nENVIRONMENT=development\nUPLOAD_DIR=.runtime/uploads\n",
            encoding="utf-8",
        )
    return env


def bootstrap():
    ensure_environment()
    run(["uv", "sync", "--locked"])
    run(["npm.cmd" if os.name == "nt" else "npm", "ci", "--no-fund", "--no-audit"], cwd=ROOT / "apps/web")
    print("Dependencies installed. Private configuration is .env")


def start():
    """Start a complete V2 demo using only host Python's standard library and Docker."""
    ensure_environment()
    private_environment()
    if os.environ.get("ENVIRONMENT") == "production":
        raise ValueError("Demo startup is unavailable in production")
    run(COMPOSE + ["up", "-d", "--build", "--wait", "--wait-timeout", "180"])
    api = COMPOSE + ["exec", "-T", "api", "python"]
    run(api + ["scripts/import_v2_demo.py", "--import", "--credentials-out", "/app/.runtime/start-credentials.json"])
    run(api + ["scripts/update_v2_punjab_demo.py", "--apply"])
    result = run(COMPOSE + ["exec", "-T", "api", "cat", "/app/.runtime/start-credentials.json"],
                 capture_output=True, text=True, encoding="utf-8")
    credentials = json.loads(result.stdout)
    accounts = credentials.get("v2", {}).get("accounts", [])
    if (len(accounts) != 84 or {row.get("role") for row in accounts} !=
            {"customer", "contractor", "supplier", "observer"}):
        raise ValueError("Startup did not return the complete simulated V2 account roster")
    destination = ROOT / ".runtime" / "local-credentials.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(credentials, indent=2), encoding="utf-8")
    os.replace(temporary, destination)
    origin = os.environ.get("APP_ORIGIN", "http://localhost:3140")
    smoke(origin)
    print(f"Platform ready: {origin.rstrip('/')}/login")
    print("V2 demo logins: .runtime/local-credentials.json (v2.accounts)")


def doctor():
    failures = []
    for name, args in [
        ("Python", [str(PYTHON), "--version"]),
        ("Node", ["node", "--version"]),
        ("Docker", ["docker", "version", "--format", "{{.Server.Version}}"]),
    ]:
        try:
            run(args)
        except (OSError, subprocess.CalledProcessError):
            failures.append(name)
    print("Missing/unavailable: " + ", ".join(failures) if failures else "Runtime checks passed")
    return bool(failures)


def smoke(origin):
    for path in ["/api/v1/health", "/api/v1/ready", "/", "/login"]:
        with urllib.request.urlopen(origin.rstrip("/") + path, timeout=15) as response:
            if response.status != 200:
                raise RuntimeError(f"Smoke failed: {path}")
        print(f"PASS {path}")


def backup(directory):
    """Operator must quiesce writes; compose service stop gives a DB/file checkpoint."""
    destination = Path(directory).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("Backup destination must be empty")
    destination.mkdir(parents=True, exist_ok=True)
    run(COMPOSE + ["stop", "api", "worker"])
    try:
        checkpoint = run(
            COMPOSE + ["run", "--rm", "--no-deps", "-T", "api", "python", "scripts/recovery_probe.py", "inventory"],
            capture_output=True,
        )
        # The stdout payload contains counts and hashes only, never credentials.
        (destination / "checkpoint.json").write_text(
            json.dumps(json.loads(checkpoint.stdout), indent=2), encoding="utf-8"
        )
        with (destination / "database.dump").open("wb") as target:
            run(
                COMPOSE + ["exec", "-T", "postgres", "pg_dump", "-U", "procureplan", "-d", "procureplan_dev", "-Fc"],
                stdout=target,
            )
        with (destination / "evidence.tar").open("wb") as target:
            run(
                COMPOSE
                + [
                    "run",
                    "--rm",
                    "--no-deps",
                    "-T",
                    "--entrypoint",
                    "tar",
                    "api",
                    "-cf",
                    "-",
                    "-C",
                    "/private/evidence",
                    ".",
                ],
                stdout=target,
            )
        files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in destination.iterdir() if p.is_file()}
        (destination / "manifest.json").write_text(
            json.dumps(
                {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "files": files,
                    "checkpoint": "api/worker stopped",
                    "database": "procureplan_dev",
                },
                indent=2,
            )
        )
    finally:
        run(COMPOSE + ["start", "api", "worker"])
    print(f"Checkpoint backup written to {destination}")


def restore(directory, target_url, acknowledged):
    private_environment()
    name = disposable(target_url, acknowledged)
    source = Path(directory).resolve()
    manifest = json.loads((source / "manifest.json").read_text())
    for filename, expected in manifest["files"].items():
        if Path(filename).name != filename or hashlib.sha256((source / filename).read_bytes()).hexdigest() != expected:
            raise ValueError("Backup hash mismatch")
    target = urlsplit(target_url.replace("postgresql+psycopg", "postgresql"))
    if target.hostname not in {"127.0.0.1", "localhost"} or target.port != 55432 or target.username != "procureplan":
        raise ValueError("Initial restore adapter accepts only this local isolated PostgreSQL container")
    run(COMPOSE + ["exec", "-T", "postgres", "createdb", "-U", "procureplan", name])
    with (source / "database.dump").open("rb") as dump:
        run(
            COMPOSE
            + [
                "exec",
                "-T",
                "postgres",
                "pg_restore",
                "-U",
                "procureplan",
                "-d",
                name,
                "--no-owner",
                "--exit-on-error",
            ],
            stdin=dump,
        )
    # Evidence restores into a new isolated workspace directory; never replace
    # live evidence. Filter archive members before extracting.
    import tarfile

    output = ROOT / ".runtime" / "restores" / name
    output.mkdir(parents=True, exist_ok=False)
    with tarfile.open(source / "evidence.tar") as archive:
        archive.extractall(output, filter="data")
    print(f"Restored isolated database {name}; evidence at {output}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=[
            "doctor",
            "bootstrap",
            "start",
            "up",
            "down",
            "migrate",
            "seed-demo",
            "seed-v2",
            "seed-completed",
            "test",
            "acceptance",
            "backup",
            "restore",
            "smoke",
            "build",
            "admin",
            "reset-link",
        ],
    )
    parser.add_argument("--disposable", action="store_true")
    parser.add_argument("--target-url")
    parser.add_argument("--path")
    parser.add_argument("--origin", default="http://localhost:3140")
    parser.add_argument("--email")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--pack")
    parser.add_argument("--credentials-out")
    parser.add_argument("--database-name")
    args = parser.parse_args(argv)
    os.chdir(ROOT)
    private_environment()
    match args.command:
        case "doctor":
            return int(doctor())
        case "bootstrap":
            bootstrap()
        case "start":
            start()
        case "up":
            run(COMPOSE + ["up", "-d", "--build"])
        case "down":
            run(COMPOSE + ["down"])
        case "migrate":
            run([PYTHON, "-m", "alembic", "-c", "apps/api/alembic.ini", "upgrade", "head"])
        case "seed-demo":
            run([PYTHON, "scripts/seed.py"])
        case "seed-v2":
            command_args = [PYTHON, "scripts/import_v2_demo.py"]
            if args.pack:
                command_args += ["--pack", args.pack]
            if args.credentials_out:
                command_args += ["--credentials-out", args.credentials_out]
            command_args += ["--dry-run" if args.dry_run else "--import"]
            environment = os.environ.copy()
            if args.database_name:
                if not re.fullmatch(r"[a-z0-9_]{1,63}", args.database_name):
                    raise ValueError("A test database name must use lowercase letters, digits or underscores")
                target_url = environment["DATABASE_URL"].rsplit("/", 1)[0] + "/" + args.database_name
                disposable(target_url, True)
                environment["DATABASE_URL"] = target_url
            run(command_args, env=environment)
        case "seed-completed":
            run([PYTHON, "scripts/seed_completed.py"])
        case "test":
            run([PYTHON, "scripts/prepare_test_database.py"])
            run(
                [
                    PYTHON,
                    "-m",
                    "pytest",
                    "tests/unit",
                    "tests/integration",
                    "-q",
                    "--junitxml=trackers/evidence/backend-final.xml",
                    "-p",
                    "no:cacheprovider",
                ]
            )
        case "acceptance":
            run([PYTHON, "scripts/prepare_test_database.py"])
            os.environ["PROCUREPLAN_BROWSER_TESTS"] = "1"
            os.environ["PROCUREPLAN_BROWSER_URL"] = args.origin
            smoke(args.origin)
            run(
                [
                    PYTHON,
                    "-m",
                    "pytest",
                    "tests/integration/test_acceptance.py",
                    "tests/e2e",
                    "-q",
                    "--junitxml=trackers/evidence/acceptance-final.xml",
                    "-p",
                    "no:cacheprovider",
                ]
            )
        case "build":
            run([PYTHON, "-m", "ruff", "check", "apps/api", "scripts", "tests"])
            run(["npm.cmd" if os.name == "nt" else "npm", "run", "typecheck"], cwd=ROOT / "apps/web")
            run(["npm.cmd" if os.name == "nt" else "npm", "run", "build"], cwd=ROOT / "apps/web")
        case "smoke":
            smoke(args.origin)
        case "backup":
            backup(
                args.path or str(ROOT / ".runtime" / "backups" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
            )
        case "restore":
            if not args.path or not args.target_url:
                raise ValueError("restore requires --path and --target-url")
            restore(args.path, args.target_url, args.disposable)
        case "admin" | "reset-link":
            if not args.email:
                raise ValueError("--email required")
            run([PYTHON, "scripts/admin_operator.py", args.command, "--email", args.email])
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Command failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
