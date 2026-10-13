"""Create a missing, explicitly disposable test database; preserve existing data."""

from pathlib import Path
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.dev import disposable, private_environment
from sqlalchemy.engine import make_url
import psycopg
from psycopg import sql


def main():
    private_environment()
    url = make_url(os.environ["DATABASE_URL"])
    target = make_url(
        os.environ.get("TEST_DATABASE_URL", url.set(database="procureplan_test").render_as_string(hide_password=False))
    )
    name = disposable(target.render_as_string(hide_password=False), True)
    if (target.host, target.port, target.username) != (url.host, url.port, url.username):
        raise ValueError("Test adapter requires the configured database server and user")
    with psycopg.connect(
        target.set(drivername="postgresql", database="postgres").render_as_string(hide_password=False), autocommit=True
    ) as conn:
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    print(f"Disposable test database ready: {name}")


if __name__ == "__main__":
    main()
