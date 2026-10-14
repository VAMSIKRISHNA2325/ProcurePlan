"""Use fresh isolated local Compose data for the mutable four-role browser case."""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")
stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
project = "procureplan-guide-" + stamp
if os.environ.get("ENVIRONMENT") == "production":
    raise ValueError("Browser verification only supports a local non-production environment")
(ROOT / ".runtime").mkdir(exist_ok=True)
secret = secrets.token_urlsafe(36)
env_file = ROOT / ".runtime" / f"{project}.env"
env_file.write_text(
    f"POSTGRES_PASSWORD={secret}\nAPP_ORIGIN=http://localhost:3142\nWEB_PORT=3142\nENVIRONMENT=development\n",
    encoding="utf-8",
)
override = ROOT / ".runtime" / f"{project}.yml"
override.write_text(
    """services:
  postgres:
    ports: !override ["127.0.0.1:55434:5432"]
    environment:
      POSTGRES_DB: procureplan_browser_disposable
  migrate:
    build: !reset null
    image: procureplan-api:latest
    environment:
      DATABASE_URL: postgresql+psycopg://procureplan:${POSTGRES_PASSWORD}@postgres:5432/procureplan_browser_disposable
  api:
    build: !reset null
    image: procureplan-api:latest
    environment:
      DATABASE_URL: postgresql+psycopg://procureplan:${POSTGRES_PASSWORD}@postgres:5432/procureplan_browser_disposable
  worker:
    build: !reset null
    image: procureplan-api:latest
    environment:
      DATABASE_URL: postgresql+psycopg://procureplan:${POSTGRES_PASSWORD}@postgres:5432/procureplan_browser_disposable
  web:
    build: !reset null
    image: procureplan-web:latest
""",
    encoding="utf-8",
)
compose = [
    "docker",
    "compose",
    "-p",
    project,
    "--env-file",
    str(env_file),
    "-f",
    "infra/compose.yml",
    "-f",
    str(override),
]
record = {
    "started_at": datetime.now(timezone.utc).isoformat(),
    "status": "RUNNING",
    "origin": "http://localhost:3142",
    "database": "procureplan_browser_disposable",
    "compose_project": project,
    "scope": "Fresh separate volumes and five-contractor/six-supplier simulated seed; existing main database is not reset",
    "source": "Current local API/web images",
}


def run(args):
    r = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise RuntimeError((r.stdout + r.stderr).replace(secret, "[REDACTED]"))
    return r.stdout


try:
    run(compose + ["up", "-d", "--wait", "--wait-timeout", "120"])
    print("Isolated PostgreSQL/API/worker/web/proxy ready at localhost:3142.", flush=True)
    run(compose + ["exec", "-T", "api", "python", "scripts/seed.py"])
    private = json.loads(run(compose + ["exec", "-T", "api", "cat", "/app/.runtime/demo-credentials.json"]))
    credentials = ROOT / ".runtime" / f"{project}-credentials.json"
    credentials.write_text(json.dumps(private), encoding="utf-8")
    env = os.environ.copy()
    env.update(
        PROCUREPLAN_BROWSER_TESTS="1",
        PROCUREPLAN_BROWSER_URL="http://localhost:3142",
        PROCUREPLAN_BROWSER_CREDENTIALS=str(credentials),
        PYTHONIOENCODING="utf-8",
        PYTHONUTF8="1",
    )
    command = [
        sys.executable,
        "-m",
        "pytest",
        "tests/e2e/test_workspaces.py::test_live_postgresql_role_browser_journey",
        "-q",
        "--junitxml=trackers/evidence/customer-guide-journey.xml",
        "-p",
        "no:cacheprovider",
    ]
    r = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
    output = (r.stdout + r.stderr).replace(secret, "[REDACTED]").replace(private["password"], "[REDACTED]")
    (ROOT / "trackers/evidence/customer-guide-journey.txt").write_text(output, encoding="utf-8")
    print(output[-5000:], flush=True)
    if r.returncode:
        raise RuntimeError("Isolated browser journey failed; see customer-guide-journey.xml/txt")
    record["functional_journey"] = "PASSED"
    env.pop("PROCUREPLAN_BROWSER_TESTS", None)
    env.update(PROCUREPLAN_BROWSER_VISUAL_CHECKS="1", PROCUREPLAN_CUSTOMER_GUIDE_CHECKS="1")
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/e2e/test_workspaces.py::test_live_guided_customer_draft",
            "tests/e2e/test_workspaces.py::test_live_readonly_visual_contrast",
            "-q",
            "--junitxml=trackers/evidence/customer-guide-visual.xml",
            "-p",
            "no:cacheprovider",
        ],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    output = (r.stdout + r.stderr).replace(secret, "[REDACTED]").replace(private["password"], "[REDACTED]")
    (ROOT / "trackers/evidence/customer-guide-visual.txt").write_text(output, encoding="utf-8")
    print(output[-5000:], flush=True)
    if r.returncode:
        raise RuntimeError("Isolated visual/draft checks failed; see customer-guide-visual.xml/txt")
    record["draft_and_visual"] = "PASSED"
    record["status"] = "PASSED"
except Exception as exc:
    record.update(status="FAILED", failure=str(exc).replace(secret, "[REDACTED]"))
    raise
finally:
    try:
        run(compose + ["down"])
        record["isolated_services_stopped_volumes_retained"] = True
    finally:
        record["finished_at"] = datetime.now(timezone.utc).isoformat()
        (ROOT / "trackers/evidence/customer-guide-environment.json").write_text(
            json.dumps(record, indent=2), encoding="utf-8"
        )
