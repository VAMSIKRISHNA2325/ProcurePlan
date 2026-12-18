"""Verify Docker-only startup from the staged Git checkout on fresh isolated data.

No private package, host dependencies or existing database is copied. The caller
must stage the intended source first. Only this run's Compose services are stopped;
its database/evidence volumes and ignored verification artifacts are retained.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
from http.cookiejar import CookieJar
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--web-port", type=int, default=3143)
    parser.add_argument("--postgres-port", type=int, default=55435)
    args = parser.parse_args(argv)
    if args.web_port in {3000, 3140, 3142} or args.postgres_port in {5432, 55432, 55434}:
        raise ValueError("Choose separate verification ports, not the application's usual ports")
    if not all(1024 <= value <= 65535 for value in (args.web_port, args.postgres_port)):
        raise ValueError("Verification ports must be between 1024 and 65535")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S") + "-" + uuid4().hex[:6]
    project = "procureplan-portable-" + stamp
    evidence = ROOT / ".runtime" / "portable-start" / stamp
    checkout = evidence / "checkout"
    checkout.mkdir(parents=True, exist_ok=False)
    origin = f"http://localhost:{args.web_port}"
    transport_origin = f"http://127.0.0.1:{args.web_port}"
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
              "scope": "Staged Git files only; fresh separate Compose project/ports/volumes",
              "compose_project": project, "origin": origin, "transport_origin": transport_origin,
              "screenshots": False,
              "api_fixture_writes": [], "checks": {}}
    secrets_to_hide = []

    def scrub(value):
        env_file = checkout / ".env"
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                key, sep, secret = line.partition("=")
                if sep and ("PASSWORD" in key or "DATABASE_URL" in key) and len(secret) >= 8:
                    secrets_to_hide.append(secret)
        for secret in set(secrets_to_hide):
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

    def api(client, method, path, data=None, csrf=None):
        headers = {"Origin": origin, "Content-Type": "application/json"}
        if csrf:
            headers.update({"X-CSRF-Token": csrf, "Idempotency-Key": str(uuid4())})
        request = urllib.request.Request(transport_origin + "/api/v1" + path, method=method,
                    data=json.dumps(data).encode() if data is not None else None, headers=headers)
        try:
            with client.open(request, timeout=30) as response:
                assert response.status == 200, (method, path, response.status)
                value = json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise RuntimeError(f"{method} {path}: HTTP {error.code}: " +
                               scrub(error.read().decode(errors="replace"))[:1200]) from None
        if method == "POST" and path.startswith("/v2/"):
            record["api_fixture_writes"].append({"method": method, "path": path})
        return value

    def login(account):
        client = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
        identity = api(client, "POST", "/auth/login", {"email": account["email"],
                        "password": account["password"], "intended_role": account["role"]})
        membership = identity["active_membership"]
        assert membership["role"] == account["role"]
        return client, identity["csrf_token"], membership

    def inventory():
        code = """import hashlib,json
from sqlalchemy import func,select
from app.core.db import SessionLocal
from app.models import User,Profile,Project,V2Category,V2Equipment,V2BomRule,V2ContractorCapability,V2SupplierOffer,V2Invitation
with SessionLocal() as db:
    models=(User,Profile,Project,V2Category,V2Equipment,V2BomRule,V2ContractorCapability,V2SupplierOffer,V2Invitation)
    counts={model.__name__:db.scalar(select(func.count()).select_from(model)) for model in models}
    profiles=list(db.scalars(select(Profile)))
    counts['punjab_profiles']=sum(p.data.get('home_region')=='Punjab' and bool(p.data.get('home_district')) for p in profiles)
    counts['users_fingerprint']=hashlib.sha256(json.dumps([(u.id,u.email,u.password_hash) for u in db.scalars(select(User).order_by(User.id))]).encode()).hexdigest()
    print(json.dumps(counts))
"""
        return json.loads(run(compose + ["exec", "-T", "api", "python", "-c", code]))

    stack_attempted = False
    try:
        record["source_commit"] = run(["git", "rev-parse", "HEAD"], cwd=ROOT).strip()
        record["staged_changes"] = run(["git", "diff", "--cached", "--name-only"], cwd=ROOT).splitlines()
        prefix = checkout.as_posix() + "/"
        run(["git", "checkout-index", "--all", "--prefix=" + prefix], cwd=ROOT)
        absent = (".env", ".venv", "apps/web/node_modules", "ProcurePlan_Solar_Codex_Pack")
        assert all(not (checkout / name).exists() for name in absent), "Checkout contains a private/local dependency"
        assert (checkout / "fixtures/v2_demo/manifest.json").is_file(), "Portable demo fixture was not staged"
        record["checks"]["clean_checkout_without_private_pack_or_host_dependencies"] = True
        print("Fresh staged checkout exported without .env, private pack or installed host dependencies.", flush=True)
        stack_attempted = True
        run([sys.executable, "-S", "scripts/dev.py", "start"], log="first-start.log")
        record["checks"]["first_docker_only_start"] = True
        print("Docker-only first startup completed with fresh local configuration.", flush=True)
        for path in ("/api/v1/health", "/api/v1/ready", "/login"):
            with urllib.request.urlopen(transport_origin + path, timeout=30) as response:
                assert response.status == 200
        credentials_path = checkout / ".runtime/local-credentials.json"
        credentials = json.loads(credentials_path.read_text(encoding="utf-8"))
        accounts = credentials["v2"]["accounts"]
        assert len(accounts) == 84
        secrets_to_hide.extend(account["password"] for account in accounts)
        clients, csrf_tokens, memberships = {}, {}, {}
        for role in ("customer", "contractor", "supplier", "observer"):
            account = next(row for row in accounts if row["role"] == role)
            clients[role], csrf_tokens[role], membership = login(account)
            memberships[role] = {"role": membership["role"], "membership_id": membership["id"],
                                 "org_id": membership["org_id"]}
        record["role_logins"] = memberships
        initial = inventory()
        expected = {"User": 84, "Profile": 83, "Project": 0, "V2Category": 5,
                    "V2Equipment": 42, "V2BomRule": 172, "V2ContractorCapability": 75,
                    "V2SupplierOffer": 504, "V2Invitation": 0, "punjab_profiles": 83}
        assert all(initial[key] == value for key, value in expected.items()), initial
        customer, admin = clients["customer"], clients["observer"]
        categories = api(customer, "GET", "/v2/categories")
        assert len(categories) == 5 and len(api(customer, "GET", "/v2/equipment")) == 42
        traffic = api(admin, "GET", "/v2/platform/traffic")
        assert traffic["accounts_by_role"] == {"customer": 10, "contractor": 25, "supplier": 48, "observer": 1}
        for role in ("customer", "contractor", "supplier"):
            assert api(clients[role], "GET", "/v2/profile")["home_region"] == "Punjab"
        record["initial_inventory"] = initial
        record["checks"]["four_role_authentication_catalog_monitoring_and_punjab_profiles"] = True
        payload = {"name": "Simulated portable checkout verification", "category_id": categories[0]["id"],
                   "location": "Amritsar, Simulated verification site", "region": "Punjab",
                   "ac_mw": "0.5", "dc_ac_ratio": "1.2", "site_acres": "2.43",
                   "budget_min_inr": "0", "budget_max_inr": "100000000", "target_duration_days": 180,
                   "tender_response_days": 7, "supplier_response_days": 3, "cost_weight_pct": 40,
                   "quality_weight_pct": 30, "schedule_weight_pct": 20, "risk_weight_pct": 10}
        created = api(customer, "POST", "/v2/projects", payload, csrf_tokens["customer"])
        project_id = created["project_id"]
        detail = api(customer, "GET", f"/v2/projects/{project_id}")
        lines = detail["bom"]["data"]["lines"]
        assert len(lines) >= 30
        shortlist = api(customer, "GET", f"/v2/projects/{project_id}/shortlist")
        assert len(shortlist["top_five"]) == 5
        invited = api(customer, "POST", f"/v2/projects/{project_id}/tender", {
            "org_ids": [row["org_id"] for row in shortlist["top_five"]],
            "reason": "Simulated portable checkout verification", "expected_revision": detail["revision"],
        }, csrf_tokens["customer"])
        chosen = shortlist["top_five"][0]
        account = next(row for row in accounts if row["user_id"] == chosen["external_id"])
        contractor, _, _ = login(account)
        invitations = api(contractor, "GET", "/v2/invitations")
        invitation = next(row for row in invitations if row["project_id"] == project_id)
        matches = api(contractor, "GET", f"/v2/invitations/{invitation['id']}/matches")
        assert len(matches["matches"]) == len(lines)
        assert all(row["eligible_count"] >= 1 for row in matches["matches"])
        record["working_project"] = {"project_id": project_id, "bom_lines": len(lines),
                    "shortlisted_contractors": len(shortlist["top_five"]),
                    "supplier_matched_lines": len(matches["matches"]), "tender_id": invited["tender_id"]}
        before_restart = inventory()
        env_bytes = (checkout / ".env").read_bytes()
        credential_bytes = credentials_path.read_bytes()
        run([sys.executable, "-S", "scripts/dev.py", "start"], log="second-start.log")
        assert (checkout / ".env").read_bytes() == env_bytes
        assert credentials_path.read_bytes() == credential_bytes
        assert inventory() == before_restart
        customer_account = next(row for row in accounts if row["role"] == "customer")
        customer_again, _, _ = login(customer_account)
        retained = api(customer_again, "GET", f"/v2/projects/{project_id}")
        assert retained["bom"]["id"] == detail["bom"]["id"]
        assert all(not (checkout / name).exists() for name in absent[1:])
        record["checks"]["repeat_start_preserves_env_credentials_identities_passwords_and_project"] = True
        record["final_inventory"] = before_restart
        record["credentials_sha256"] = hashlib.sha256(credential_bytes).hexdigest()
        record["status"] = "PASSED"
        print("PASS: four roles, catalog/monitoring/Punjab profiles, BOM/supplier matches and repeat-start preservation.", flush=True)
    except Exception as error:
        record.update(status="FAILED", failure=scrub(str(error)))
        raise
    finally:
        if stack_attempted and (checkout / ".env").is_file():
            try:
                run(compose + ["down"], log="cleanup.log")
                record["isolated_services_stopped_volumes_retained"] = True
            except Exception as error:
                record["status"] = "FAILED"
                record["cleanup_failure"] = scrub(str(error))
        record["finished_at"] = datetime.now(timezone.utc).isoformat()
        (evidence / "verification.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
        print("Verification evidence:", (evidence / "verification.json").relative_to(ROOT), flush=True)
    return 0 if record["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
