# V2 marketplace local handover

**Historical pre-award snapshot.** The later final application request supersedes the status and open-gate statements below. Current implementation, navigation, post-award workflow and evidence are in [FINAL_APPLICATION_V2.md](FINAL_APPLICATION_V2.md). This snapshot is retained for traceability.

**Status, 13 December 2026:** V2 pre-award procurement runs locally on `feat/procureplan-v2-marketplace`. This is an academic simulated workflow. No production deployment, external email, real invitation or purchase order occurred. The private supplied pack and credential files remain outside Git and Docker build context.

## Run and recovery

From the repository root with Docker Desktop running:

```powershell
python scripts/dev.py up
python scripts/dev.py seed-v2 --dry-run
python scripts/dev.py seed-v2
python scripts/dev.py smoke
```

Open `http://localhost:3140/login`. The private V2 credential list is `.runtime/demo-credentials.json` → `v2.accounts`; do not copy it into source control. The existing legacy demo accounts remain in the same private file. `seed-v2` imports identity, directory and catalogs only; the ten sample projects remain calculation oracles. It is deterministic/idempotent and refuses production and nonlocal databases. Database backup before the local migration: `.runtime/procureplan_dev_pre_v2.dump` (readable PostgreSQL custom archive). Recovery is to restore that archive into a **new disposable** database first, verify rows and access, then follow the operator guide for an authorized recovery; do not reset the running development DB as a test. V2 change IDs and open gates are mapped in `trackers/V2_REQUIREMENTS_TRACEABILITY.md`.

## Roles and route boundary

| Role | V2 task |
| --- | --- |
| Customer | Create a project and server generated BOM; revise shared baseline; review eligible Factor Rating shortlist; send up to five invitations; compare current actual bids; explicitly select one contractor. |
| Contractor | Accept or decline an invitation; revise an isolated proposal BOM and set stricter brand, unit price or quality limits per line; view five per line supplier matches; send grouped requests; review confirmed coverage; run bounded OR-Tools allocation; submit/revise a quote backed bid; clarify privately. |
| Supplier | See only own grouped requests; explicitly confirm, decline or propose a nonbinding change per line; revise a response and negotiate privately. |
| Observer | Paginated simulated customer, contractor and supplier directory only; project and legacy APIs deny access. |

The backend is under `/api/v1/v2`; Next.js uses the same origin under `/marketplace`. PostgreSQL holds the domain state, session hashes, audit log, decisions and notifications. `workflow_version=1` keeps existing projects in the legacy route set; `workflow_version=2` uses separate baseline, tender, invitation, request, response, allocation, bid and award relations. The additive Alembic migration is `fba20f4fa8d0_v2_marketplace.py`. It adds 17 tables, the observer membership role and append-only triggers for key evidence snapshots. Customer BOM, contractor proposal and bid revisions are new records; changed proposal versions invalidate prior requests and allocation. The outbox records scoped in-app notifications with deep links. There is no external mail adapter in this demo.

## Calculation and commercial rules

The private manifest and all 19 CSV hashes/headers/counts were verified. Five category rulesets generate BOMs using AC MW, DC/AC ratio and site acres; 10 fixture projects yield exactly 329 expected lines. The 25 imported contractors supply project category, region, capacity, history and cost/quality/schedule/risk evidence. Factor Rating filters eligibility then computes weighted min-max scores for a top five invitation shortlist. All 42 SKUs have 12 distinct catalog offers (504 total); exact SKU, spec, unit, region, firm availability and delivery eligibility filter before per line TOPSIS. The expected 3948 supplier ranks/scores and all grouped top five pair sets match independent CSV fixtures. Rank values are recalculated; expected CSVs are never used by app routes.

Only a current explicit supplier confirmation with full line quantity, compatible catalog product, landed price, delivery date and validity can cover a BOM line. Pending, declined, alternative and expired responses cannot. Solver allocation maximizes current quote TOPSIS score, then minimizes cost and uses stable ties subject to budget and supplier count. Selected material is combined once with works, fee and contingency. A customer may choose any currently eligible submitted bid; selecting below rank one needs a reason, and a disclosed compatible variant needs explicit acceptance. Tender closure, firm offer availability, contractor capacity and one active award are checked transactionally. V2 selection is nonbinding and never releases a PO.

## Verified evidence and open gates

- Migration upgraded a cloned legacy PostgreSQL test database and then the backed up local development DB; import dry-run passed, first test import inserted 1133 rows, repeat reused all 1133, local import inserted 1133. No existing development rows were truncated.
- Private fixture unit oracles: **4 passed** (all 10 BOMs, 150 contractor ranks, 3948 supplier ranks, grouped request sets). Disposable live API journey: **84/84 logins**, exact 10/25/48 directory counts, 42 SKUs/504 offers/12 per SKU, open-tender baseline reissue, five invitations, stricter contractor supplier criteria causing no match until cleared, declined/pending/confirmed supplier states, grouped requests, optimal allocation, bid, customer selection, role denial, profile capacity change and idempotent ticket. A second disposable API run produced **five current eligible quote-backed bids** from 130 grouped supplier requests, rejected selection without explicit variant acceptance and a missing non-top reason, and returned one success plus one conflict from simultaneous award attempts. These scripts use a disposable PostgreSQL database; no private password is printed.
- Final-source existing backend regression: **136 passed, 4 skipped, 10 warnings** on real disposable PostgreSQL; the private-pack oracle module is unavailable inside the Docker test image and was run separately on the host. Frontend tests: **197 passed**. Production web build/typecheck and focused Python Ruff checks passed. Local Compose health and `/api/v1/health`, `/api/v1/ready`, `/` smoke passed.
- Final live Chrome script passed end to end through customer project dates and catalog add/remove UI, five invitations, contractor acceptance, stricter supplier price limit and restoration in the proposal UI, 25 grouped supplier requests, explicit bulk confirmations in separate supplier browser contexts, OR-Tools allocation, contractor bid, customer clarification, customer selection after refresh, and observer directory/project denial. A separate 390px observer browser run passed exact contractor count and direct V2/legacy project API denial. Screenshots are private in `.runtime/v2-browser/`. Earlier interrupted/failed attempts remain distinct from this passing rerun; the local development database contains labeled simulated browser projects from those attempts.
- The main V2 path ends at customer selection. V2 post-award engineering BOQ, delivery planning, customer PO release, physical receipt and inspection are not integrated. Legacy execution remains functional and version isolated. Concurrent **cross-project** stock/capacity races, exact visual accessibility audit, and remote CI/hosting are still open evidence gates. The original P0/P1 acceptance IDs and wording are unchanged; any unverified V2 checks stay open.
