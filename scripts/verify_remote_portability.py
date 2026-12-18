"""Start and verify an actual remote clone with isolated Compose data and ports.

Uses only Python's standard library and Git/Docker. No original .env, runtime
files, database or private package is copied. --keep-running permits coordinated
browser/API checks; stop that named project afterward without deleting volumes.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.request
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "https://github.com/Rahul-Paliwal27/ProcurePlan.git"
BRANCH = "feat/procureplan-v2-marketplace"
EXPECTED_CATEGORIES = {
    "Commercial ground mount", "Industrial captive ground mount", "Utility-scale fixed tilt",
    "Utility-scale tracker", "Elevated agrivoltaic ground mount",
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", type=Path)
    parser.add_argument("--web-port", type=int, default=3144)
    parser.add_argument("--postgres-port", type=int, default=55436)
    parser.add_argument("--keep-running", action="store_true")
    args = parser.parse_args(argv)
    if args.web_port in {3000, 3140, 3142, 3143} or args.postgres_port in {5432, 55432, 55434, 55435}:
        raise ValueError("Use independent verification ports")
    if not all(1024 <= port <= 65535 for port in (args.web_port, args.postgres_port)):
        raise ValueError("Invalid verification port")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid4().hex[:6]
    checkout = (args.checkout or ROOT / ".runtime" / "remote-portability" / stamp / "checkout").resolve()
    if not checkout.is_relative_to((ROOT / ".runtime" / "remote-portability").resolve()):
        raise ValueError("Disposable checkout must stay under .runtime/remote-portability")
    evidence = checkout.parent
    evidence.mkdir(parents=True, exist_ok=True)
    project = "procureplan-remote-" + stamp
    origin = f"http://localhost:{args.web_port}"
    transport = f"http://127.0.0.1:{args.web_port}"
    environment = os.environ.copy()
    for key in ("DATABASE_URL", "POSTGRES_PASSWORD", "UPLOAD_DIR", "APP_ORIGIN", "ENVIRONMENT",
                "WEB_PORT", "POSTGRES_PORT", "COMPOSE_PROJECT_NAME"):
        environment.pop(key, None)
    environment.update(COMPOSE_PROJECT_NAME=project, WEB_PORT=str(args.web_port),
                       POSTGRES_PORT=str(args.postgres_port), APP_ORIGIN=origin,
                       ENVIRONMENT="development", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    compose = ["docker", "compose", "--env-file", str(checkout / ".env"), "-p", project,
               "-f", str(checkout / "infra" / "compose.yml")]
    record = {"status": "RUNNING", "started_at": datetime.now(timezone.utc).isoformat(),
              "repository": REPOSITORY, "branch": BRANCH, "compose_project": project,
              "checkout": str(checkout), "origin": origin, "transport_origin": transport,
              "credentials_path": str(checkout / ".runtime" / "local-credentials.json"),
              "scope": "Actual remote clone; fresh local configuration and separate database/evidence volumes"}

    def save():
        (evidence / "verification.json").write_text(json.dumps(record, indent=2), encoding="utf-8")

    def scrub(value):
        env_file = checkout / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                key, sep, secret = line.partition("=")
                if sep and ("PASSWORD" in key or "DATABASE_URL" in key) and len(secret) >= 8:
                    value = value.replace(secret, "[REDACTED]")
        return value

    def run(command, *, cwd=checkout, log=None):
        result = subprocess.run(command, cwd=cwd, env=environment, capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        if log:
            (evidence / log).write_text(scrub(result.stdout + result.stderr), encoding="utf-8")
        if result.returncode:
            raise RuntimeError(scrub(result.stdout + result.stderr)[-6000:])
        return result.stdout

    started = False
    try:
        if not checkout.exists():
            run(["git", "clone", "--single-branch", "--branch", BRANCH, REPOSITORY, str(checkout)],
                cwd=ROOT, log="clone.log")
        assert run(["git", "remote", "get-url", "origin"]).strip() == REPOSITORY
        assert run(["git", "branch", "--show-current"]).strip() == BRANCH
        assert not run(["git", "status", "--porcelain"]).strip(), "Remote checkout must be clean"
        record["source_commit"] = run(["git", "rev-parse", "HEAD"]).strip()
        absent = (".env", ".venv", "apps/web/node_modules", "ProcurePlan_Solar_Codex_Pack",
                  ".runtime/local-credentials.json")
        assert all(not (checkout / name).exists() for name in absent), "Local prerequisite copied into clone"
        record["clean_remote_checkout"] = True
        save()
        print(f"Remote clone {record['source_commit']} ready; starting {project} at {origin}", flush=True)
        started = True
        run([sys.executable, "-S", "scripts/dev.py", "start"], log="startup.log")
        record["startup_standard_library_only"] = True
        for path in ("/api/v1/health", "/api/v1/ready", "/login"):
            with urllib.request.urlopen(transport + path, timeout=30) as response:
                assert response.status == 200
        accounts = json.loads((checkout / ".runtime/local-credentials.json").read_text(encoding="utf-8"))["v2"]["accounts"]
        assert len(accounts) == 84
        logins = []
        for role in ("customer", "contractor", "supplier", "observer"):
            account = next(row for row in accounts if row["role"] == role)
            client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
            request = urllib.request.Request(transport + "/api/v1/auth/login", method="POST",
                data=json.dumps({"email": account["email"], "password": account["password"], "intended_role": role}).encode(),
                headers={"Origin": origin, "Content-Type": "application/json"})
            with client.open(request, timeout=30) as response:
                identity = json.load(response)
            assert identity["active_membership"]["role"] == role
            logins.append({"role": role, "passed": True})
        record["role_logins"] = logins
        code = """import json
from sqlalchemy import func,select,text
from app.core.db import SessionLocal
from app.models import User,Profile,V2Category,V2Equipment,V2BomRule,V2ContractorCapability,V2SupplierOffer
with SessionLocal() as db:
    models=(User,Profile,V2Category,V2Equipment,V2BomRule,V2ContractorCapability,V2SupplierOffer)
    counts={model.__name__:db.scalar(select(func.count()).select_from(model)) for model in models}
    counts['punjab_profiles']=sum(p.data.get('home_region')=='Punjab' and bool(p.data.get('home_district')) for p in db.scalars(select(Profile)))
    rows=[]
    for c in db.scalars(select(V2Category).order_by(V2Category.external_id)):
        rows.append({key:str(getattr(c,key)) for key in ('external_id','name','mount_type','min_ac_mw','max_ac_mw','default_dc_ac_ratio','planning_acres_per_mw_ac','inverter_kw','transformer_mva','typical_min_days','typical_max_days')})
        rows[-1]['bom_rules']=db.scalar(select(func.count()).select_from(V2BomRule).where(V2BomRule.category_id==c.id))
        rows[-1]['contractor_capabilities']=db.scalar(select(func.count()).select_from(V2ContractorCapability).where(V2ContractorCapability.category_id==c.id))
    coverage=db.execute(select(V2SupplierOffer.equipment_id,func.count(func.distinct(V2SupplierOffer.org_id))).group_by(V2SupplierOffer.equipment_id)).all()
    print(json.dumps({'counts':counts,'categories':rows,'supplier_coverage':{'equipment':len(coverage),'minimum':min(n for _,n in coverage),'maximum':max(n for _,n in coverage)},'schema_version':db.scalar(text('SELECT version_num FROM alembic_version'))}))
"""
        inventory = json.loads(run(compose + ["exec", "-T", "api", "python", "-c", code]))
        expected = {"User": 84, "Profile": 83, "V2Category": 5, "V2Equipment": 42,
                    "V2BomRule": 172, "V2ContractorCapability": 75, "V2SupplierOffer": 504, "punjab_profiles": 83}
        assert inventory["counts"] == expected, inventory["counts"]
        assert {row["name"] for row in inventory["categories"]} == EXPECTED_CATEGORIES
        assert all(row["bom_rules"] > 0 and row["contractor_capabilities"] == 15 for row in inventory["categories"])
        assert inventory["supplier_coverage"] == {"equipment": 42, "minimum": 12, "maximum": 12}
        record.update(inventory=inventory, status="PASSED", kept_running=args.keep_running)
        save()
        print("READY " + str(evidence / "verification.json"), flush=True)
    except Exception as error:
        record.update(status="FAILED", failure=scrub(str(error)))
        raise
    finally:
        if started and not (args.keep_running and record["status"] == "PASSED"):
            try:
                run(compose + ["down"], log="cleanup.log")
                record["isolated_services_stopped_volumes_retained"] = True
            except Exception as error:
                record["cleanup_failure"] = scrub(str(error))
        record["finished_at"] = datetime.now(timezone.utc).isoformat()
        save()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
