"""Run pytest against a private, disposable PostgreSQL database.

Parallel work must not share the default `procureplan_test` database: its fixtures truncate every table and a
session advisory lock serializes whole pytest runs. This helper gives each caller its own database on the
configured local server.

    python scripts/pytest_isolated.py <name> [pytest arguments]    create procureplan_<name>_test if missing, run pytest
    python scripts/pytest_isolated.py <name> --drop                 drop that disposable database

The database name always ends `_test`, so the same refusal rules as scripts/dev.py apply; the development and
demonstration databases are never touched.
"""

from pathlib import Path
import os
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.dev import PYTHON, disposable, private_environment
from sqlalchemy.engine import make_url
import psycopg
from psycopg import sql


def main(argv):
    if len(argv) < 2 or not re.fullmatch(r"[a-z0-9_]{1,40}", argv[1]):
        print(__doc__)
        return 2
    name = f"procureplan_{argv[1]}_test"
    rest = argv[2:]
    private_environment()
    target = make_url(os.environ["DATABASE_URL"]).set(database=name)
    url = target.render_as_string(hide_password=False)
    disposable(url, True)
    admin = target.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False)
    with psycopg.connect(admin, autocommit=True) as conn:
        if rest == ["--drop"]:
            conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))
            print(f"Dropped {name}")
            return 0
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    env = {**os.environ, "TEST_DATABASE_URL": url}
    return subprocess.call([str(PYTHON), "-m", "pytest", "-p", "no:cacheprovider", *rest], cwd=ROOT, env=env)


if __name__ == "__main__":
    sys.exit(main(sys.argv))
