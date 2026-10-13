# ProcurePlan Solar

Working local application: Next.js/TypeScript, authoritative FastAPI, PostgreSQL, SQLAlchemy/Alembic, pure decision engines and Docker Compose. All demonstration records are labelled simulated. The original PRD and planning kit remain in `docs/source` and `README_START_HERE.md`.

From this directory with Python, uv, Node and Docker Desktop available:

```powershell
python scripts/dev.py bootstrap
python scripts/dev.py doctor
python scripts/dev.py up
python scripts/dev.py seed-demo
python scripts/dev.py seed-completed
python scripts/dev.py smoke
```

Open http://localhost:3140. Generated local participant credentials are in `.runtime/demo-credentials.json`; keep that ignored file private. Choose an assigned workspace after signing in. The completed academic case has separate credentials in `.runtime/completed-demo-credentials.json`. All changes use the API and PostgreSQL, including private evidence, approvals and immutable calculation snapshots.

```powershell
python scripts/dev.py test
python scripts/dev.py acceptance
python scripts/dev.py build
python scripts/dev.py backup
```

Acceptance includes the real browser journey and requires the running, seeded local app plus Playwright Chromium (`.venv\Scripts\python -m playwright install chromium`). Integration tests use an explicitly disposable database and never reset the demo database. Backup captures the Compose database and matching private evidence while API/worker writes are stopped. See the [operator guide](docs/OPERATOR_GUIDE.md) for isolated restore, administrator bootstrap, reset tokens and production preparation.

The [role guide](docs/USER_GUIDE.md), [demo script](docs/DEMO_SCRIPT.md), [technical design](docs/TECHNICAL_DESIGN.md), [calculation specification](docs/CALCULATION_SPEC.md), [API](docs/openapi.json) and [test evidence](trackers/TEST_EVIDENCE.md) document the application. [Limitations](docs/LIMITATIONS.md) distinguish academic defaults, unmeasured participant/field outcomes and external hosting work. Release status is recorded in `trackers/SESSION_HANDOFF.md`; a working local app is not a claim of hosted deployment.
