"""Only an explicitly disposable PostgreSQL database may be reset by tests."""

import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "apps/api"))
sys.path.insert(0, str(ROOT))
from scripts.dev import disposable, private_environment

private_environment()
source_url = os.environ.get("TEST_DATABASE_URL") or os.environ["DATABASE_URL"].rsplit("/", 1)[0] + "/procureplan_test"
disposable(source_url, True)
os.environ["DATABASE_URL"] = source_url
os.environ["ENVIRONMENT"] = "development"
os.environ["APP_ORIGIN"] = "http://localhost:3000"
os.environ["UPLOAD_DIR"] = str(ROOT / ".runtime" / "test-evidence-files")


@pytest.fixture(scope="session")
def database():
    from sqlalchemy import create_engine, text

    engine = create_engine(source_url)
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        assert connection.dialect.name == "postgresql"
        # Separate test invocations must not truncate each other's fixtures.
        connection.execute(text("SELECT pg_advisory_lock(7350149)"))
        try:
            subprocess.run(
                [sys.executable, "-m", "alembic", "-c", "apps/api/alembic.ini", "upgrade", "head"],
                cwd=ROOT,
                env=os.environ.copy(),
                check=True,
            )
            yield engine
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(7350149)"))
    engine.dispose()


@pytest.fixture
def dataset(database):
    from sqlalchemy import text
    from sqlalchemy.orm import Session
    from app.models import Base
    from scripts.seed import seed

    tables = ",".join(f'"{table.name}"' for table in reversed(Base.metadata.sorted_tables))
    with database.begin() as connection:
        connection.execute(text(f"TRUNCATE {tables} CASCADE"))
    with Session(database, expire_on_commit=False) as db:
        values = seed(db, "Only-For-Disposable-Tests123!")
    return values


@pytest.fixture
def client_factory(dataset):
    from fastapi.testclient import TestClient
    from app.main import app

    clients = []

    def create(slug="customer", workspace=True):
        client = TestClient(app, headers={"Origin": "http://localhost:3000"})
        clients.append(client)
        reply = client.post(
            "/api/v1/auth/login", json={"email": dataset[slug]["email"], "password": "Only-For-Disposable-Tests123!"}
        )
        assert reply.status_code == 200, reply.text
        me = reply.json()
        client.headers["X-CSRF-Token"] = me["csrf_token"]
        client.headers["Idempotency-Key"] = str(uuid4())
        if workspace and me["active_membership"] is None:
            reply = client.post("/api/v1/auth/workspace", json={"membership_id": dataset[slug]["membership_id"]})
            assert reply.status_code == 200, reply.text
        return client

    yield create
    for client in clients:
        client.close()
