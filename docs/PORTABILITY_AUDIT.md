# Repository portability audit

## Confirmed causes and correction

The missing New Project categories were an initialization problem. The earlier
default V2 importer read `ProcurePlan_Solar_Codex_Pack`, which was intentionally
ignored by Git and Docker. A clone therefore lacked the canonical category,
equipment, BOM-rule and capability data. Earlier README startup instructions
ran the separate legacy `seed-demo`, which does not initialize V2. GitHub also
opens the older `main` branch by default, while the working application is on
`feat/procureplan-v2-marketplace`.

Commit `121ee6a` corrected the runtime dependency: tracked `fixtures/v2_demo`
contains the 19 canonical CSV tables and manifest required by the existing
importer validation. It preserves supplied IDs, exact file hashes and expected
calculation oracles. The original workbooks/reference package and runtime
archives remain private. `python scripts/dev.py start` creates per-laptop
configuration, builds and starts Docker, migrates PostgreSQL, imports V2,
applies the idempotent Punjab updater and exports actual setup credentials to
ignored `.runtime/local-credentials.json`.

This does not introduce a second category list or change procurement eligibility,
calculations, permissions, versioning, customer PO authority or source acceptance IDs.

## Git and repository checkpoint

The initial audit checkpoint was local and remote feature commit
`121ee6a8edf54b92142b1de01d55bb244b16e4f3`, with no unpushed commits or local
application-source changes. The configured fetch/push remote is
`https://github.com/Rahul-Paliwal27/ProcurePlan.git`.

Live remote inspection showed `main` at
`2bf7677c8906c30d883463c8a1d6cee08c8abcfa`. That branch was not merged or changed.
GitHub public metadata identifies the configured working repository as a fork
of `VAMSIKRISHNA2325/ProcurePlan`; therefore the configured remote should be
described as the **working source repository**, not assumed to be the root of
the GitHub fork network.

The public downstream fork `sharmav-ops/ProcurePlan` was also inspected: at this
checkpoint its feature branch was `121ee6a` and its `main` was `2bf7677`, matching
the configured working repository. It was not stale at this checkpoint. A
different laptop's actual remote/fork URL cannot be inferred without inspecting
that clone. Forks do not automatically receive later commits pushed to another
repository; use the README's explicit source-fetch/update instructions.

The fork-network root `VAMSIKRISHNA2325/ProcurePlan` advertised only `main` at
`2bf7677` during live branch inspection, with no feature branch. The latest
working V2 implementation verified at this checkpoint is therefore on
`Rahul-Paliwal27/ProcurePlan`'s feature branch and its currently synchronized
`sharmav-ops` feature branch, rather than the fork-network root's `main`.

No Git submodules, tracked symbolic links, Git LFS configuration or LFS pointer
objects were found. No tracked file was missing from disk. Personal absolute
paths in historical documentation/evidence are not runtime dependencies.

## Source, assets and Docker coverage

At the checkpoint, tracked source included 31 API application/assets files,
23 web application files, 26 web components, 13 web library files, eight Alembic
migrations, 23 operation/verification scripts, 24 fixture files and seven
infrastructure files. No untracked application source was needed by startup.

| Area | Tracked authoritative implementation and Docker delivery |
| --- | --- |
| UI and role sign-in | `apps/web/app`, `components`, `lib`; the web Dockerfile copies package/lock files and the complete web source, runs `npm ci` and builds Next.js. |
| Identity, permissions, transitions and messaging | `apps/api/app/core`, `modules/identity.py`, `marketplace_v2.py`, `execution_v2.py`, `platform_v2.py`, `workflow.py` and `worker.py`; copied by the API Dockerfile. |
| Models and migrations | `apps/api/app/models.py`, `apps/api/alembic` and all eight migration files; Compose runs `alembic upgrade head` before API/worker startup. The source migration head is `c27d4f7a912b`. |
| Factor Rating, AHP, TOPSIS and allocation | `v2_calculations.py`, `decision/ahp.py`, `ranking.py`, `allocation.py` and related decision modules; NumPy and OR-Tools are pinned server dependencies. |
| CPM and execution | `decision/schedule.py`, `v2_schedule_templates.py`, `modules/execution_v2.py` and the tracked execution page. |
| PDFs and fonts | `pdf_reports.py`, `modules/exports_v2.py`, bundled Noto Sans regular/bold TTFs and OFL license; ReportLab is a pinned runtime dependency. No host font installation is required. |
| Initial directory/catalog | `fixtures/v2_demo`, copied by `COPY fixtures ./fixtures`; default importer and Punjab updater run inside the API container. |
| Dependency definitions | `pyproject.toml`, `uv.lock`, hashed `requirements.lock`, `apps/web/package.json` and `package-lock.json`; Docker base images are pinned by digest. |
| Configuration and startup | `infra/compose.yml`, API/web Dockerfiles, proxy configuration, `infra/env.example`, `scripts/dev.py` and the import/updater scripts. |

A read-only comparison of the original running API container checked all 31
source/font/license files against committed source. There were no content
differences after CRLF normalization; 21 raw hashes differed only because of
Windows line endings. The font binaries matched. The original database also
contained 5 categories, 42 equipment items, 172 BOM rules, 75 contractor
capabilities and 504 supplier offers.

`.dockerignore` excludes `.env`, `.runtime`, the original source package,
dependency installations, caches and historical evidence. It does **not** exclude
the portable fixture or API font assets. The API and web copy instructions cover
their required tracked source. `start` always uses `up --build --wait`, so the
documented update command rebuilds affected images and waits for healthy services.
It does not remove volumes or reset the development database.

## Authoritative category data flow

1. `apps/web/app/marketplace/new/page.tsx` uses the existing customer-authorized
   `useRecords('/v2/categories')` call and renders its returned rows in the
   Category select.
2. Same-origin `/api/v1/v2/categories` in `modules/marketplace_v2.py` reads
   ordered `V2Category` PostgreSQL records. Its response supplies the category
   ID/name, AC capacity limits, default DC/AC ratio, mount type, planning land
   factor and typical minimum duration.
3. Changing the selection updates capacity/default ratio from that response;
   capacity bounds and the displayed mount type also use the same row. Punjab
   district/site configuration is the existing guided customer form.
4. `scripts/import_v2_demo.py` imports `categories.csv` into `V2Category`,
   `equipment.csv` into `V2Equipment`, `bom_rules.csv` into `V2BomRule`,
   `contractor_categories.csv` into `V2ContractorCapability` and
   `supplier_catalog.csv` into `V2SupplierOffer`.
5. Project creation validates category capacity bounds, reads that category's
   saved BOM rules and generates the actual BOM. Shortlisting reads matching
   category capabilities and enforces technical/region/capacity/date/budget
   eligibility before ranking. No frontend fallback masks absent database rows.

| Category | AC capacity MW | DC/AC default | Mount | BOM rules | Distinct contractor capability records |
| --- | --- | --- | --- | --- | --- |
| Commercial ground mount | 0.25–1 | 1.2 | FIXED | 34 | 15 |
| Industrial captive ground mount | 1–5 | 1.2 | FIXED | 34 | 15 |
| Utility-scale fixed tilt | 5–25 | 1.25 | FIXED | 34 | 15 |
| Utility-scale tracker | 5–25 | 1.3 | TRACKER | 35 | 15 |
| Elevated agrivoltaic ground mount | 0.5–5 | 1.15 | ELEVATED | 35 | 15 |

The validated fixture has 10 customer, 25 contractor, 48 supplier and one
monitoring observer account: 84 total. All 42 equipment items have exactly 12
distinct catalog suppliers, totaling 504 offers. These are catalog/coverage
records, not a promise of current eligibility after reservations or for an
impossible required date. The existing Punjab updater idempotently sets the
83 customer/contractor/supplier home profiles; it does not recreate identities,
relax service eligibility or reset account passwords.

## Machine independence and data boundaries

Runtime source inspection found no dependency on `C:\Users\hp`, a personal
Downloads/Desktop folder or a host-specific absolute dataset path. Scripts
resolve the repository root from `__file__`; API/web communication uses the
same-origin proxy and Docker service hostname. Host ports are configurable;
localhost defaults are deliberate local deployment settings, not a username
or directory requirement. The standard-library launcher works from a different
repository directory without a host `.venv`, Node modules, uv or the private pack.

`.runtime` paths used by normal startup are generated output: credential exports,
uploads or evidence. Specialized historical recovery/browser tools may consume
their documented runtime evidence, but are not prerequisites for opening the V2
platform. `.env` is generated locally only when absent. Published demo credentials
remain the already authorized synthetic mechanism; actual environment secrets,
session/reset artifacts, uploads and database dumps remain excluded from Git.

Git recreates application source and initial simulated catalog/accounts. Existing
project history and uploaded files belong to PostgreSQL/evidence volumes and
require the separate operator backup/restore procedure when transferring exact
state. Copying credentials alone cannot recreate those transactions.

## Verification and remaining boundaries

The executed baseline is [EV-29](../trackers/TEST_EVIDENCE.md): clean staged-file
checkout without original `.env`/private pack/host dependencies, four role logins,
strict fixture counts, a 32-line BOM/five-contractor shortlist/supplier matches,
repeat-start preservation and 200 passing Linux unit/PostgreSQL tests. That
baseline used a staged-file export; it is not represented as a direct GitHub clone.

The successor remote-clone/browser/post-award checks for the current request are
recorded in [EV-30](../trackers/TEST_EVIDENCE.md). A real clone from GitHub at
`121ee6a` started with fresh configuration and separate PostgreSQL/evidence volumes.
All five category names/defaults, four roles, catalog counts and current migration
head passed. Actual browser checks passed customer creation, exact inputs, proposal
editing/PDFs, sourcing, confirmation, acceptance/bidding, award/Gantt and Admin pages.
A separate disposable database on that installation completed the full API journey:
24 released POs closed, 32 receipts/inspections and project Completed. Frontend tests
passed 207; the unchanged backend had passed 200 Linux/PostgreSQL tests in EV-29.

Local evidence links (intentionally excluded from Git):

- [Remote setup and database counts](../.runtime/remote-portability/20261218090430-c91806/verification.json).
- [All-five-category dropdown screenshot](../.runtime/remote-portability/20261218090430-c91806/category-browser/five-category-dropdown.png).
- [Each category's browser defaults](../.runtime/remote-portability/20261218090430-c91806/category-browser/category-browser.json).
- [Four-role browser report](../.runtime/remote-portability/20261218090430-c91806/browser-evidence/finalvisual-browser.json) and its 62 desktop/mobile screenshots in that directory.
- [Full post-award API report](../.runtime/remote-full-journey/20261218090751/verification.json) and three PDF samples in its `pdfs` directory.

The native category select was expanded with HTML `size=5` for one evidence image
only; its existing backend-supplied options were not changed. Normal category
selection/defaults were checked separately. Browser sourcing used 28 disclosed API
fixture writes and 26 setup logins; full delivery/inspection closeout is API evidence.
No unexpected browser errors or backend service-log errors were found. The fork URL
on the other laptop remains unspecified; the README supplies safe explicit fetching
from the verified working source, independent of the fork's `origin`.

After the audit commit is pushed, `python scripts/verify_remote_portability.py`
clones the published branch again and repeats clean setup/counts/auth verification.
It records the actual fetched hash in its ignored `.runtime/remote-portability`
report and stops only its own containers, retaining volumes. The final delivery
reports that post-push result. No physical second-laptop run, remote CI, hosted
deployment, first-use participant study or cross-project reservation race is inferred.
