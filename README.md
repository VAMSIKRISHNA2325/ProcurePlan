# ProcurePlan Solar

Run the working V2 platform on another laptop with **Docker Desktop/Compose** and
**Python 3.10 or newer**. Docker installs the pinned API, web and PostgreSQL dependencies;
the normal startup does not need host Node.js, npm, uv or a separate PostgreSQL install.
All demo accounts and procurement data are simulated academic examples.

## Get the working branch

The working V2 application is on `feat/procureplan-v2-marketplace`. GitHub's default
`main` branch is an older version. Clone the working branch explicitly:

```powershell
git clone --branch feat/procureplan-v2-marketplace --single-branch https://github.com/Rahul-Paliwal27/ProcurePlan.git
cd ProcurePlan
```

For an existing clone, first save any local work, then select and update that branch:

```powershell
git fetch origin
git switch feat/procureplan-v2-marketplace
git pull --ff-only
```

If downloading a ZIP from GitHub, select `feat/procureplan-v2-marketplace` before
downloading and extract it before running the command below.

### If this laptop cloned a fork

Pulling from a fork does not fetch updates from the working source repository. Save local
work first, then run these PowerShell commands to obtain the corrected feature branch
directly from the working source repository, regardless of where `origin` points:

```powershell
git fetch https://github.com/Rahul-Paliwal27/ProcurePlan.git feat/procureplan-v2-marketplace
git show-ref --verify --quiet refs/heads/feat/procureplan-v2-marketplace
if ($LASTEXITCODE -eq 0) {
    git switch feat/procureplan-v2-marketplace
} else {
    git switch -c feat/procureplan-v2-marketplace FETCH_HEAD
}
git pull --ff-only https://github.com/Rahul-Paliwal27/ProcurePlan.git feat/procureplan-v2-marketplace
python scripts/dev.py start
```

If `--ff-only` reports diverged history, preserve that work and use a fresh clone
from the working source repository instead of resetting or overwriting the fork. If this
is your own fork and you want to publish the updated feature branch there too, run
`git push origin feat/procureplan-v2-marketplace` after the successful fast-forward.

The working source is `Rahul-Paliwal27/ProcurePlan`. Its GitHub fork-network parent,
`VAMSIKRISHNA2325/ProcurePlan`, currently has the older `main` and should not be
substituted for the source URL in these commands. See the [portability audit](docs/PORTABILITY_AUDIT.md).

## Start the platform

Start Docker Desktop in Linux containers mode, open a terminal in this folder and run:

```powershell
python scripts/dev.py start
```

On Windows, `py -3 scripts/dev.py start` also works. On macOS/Linux, use
`python3 scripts/dev.py start` if that is the installed Python command.

The first run needs internet access to download container images and dependencies.
The command creates a new local `.env`, builds the application, applies migrations,
imports the bundled V2 demo accounts/catalog, applies Punjab demo locations and checks
health/readiness/login. Repeating it preserves existing `.env`, accounts, passwords
and saved projects. The original private source package is not required.

Open **http://localhost:3140/login**. Select Customer, Contractor, Supplier or Admin.
Use a matching account from **`.runtime/local-credentials.json` → `v2.accounts`**,
which startup writes for this laptop. Admin uses an account with role `observer`.
The published `.runtime/demo-credentials.json` and `v2-import-test-credentials.json`
also contain the supplied V2 demo logins; their older legacy account/project IDs
and dated disposable environments do not represent this laptop's database.

The bundled [portable fixture](fixtures/V2_DEMO.md) supplies 84 V2 accounts, five
project categories, 42 equipment items, 172 BOM rules and 504 supplier offers.
Customers can create a project, generate its BOM and invite eligible contractors.
The workflow continues through supplier sourcing, acceptance/bidding, customer award,
engineering approval, scheduling, purchase orders and delivery/inspection.

## Restart, stop and check

```powershell
python scripts/dev.py start
python scripts/dev.py smoke
python scripts/dev.py down
```

`down` preserves database and evidence volumes. Keep `.env` with those local volumes;
deleting or replacing its database password does not change the existing database
password. `.env`, generated environment files and `.runtime/local-credentials.json`
are excluded from Git. Docker data stays on the laptop where it was created.

Git includes the application, migrations, dependency locks and required demo datasets.
It does not copy another laptop's saved PostgreSQL projects, uploads or history.
Transferring that exact state requires the [backup/restore procedure](docs/OPERATOR_GUIDE.md),
not copying `.runtime` or credentials alone.

## Troubleshooting

- **Docker connection error:** start Docker Desktop and wait until its engine is ready.
- **Missing catalog/accounts:** confirm the working branch and run `python scripts/dev.py start`.
- **Stale containers after pulling:** run `python scripts/dev.py start` again; it uses
  `docker compose up --build` and waits for the rebuilt services, then reapplies
  migrations and the idempotent V2 import. Restarting an old container alone does
  not rebuild source changes.
- **Wrong password/workspace:** use `v2.accounts` in `.runtime/local-credentials.json`
  and select the corresponding role card.
- **Port already in use:** stop the other local service, or configure matching
  `WEB_PORT`/`APP_ORIGIN` and `POSTGRES_PORT` in `.env` before starting.
- **Startup error:** inspect `docker compose --env-file .env -f infra/compose.yml logs --tail 80 migrate api web`.

For host development/testing, install Python 3.13, uv and Node 24, then use
`python scripts/dev.py bootstrap` and `doctor`. Legacy `seed-demo` is optional and
creates a separate V1 case; it is not the V2 startup command. See the
[operator guide](docs/OPERATOR_GUIDE.md), [user guide](docs/USER_GUIDE.md) and
[current verification evidence](trackers/TEST_EVIDENCE.md).
