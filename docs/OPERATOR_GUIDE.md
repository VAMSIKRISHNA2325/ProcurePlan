# ProcurePlan Solar operator guide

This guide describes the current local academic application. Commands are run from the repository root. Execution results belong in [the evidence register](../trackers/TEST_EVIDENCE.md); writing a command here does not establish that it passed. Use [the release checklist](RELEASE_CHECKLIST.md) before declaring `LOCAL_READY` or `HOSTED_READY`.

## Install and start the Compose application

For the portable V2 demo, clone branch `feat/procureplan-v2-marketplace`, start Docker
Desktop and run `python scripts/dev.py start` with host Python 3.10+. That command uses
only Python's standard library and Docker: it generates local configuration, builds
the stack, migrates PostgreSQL, imports tracked `fixtures/v2_demo`, applies Punjab
demo locations and writes `.runtime/local-credentials.json`. Host Node/npm/uv and the
private original package are unnecessary for this route. It preserves existing data
and configuration. GitHub's older default `main` is not the current V2 branch.

The commands below install optional host development/test dependencies and the
separate legacy V1 demo. For normal V2 use, follow the root README's single `start` command.

Install Git, Docker with Compose v2, uv **0.11.26**, and Node **24.x** with npm. Python **3.13.14** is the application interpreter selected by `.python-version`; `uv sync` installs it when necessary. The command wrapper can be invoked with an existing Python 3.10+ interpreter. CI and the web image select Node **24.21.0**; the inspected Windows host used **24.13.1**. Exact libraries and container references are recorded in [BUILD_MANIFEST.json](BUILD_MANIFEST.json).

```text
python scripts/dev.py bootstrap
python scripts/dev.py doctor
python scripts/dev.py up
python scripts/dev.py migrate
python scripts/dev.py seed-demo
python scripts/dev.py smoke --origin http://localhost:3140
```

`bootstrap` creates a private `.env` with a randomly generated PostgreSQL password only when `.env` is absent, then installs `uv.lock` and `apps/web/package-lock.json`. Existing configuration is preserved. Existing shell environment variables take precedence over `.env`; inspect variable names privately if a command reaches an unexpected database. Never print connection strings or commit `.env`.

`up` builds API and web images and starts PostgreSQL, migrations, API, notification worker, web, and the same-origin proxy. PostgreSQL readiness gates migrations; successful migrations gate API and worker startup. The proxy is exposed only at `http://localhost:3140`; PostgreSQL is bound to `127.0.0.1:55432`. The API is reached through `/api/v1`, not an additional public port. Use the exact `APP_ORIGIN` when signing in: `localhost` and `127.0.0.1` are different origins.

The explicit `migrate` step is idempotent and runs the host Alembic client against the configured database. Compose also runs migrations at startup. `seed-demo` refuses production and writes the first generated credentials to ignored `.runtime/demo-credentials.json`. It labels all sample organizations and projects as simulated. Repeating it preserves existing records and credentials; it does not reset a demonstration. If the credential file has been lost, use the reset procedure below.

```text
docker compose --env-file .env -f infra/compose.yml ps
docker compose --env-file .env -f infra/compose.yml logs --tail 100 migrate api worker proxy
python scripts/dev.py down
```

`down` stops and removes containers while preserving the database and evidence volumes. Do not add `-v` when retaining a demonstration or audit history. Restart with `up`, run `smoke`, and compare previously recorded project IDs, revisions, released orders and file hashes before marking restart durability verified.

## Configuration and persistence

| Variable | Local use |
| --- | --- |
| `POSTGRES_PASSWORD` | Generated Compose database credential. |
| `POSTGRES_PORT` | Local PostgreSQL host port, default 55432; Compose keeps its internal port 5432. |
| `DATABASE_URL` | Host SQLAlchemy URL; bootstrap selects `procureplan_dev` at port 55432. Compose uses its internal PostgreSQL hostname. |
| `TEST_DATABASE_URL` | Optional separate disposable PostgreSQL target for tests; name must end in `_test` or `_disposable`. |
| `APP_ORIGIN` | Exact browser origin; default `http://localhost:3140`. HTTPS enables secure session cookies. |
| `WEB_PORT` | Compose proxy port; default 3140. |
| `ENVIRONMENT` | Local default `development`; simulated seed and disposable restore reject `production`. |
| `UPLOAD_DIR` | Host default `.runtime/uploads`; Compose overrides this to `/private/evidence`. |
| `MAX_UPLOAD_BYTES` | API file limit; default 26214400 bytes (25 MiB, displayed as 25 MB). Browser forms read `/api/v1/documents/policy`. If changed, update the proxy request cap to allow multipart overhead; shipped Nginx configurations use 27m. |
| `API_INTERNAL_URL` | Next.js rewrite target; set before the frontend build. Host default `http://127.0.0.1:8000`; web image uses `http://api:8000`. |
| `MAINTENANCE` | API write guard for planned maintenance; coordinate this with all writers and the worker. |

Compose stores domain data in the `pgdata` volume and private uploaded files in the `evidence` volume. Host development uses `.runtime/uploads` instead. These file stores are different: do not switch between a host API and a container API against the same database without reconciling the referenced files. Neither browser storage nor exported CSV files are a substitute for PostgreSQL and private evidence.

Generated `.env`, `.runtime`, reset tokens, credentials, database backups and logs are ignored. Restrict their filesystem access and encrypt off-host backups. General logs must omit session/reset tokens, passwords, query strings and commercial payloads. Share only reviewed simulated evidence.

## Build and verification

Create the disposable integration database once, after PostgreSQL is healthy:

```text
docker compose --env-file .env -f infra/compose.yml exec -T postgres createdb -U procureplan procureplan_test
python scripts/dev.py build
python scripts/dev.py test
```

If `procureplan_test` already exists, reuse it. The test fixtures migrate and truncate the disposable target; they never use an ordinary database name. Tests derive `procureplan_test` from `DATABASE_URL` unless `TEST_DATABASE_URL` is supplied. Do not run integration suites concurrently against one database. `build` runs Ruff, TypeScript checking, and the production Next.js build; `test` runs unit and PostgreSQL integration tests, including the complete AS-01–AS-15 API journey.

The live browser journey needs an already running local API, production web, PostgreSQL, and the generated private seed credentials. It creates new simulated records in the live demo database; its external API must use a different database from the integration target. Install Chromium and create the artifact directory first.

Windows PowerShell:

```powershell
.venv/Scripts/python.exe -m playwright install chromium
New-Item -ItemType Directory -Force trackers/evidence | Out-Null
$env:PROCUREPLAN_BROWSER_TESTS = "1"
$env:PROCUREPLAN_BROWSER_URL = "http://localhost:3140"
.venv/Scripts/python.exe -m pytest tests/e2e -q
```

Linux:

```bash
.venv/bin/python -m playwright install --with-deps chromium
mkdir -p trackers/evidence
PROCUREPLAN_BROWSER_TESTS=1 PROCUREPLAN_BROWSER_URL=http://localhost:3140 .venv/bin/python -m pytest tests/e2e -q
```

The wrapper also provides `python scripts/dev.py acceptance --origin http://localhost:3140`: it checks live readiness, enables the browser journey, and runs the AS API test plus E2E. Chromium and the private seed are still prerequisites. Check the browser metrics status and pytest result; a skipped browser test is not evidence. Results include `trackers/evidence/browser-metrics.json` and `browser-*.png`; inspect the measured conditions and `not_measured` entries before making performance or accessibility claims.

For a repeatable browser regression after completed-case imports or other demo activity, use `.venv/Scripts/python.exe scripts/verify_browser.py` (Linux: `.venv/bin/python`). It uses already built local API/web images and creates a fresh Compose project on ports 3142/55434 with separate PostgreSQL/evidence volumes, a disposable browser database and private generated credentials. It runs the four-role journey and guided draft/visual checks, then stops its own containers while retaining their volumes for inspection. It never resets the main app. The full mutable fixture expects the original five-contractor/six-supplier seed; additional verified organizations and existing capacity reservations in an actively used demo legitimately change its results.

A read-only check of the actual main customer screen can be run with `PROCUREPLAN_CUSTOMER_GUIDE_CHECKS=1` and `PROCUREPLAN_BROWSER_URL=http://localhost:3140`, selecting `tests/e2e/test_workspaces.py::test_live_guided_customer_draft`. `PROCUREPLAN_BROWSER_CREDENTIALS` can point browser checks to an isolated private credential file; the default remains `.runtime/demo-credentials.json`. Do not print or commit these files. An isolated test endpoint is temporary; the user-facing app remains at port 3140.

## Host development alternative

Use this topology for source iteration only after stopping the Compose API, worker and proxy so that ports and file stores do not overlap. Start only PostgreSQL:

```text
docker compose --env-file .env -f infra/compose.yml up -d postgres
python scripts/dev.py migrate
python scripts/dev.py seed-demo
```

In separate terminals, with `PYTHONPATH=apps/api`, run `.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir apps/api --host 127.0.0.1 --port 8000 --no-access-log` and `.venv/Scripts/python.exe -m app.worker`. On Linux use `.venv/bin/python`. In `apps/web`, run `npm run build` followed by `npm run start` (`npm.cmd` on PowerShell when script execution policy requires it). The API reads `.env`; the worker must receive the same configuration. For frontend development only, `npm run dev` uses the same port. Use a production build for browser performance evidence.

## Administrator and password reset

```text
python scripts/dev.py admin --email operator@example.invalid
python scripts/dev.py reset-link --email account@example.invalid
```

Replace the example address with the authorized account. Administrator bootstrap prompts privately for a password of at least 12 characters and refuses to change an existing account's privileges. It creates an administrator membership; project reviewer assignment is a separate application action. Administrators do not acquire customer PO release authority automatically.

The local reset adapter writes a single-use token to `.runtime/reset-links/<user-id>.txt`, valid for 30 minutes. Deliver it privately as `http://localhost:3140/login?token=<token>` using the configured origin. Do not paste the token into logs or evidence. Resetting the password revokes prior sessions. The public reset request does not disclose whether an account exists. External email delivery is not configured by this local adapter.

## Consistent backup and isolated restore

Use the Compose topology for the supplied backup adapter. Stop any additional host API, worker, scripts or other writers first. The adapter stops Compose API and worker for the database/file checkpoint, dumps `procureplan_dev`, archives the `evidence` volume, writes SHA-256 hashes, and restarts those services in `finally`. A busy host API or another writer would invalidate that checkpoint. The adapter does not archive host `.runtime/uploads`.

```text
python scripts/dev.py backup --path .runtime/backups/evaluation-checkpoint
```

The destination must be empty. Retain `database.dump`, `evidence.tar` and `manifest.json` together. Record the application revision, schema revision, selected database row counts and hashes of referenced uploaded files alongside the checkpoint. A dump alone does not prove recoverability.

Restore into a new local database, never the live target. The adapter requires `--disposable`, a database ending `_test` or `_disposable`, non-production mode, and the local PostgreSQL container at port 55432 with user `procureplan`. It verifies archive hashes, refuses an existing target database, and extracts files into a new `.runtime/restores/<database-name>` directory using a restricted tar filter.

PowerShell example without displaying the connection credential:

```powershell
$restoreSourceUrl = (Get-Content .env | Where-Object { $_ -like "DATABASE_URL=*" } | Select-Object -First 1).Substring(13)
$restoreDatabaseName = "procureplan_restore_" + (Get-Date -Format "yyyyMMddHHmmss") + "_disposable"
$restoreTargetUrl = $restoreSourceUrl -replace "/procureplan_dev$", ("/" + $restoreDatabaseName)
python scripts/dev.py restore --path .runtime/backups/evaluation-checkpoint --target-url $restoreTargetUrl --disposable
```

Keep these variables private. The restore does not switch the running application to the restored data. To evaluate it, launch a separate API with `DATABASE_URL` set to the restored target and `UPLOAD_DIR` to its restored evidence directory, and a separately built web instance with matching `APP_ORIGIN` and `API_INTERNAL_URL`. Compare schema revision, checkpoint row counts, released terms, audit/decision versions and file hashes; verify authenticated document downloads. Record mismatches and retain the live database untouched. The built-in web start script uses port 3140, so an isolated web instance needs an explicit `next start` port or a separate isolated host/container configuration.

Normal restart durability and recovery from a backup are different gates. Periodic backups have a recovery point; this system does not claim zero data loss after total host loss.

## Monitoring, maintenance and rollback

During a demo, monitor `/api/v1/health`, `/api/v1/ready`, container status, API/worker errors, disk and volume usage, database availability and backup age. The administrator's **Operational health** view (`/api/v1/admin/health`) shows database readiness and pending/dead-letter outbox counts; authorized audit views show recorded denials and decisions. Use authorized database/operator access for additional diagnostics. The worker schedules deadline/material-date alerts and delivers in-app notifications; retries are bounded, so investigate failures rather than deleting them. There is no managed external monitoring service in this repository.

Before an upgrade, save a consistent database/files checkpoint, record deployed image identifiers and schema revision, run migrations and role smoke checks in an isolated target, then apply the approved release. Roll back application images only when they are compatible with the current schema. Prefer a forward migration for schema corrections; do not silently downgrade immutable commercial/audit history. Keep audit events, frozen decisions, quote versions, receipts, inspections and exports. No automatic retention deletion policy is configured; approve and document one before handling real organizational data. Rotate operator credentials and review memberships separately from release history.

## CI and hosted handover

[ci.yml](../.github/workflows/ci.yml) configures Linux lint/type checks, locked installs, production frontend build, PostgreSQL 17 migration, and unit/integration tests. A manually requested browser job uses a separate seeded app database, an independent disposable pytest database, a live API/worker and production web. It uploads selected test reports and simulated browser artifacts, never `.env`, generated credentials, reset tokens or the entire `.runtime` directory. The workflow does not publish or deploy. A configured workflow is not a completed CI run.

The action versions and their full commit pins were checked against the official [setup-uv release](https://github.com/astral-sh/setup-uv/releases/tag/v10.3.0), [checkout release](https://github.com/actions/checkout/releases/tag/v7.0.1), [setup-node release](https://github.com/actions/setup-node/releases/tag/v7.1.0), and [upload-artifact release](https://github.com/actions/upload-artifact/releases/tag/v7.0.2). The PostgreSQL service follows the official [GitHub Actions service-container pattern](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers).

Hosted readiness remains pending a named target and deployment authorization. Before a hosted academic release, provide HTTPS and an exact origin, private PostgreSQL, protected persistent evidence, injected secrets, controlled demo access, tested backup destination, monitoring and compatible rollback. Record real hosted smoke results separately. No cloud deployment, real invitation, purchase commitment or participant study is authorized by the simulated demo instructions.


## Completed demo and HTTPS preparation

`python scripts/dev.py seed-completed` adds the versioned, actually completed API acceptance case without resetting existing records. It generates separate private credentials in `.runtime/completed-demo-credentials.json`. This case uses a frozen academic date of2027-03-10; future model dates are simulated, not evidence of physical delivery. Empty drafts and live in-progress cases remain available with the ordinary demo accounts. Repeat imports preserve existing work and passwords.

For an authorized named host, prepare `PUBLIC_ORIGIN` (the exact HTTPS origin), `PUBLIC_BIND`, and a private `TLS_DIR` containing `fullchain.pem` and `privkey.pem`. Validate `docker compose --env-file .env -f infra/compose.yml -f infra/compose.production.yml config --quiet`, then apply that override only on the authorized host. It removes the published database port, enables TLS and secure cookies, and retains private volumes. No certificate, DNS change or public host is provisioned by these files.

Backup also records `checkpoint.json` with table counts and evidence hashes. After an isolated restore, set `DATABASE_URL` and `UPLOAD_DIR` to that disposable database and restored evidence directory, then run `.venv/Scripts/python scripts/recovery_probe.py verify --checkpoint <backup>/checkpoint.json --output trackers/evidence/recovery-final.json`. On Linux use `.venv/bin/python`. It compares inventory before creating any verification sessions, checks historical replay and private downloads, and revokes a disposable restored membership. It refuses the live database.
