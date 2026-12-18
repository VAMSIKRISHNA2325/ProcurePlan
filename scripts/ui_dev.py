"""Live, seeded UI development environment on its own ports and database.

Never touches the demonstration app (localhost:3140) or its database. Everything it creates is disposable and lives
in the database `procureplan_ui_disposable` and `.runtime/ui-dev/` (ignored by git).

    python scripts/ui_dev.py up [--completed]   migrate and seed the database, start the API (127.0.0.1:8001),
                                                the notification worker and `next dev` (http://localhost:3150)
    python scripts/ui_dev.py status             show the processes and credentials location
    python scripts/ui_dev.py down               stop everything (data is kept)
    python scripts/ui_dev.py reset [--completed]  stop, drop the database and local state, then `up`
    python scripts/ui_dev.py shot --as customer --path /workspace [--widths 1440,390] [--out DIR] [--name NAME]

`--completed` also imports the verified simulated completed case (a COMPLETED project with every record type) so
later-stage screens can be viewed with real data. Credentials: `.runtime/ui-dev/credentials.json`. Seeded accounts
are the participants of scripts/seed.py (customer, reviewer, contractor-1..5, supplier-1..6); sign in at /login
or let `shot` do it.
"""

from pathlib import Path
import argparse
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.dev import PYTHON, disposable, private_environment
from sqlalchemy.engine import make_url
import psycopg
from psycopg import sql

STATE = ROOT / ".runtime" / "ui-dev"
API_PORT = 8001
WEB_PORT = 3150
DATABASE = "procureplan_ui_disposable"
ORIGIN = f"http://localhost:{WEB_PORT}"
CREDENTIALS = STATE / "credentials.json"
PIDS = STATE / "pids.json"


def environment():
    private_environment()
    target = make_url(os.environ["DATABASE_URL"]).set(database=DATABASE)
    url = target.render_as_string(hide_password=False)
    disposable(url, True)
    env = {
        **os.environ,
        "DATABASE_URL": url,
        "APP_ORIGIN": ORIGIN,
        "ENVIRONMENT": "development",
        "UPLOAD_DIR": str(STATE / "uploads"),
        "PYTHONPATH": str(ROOT / "apps/api"),
        "API_INTERNAL_URL": f"http://127.0.0.1:{API_PORT}",
        "NEXT_TELEMETRY_DISABLED": "1",
    }
    return env, target


def admin_connection(target):
    admin = target.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    return psycopg.connect(admin, autocommit=True)


def ensure_database(target):
    with admin_connection(target) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (DATABASE,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))


def read_pids():
    return json.loads(PIDS.read_text()) if PIDS.exists() else {}


def alive(pid):
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def spawn(name, args, env, cwd):
    log = open(STATE / f"{name}.log", "ab")
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
    process = subprocess.Popen(
        [str(a) for a in args],
        cwd=cwd,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        creationflags=flags,
    )
    return process.pid


def kill(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        os.kill(pid, 15)


def wait_for(url, seconds, label):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=10) as reply:
                if reply.status < 500:
                    return
        except urllib.error.HTTPError as error:
            if error.code < 500:
                return
        except Exception:
            pass
        time.sleep(1.5)
    raise SystemExit(f"{label} did not become ready at {url}; see {STATE}")


def seed_command(completed):
    """Runs inside a subprocess whose environment already points at the disposable database."""
    from app.core.db import SessionLocal
    from scripts.seed import seed

    password = secrets.token_urlsafe(18)
    with SessionLocal() as db:
        records = seed(db, password)
    if records.get("existing"):
        print("already seeded")
        return
    payload = {"label": "SIMULATED UI DEVELOPMENT ONLY", "origin": ORIGIN, "password": password, "participants": records}
    if completed:
        from scripts.seed_completed import import_completed

        with SessionLocal() as db:
            payload["completed"] = import_completed(db, password)
    STATE.mkdir(parents=True, exist_ok=True)
    CREDENTIALS.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("seeded")


def completed_command():
    from app.core.db import SessionLocal
    from scripts.seed_completed import import_completed

    credentials = json.loads(CREDENTIALS.read_text())
    with SessionLocal() as db:
        result = import_completed(db, credentials["password"])
    if not result.get("existing"):
        credentials["completed"] = result
        CREDENTIALS.write_text(json.dumps(credentials, indent=2), encoding="utf-8")
    print("completed case ready")


def up(args):
    env, target = environment()
    STATE.mkdir(parents=True, exist_ok=True)
    pids = read_pids()
    if any(alive(pid) for pid in pids.values()):
        print("Already running; use `status` or `down` first.")
        return 1
    ensure_database(target)
    subprocess.run(
        [str(PYTHON), "-m", "alembic", "-c", "apps/api/alembic.ini", "upgrade", "head"], cwd=ROOT, env=env, check=True
    )
    flag = ["--completed"] if args.completed else []
    subprocess.run([str(PYTHON), str(Path(__file__)), "_seed", *flag], cwd=ROOT, env=env, check=True)
    if args.completed and CREDENTIALS.exists() and "completed" not in json.loads(CREDENTIALS.read_text()):
        subprocess.run([str(PYTHON), str(Path(__file__)), "_completed"], cwd=ROOT, env=env, check=True)
    api = spawn(
        "api",
        [PYTHON, "-m", "uvicorn", "app.main:app", "--app-dir", "apps/api", "--host", "127.0.0.1", "--port", API_PORT],
        env,
        ROOT,
    )
    worker = spawn("worker", [PYTHON, "-m", "app.worker"], env, ROOT / "apps/api")
    web = spawn(
        "web",
        ["node", ROOT / "apps/web/node_modules/next/dist/bin/next", "dev", "--webpack", "--hostname", "127.0.0.1", "--port", WEB_PORT],
        env,
        ROOT / "apps/web",
    )
    PIDS.write_text(json.dumps({"api": api, "worker": worker, "web": web}), encoding="utf-8")
    wait_for(f"http://127.0.0.1:{API_PORT}/api/v1/ready", 90, "API")
    wait_for(f"{ORIGIN}/login", 240, "Web")
    print(f"UI development environment ready: {ORIGIN}  (API 127.0.0.1:{API_PORT}, database {DATABASE})")
    print(f"Credentials: {CREDENTIALS}")
    return 0


def down(_args=None):
    pids = read_pids()
    for name, pid in pids.items():
        if alive(pid):
            kill(pid)
            print(f"stopped {name} ({pid})")
    if PIDS.exists():
        PIDS.unlink()
    return 0


def status(_args=None):
    pids = read_pids()
    if not pids:
        print("not running")
    for name, pid in pids.items():
        print(f"{name}: {'running' if alive(pid) else 'stopped'} (pid {pid})")
    print(f"origin {ORIGIN}; credentials {CREDENTIALS if CREDENTIALS.exists() else '(none yet)'}")
    return 0


def reset(args):
    down()
    _, target = environment()
    with admin_connection(target) as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(DATABASE)))
    for name in ("credentials.json", "pids.json"):
        (STATE / name).unlink(missing_ok=True)
    return up(args)


def shot(args):
    from playwright.sync_api import sync_playwright

    credentials = json.loads(CREDENTIALS.read_text())
    slug = args.role
    if slug.startswith("completed-"):
        raise SystemExit("Use a seeded slug such as customer, reviewer, contractor-1 or supplier-1")
    person = credentials["participants"][slug]
    out = Path(args.out) if args.out else STATE / "shots"
    out.mkdir(parents=True, exist_ok=True)
    name = args.name or (slug + args.path.strip("/").replace("/", "-") or slug)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            for width in [int(w) for w in args.widths.split(",")]:
                context = browser.new_context(viewport={"width": width, "height": args.height})
                page = context.new_page()
                role = "reviewer" if person["role"] == "admin" else person["role"]
                page.goto(f"{ORIGIN}/login?role={role}&next=%2Fworkspace", wait_until="networkidle")
                page.get_by_label("Work email", exact=True).fill(person["email"])
                page.get_by_label("Password").fill(credentials["password"])
                page.get_by_role("button", name="Sign in", exact=True).click()
                page.wait_for_url("**/workspace")
                chooser = page.get_by_role("combobox", name="Choose assigned workspace")
                if chooser.count():
                    chooser.select_option(person["membership_id"])
                    page.wait_for_url("**/workspace")
                page.goto(f"{ORIGIN}{args.path}", wait_until="networkidle")
                target = out / f"{name}-{width}.png"
                page.screenshot(path=str(target), full_page=not args.viewport)
                print(target)
                context.close()
        finally:
            browser.close()
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("up", "reset"):
        item = sub.add_parser(name)
        item.add_argument("--completed", action="store_true")
    sub.add_parser("down")
    sub.add_parser("status")
    item = sub.add_parser("shot")
    item.add_argument("--as", dest="role", required=True)
    item.add_argument("--path", default="/workspace")
    item.add_argument("--widths", default="1440")
    item.add_argument("--height", type=int, default=900)
    item.add_argument("--out")
    item.add_argument("--name")
    item.add_argument("--viewport", action="store_true", help="capture only the viewport, not the full page")
    internal = sub.add_parser("_seed")
    internal.add_argument("--completed", action="store_true")
    sub.add_parser("_completed")
    args = parser.parse_args(argv)
    if args.command == "_seed":
        seed_command(args.completed)
        return 0
    if args.command == "_completed":
        completed_command()
        return 0
    return {"up": up, "down": down, "status": status, "reset": reset, "shot": shot}[args.command](args)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
