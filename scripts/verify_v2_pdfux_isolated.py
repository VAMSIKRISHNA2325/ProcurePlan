"""Run PDF/dual-input browser checks against fresh, isolated local Compose data.

The main application and its database are never reset. All credentials, generated
PDFs, screenshots and logs stay under ignored .runtime. Isolated volumes are
retained; only this run's services are stopped on exit.
"""

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / ".runtime" / "pdfux-evidence"
ORIGIN = "http://localhost:3142"
DATABASE = "procureplan_pdfux_disposable"
sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")


def main():
    if os.environ.get("ENVIRONMENT") == "production":
        raise ValueError("PDF/UX verification requires a local non-production environment")
    if not (ROOT / "fixtures" / "v2_demo" / "manifest.json").is_file():
        raise ValueError("The tracked portable V2 fixture is required for this isolated simulated case")
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
    project = "procureplan-pdfux-" + stamp
    secret = secrets.token_urlsafe(36)
    env_file = ROOT / ".runtime" / f"{project}.env"
    override = ROOT / ".runtime" / f"{project}.yml"
    credentials = ROOT / ".runtime" / f"{project}-credentials.json"
    env_file.write_text(
        f"POSTGRES_PASSWORD={secret}\nAPP_ORIGIN={ORIGIN}\nWEB_PORT=3142\nENVIRONMENT=development\n",
        encoding="utf-8",
    )
    # Compose resolves relative bind paths against infra/compose.yml, its first file.
    override.write_text("""services:
  postgres:
    ports: !override ["127.0.0.1:55434:5432"]
    environment:
      POSTGRES_DB: procureplan_pdfux_disposable
  migrate:
    build: !reset null
    image: procureplan-api:latest
    environment:
      DATABASE_URL: postgresql+psycopg://procureplan:${POSTGRES_PASSWORD}@postgres:5432/procureplan_pdfux_disposable
  api:
    build: !reset null
    image: procureplan-api:latest
    environment:
      DATABASE_URL: postgresql+psycopg://procureplan:${POSTGRES_PASSWORD}@postgres:5432/procureplan_pdfux_disposable
  worker:
    build: !reset null
    image: procureplan-api:latest
    environment:
      DATABASE_URL: postgresql+psycopg://procureplan:${POSTGRES_PASSWORD}@postgres:5432/procureplan_pdfux_disposable
  web:
    build: !reset null
    image: procureplan-web:latest
""", encoding="utf-8")
    compose = ["docker", "compose", "-p", project, "--env-file", str(env_file),
               "-f", "infra/compose.yml", "-f", str(override)]
    secrets_to_hide = [secret]

    def scrub(value):
        for private in secrets_to_hide:
            value = value.replace(private, "[REDACTED]")
        return value

    def run(args):
        result = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
        if result.returncode:
            raise RuntimeError(scrub(result.stdout + result.stderr)[-7000:])
        return result.stdout

    phase = os.environ.get("PROCUREPLAN_PDFUX_PHASE", "functional")
    if phase not in {"functional", "finalvisual"}:
        raise ValueError("PROCUREPLAN_PDFUX_PHASE must be functional or finalvisual")
    previous = EVIDENCE / f"{phase}-browser.json"
    if previous.exists():
        earlier = json.loads(previous.read_text(encoding="utf-8"))
        if earlier.get("status") == "FAILED":
            attempts = EVIDENCE / "attempts"
            attempts.mkdir(exist_ok=True)
            (attempts / f"{stamp}-{phase}-previous-browser.json").write_text(
                previous.read_text(encoding="utf-8"), encoding="utf-8")
    record = {"started_at": datetime.now(timezone.utc).isoformat(), "status": "RUNNING",
              "phase": phase, "origin": ORIGIN, "database": DATABASE, "compose_project": project,
              "scope": "Fresh separate volumes/tracked simulated V2 fixture; main application data preserved"}
    try:
        record["source_commit"] = run(["git", "rev-parse", "HEAD"]).strip()
        record["working_changes"] = run(["git", "diff", "--name-only"]).splitlines()
        record["images"] = {name: run(["docker", "image", "inspect", name, "--format", "{{.Id}}"]).strip()
                            for name in ("procureplan-api:latest", "procureplan-web:latest")}
        run(compose + ["up", "-d", "--wait", "--wait-timeout", "150"])
        print("Fresh isolated PDF/UX stack ready at localhost:3142.", flush=True)
        run(compose + ["exec", "-T", "api", "python", "scripts/import_v2_demo.py", "--import"])
        run(compose + ["exec", "-T", "api", "python", "scripts/update_v2_punjab_demo.py", "--apply"])
        private = json.loads(run(compose + ["exec", "-T", "api", "cat", "/app/.runtime/demo-credentials.json"]))
        credentials.write_text(json.dumps(private, indent=2), encoding="utf-8")
        secrets_to_hide.extend(row["password"] for row in private["v2"]["accounts"])
        env = os.environ.copy()
        env.update(PROCUREPLAN_PDFUX_URL=ORIGIN, PROCUREPLAN_PDFUX_CREDENTIALS=str(credentials),
                   PROCUREPLAN_PDFUX_PHASE=phase, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        result = subprocess.run([sys.executable, "scripts/verify_v2_pdfux_browser.py"], cwd=ROOT,
                                env=env, capture_output=True, text=True, encoding="utf-8")
        output = scrub(result.stdout + result.stderr)
        (EVIDENCE / f"{phase}-browser-output.txt").write_text(output, encoding="utf-8")
        print(output[-6000:], flush=True)
        if result.returncode:
            raise RuntimeError("Isolated PDF/UX browser verification failed; private evidence retained")
        record["status"] = "PASSED"
    except Exception as error:
        record.update(status="FAILED", failure=scrub(str(error)))
        raise
    finally:
        try:
            run(compose + ["down"])
            record["isolated_services_stopped_volumes_retained"] = True
        finally:
            record["finished_at"] = datetime.now(timezone.utc).isoformat()
            (EVIDENCE / f"{phase}-environment.json").write_text(json.dumps(record, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
