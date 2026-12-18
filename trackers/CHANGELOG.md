# Implementation change history

## Comprehensive remote-clone portability audit

Verified the already-pushed portable V2 runtime from an actual GitHub clone with new configuration/volumes. Added fork-aware Windows update instructions, a category/default browser check, reusable direct-remote setup verification and configurable isolated browser evidence/port settings. The audit traces authoritative category data and Docker/source coverage, distinguishes the working fork from its older GitHub parent and records actual browser/full post-award API evidence in EV-30. No procurement or schema changes were required.

## Portable V2 startup on another laptop

Added the required canonical demo CSV/manifest fixture and made it the default importer source, removing the runtime dependency on the ignored private package. Added `python scripts/dev.py start` for standard-library Python plus Docker startup, migrations, idempotent V2/Punjab import and local credential export. Existing `.env`, database accounts and projects are preserved. Made the PostgreSQL host port configurable, documented the working feature branch and corrected the legacy-only setup instructions. Updated independent fixture oracles and the isolated PDF/browser runner to use tracked data. D-28 records the necessary-data publication scope; no original reference workbooks, backups or actual environment secrets are included.

## Owner-authorized demo credential publication

Added the nine existing simulated demo credential JSON files at the owner's explicit request. Updated targeted Git ignore exceptions and current setup/handover wording. Root `.env`, generated environment files, supplied package/reference copies and other runtime artifacts remain excluded. No application or account changes; automatic approval review rejected the initial broader artifact scope and staging was narrowed to demo credentials before retrying.

## Exact editing, private PDFs and professional interface - 14 December 2026

Paired sliders and manual fields now share committed priorities and exact paise, preserve temporary invalid drafts, enforce configured provision caps and retain the existing proportional exact-100 mechanism. Added contractor-only saved proposal BOM and current supplier-confirmation/allocation PDFs with immutable archived bytes, source snapshots, audit events and explicit stale/incomplete gates. Confirmation downloads do not accept projects. Included quotation charges are not counted twice. An expired acceptance window is reported accurately without extending acceptance.

Four public role cards lead to one existing sign-in flow with active server-membership validation, safe local return links and preserved reset/logout behavior. A shared navy/teal theme refines cards, forms, procurement tables, step indicators, coverage, inbox, sidebar and Gantt presentation. Actual database records determine counts, status, progress and dates. Kept legacy workspaces and authorization; no schema migration or main database reset. Details, changed files and actual results are in `docs/PDF_EXPORTS_UI.md` and EV-28.

## Targeted V2 workflow and planning - 13 December 2026

Kept the existing V2 branch and application. Customer project creation now uses five guided steps, four linked integer priority sliders that total 100%, budget provision sliders, a Punjab district/site selector and a PostgreSQL-backed resumable draft. Customer-only `GET /v2/planning-limits` exposes the same budget-relative works/fee/contingency caps that FastAPI enforces; the three whole-percent environment limits are documented in `infra/env.example` and passed through Compose. Tightened limits on a saved draft require a visible correction. The API validates the financial and location inputs, checks draft revisions and regenerates the catalog BOM only when a manual edit will not be overwritten. Planning provisions remain distinct from each contractor's actual bid components.

Invited contractors can review the complete pending brief/BOM and ranked supplier offers, prepare a private proposal and source grouped supplier confirmations before formally accepting. A contractor's proposed specification is disclosed to the customer while the catalog specification stays binding for matching; bid totals itemize actual works, transportation, additional charges, fee and contingency. Supplier, acceptance and bid deadlines are tracked separately; full current quote coverage, a feasible allocation and contractor eligibility are required at acceptance and bid. Customer comparison reports exclusion reasons. The Rahul CAT01 shortlist failure was traced to a 58-day target against a fastest indicative duration of about 84 days; eligibility remains enforced. An idempotent demo-only updater placed the existing 83 simulated customer, contractor and supplier profiles in Punjab while retaining identities, verification and catalog records.

Award now generates a provisional, versioned solar activity schedule with dependency CPM, backward target dates, material readiness, JIT order/delivery dates and estimated holding costs. The customer target stays fixed when infeasible. Actual activity progress is append-only in PostgreSQL; delivery, receipt, inspection and milestone evidence can drive a later versioned forecast. Changed material dates in a revised forecast notify the affected released-order supplier; released PO commercial terms remain immutable. The supplier and execution pages show these persisted records through the existing same-origin API. Added migration `c27d4f7a912b` and independent schedule/allocation tests. Fresh disposable PostgreSQL coverage, the **154-test** backend suite, **201** frontend tests, complete API journey, five-bid award race, targeted three-role browser rerun and final local Compose build/smoke passed. See `docs/TARGETED_V2_WORKFLOW.md`, `docs/V2_SCHEDULING.md` and EV-27 for the exact verified scope and pending checks.

## Final four-role V2 application - 13 December 2026

Replaced the pre-award V2 navigation with Customer, Contractor, Supplier and monitoring Admin journeys. Added guided customer project/BOM/RFQ, separated Marketplace and Overview, fuller supplier quotations and follow-up alternative sourcing, accepted-contractor withdrawal before bid, and post-award engineering approval, CPM/Gantt, grouped customer-released POs, supplier delivery, contractor receipt/inspection, milestones and completion. Added two additive migrations and persisted Admin traffic/feedback. Preserved legacy version 1 routes and original source acceptance records. See `docs/FINAL_APPLICATION_V2.md` and EV-26 for current verified scope and open checks.

## Planning baseline dated 14 October 2026

Created the roadmap, execution instructions, reference fixtures and blank implementation trackers from the supplied PRD. Commit `23ef93a`; this baseline did not contain an application.

## Local implementation - 14 October 2026

Initial application source is preserved in `977b93d`. Final corrections are committed as `8e2d5831843cbaf50afa8baf040d5b0baf07d43f`. Implemented Next.js/TypeScript, authoritative FastAPI, real PostgreSQL/Alembic, pure versioned decisions, private evidence, audit/outbox, four workspaces and Docker Compose. Includes the complete qualification/tender/engineering BOQ/RFQ/AHP-TOPSIS/portfolio/buyer PO/delivery/inspection/report workflow and every P0/P1 functional requirement.

The customer controls strategic weights and PO release. Eligibility precedes all ranking; tender score uses compliant normalized scope instead of reusing shortlist score. Freshness checks, exact Decimal budgets, shared capacity locks, idempotency and immutable snapshots protect approvals and commitments. Replacements and finalized inspection cohorts remain separate from supplier progress. Frozen exports/studies preserve versioned simulated evidence and role confidentiality.

Applied user direction for a generic usable UI: system fonts, white/gray panels/sidebar, plain blue controls, descriptive headings and no decorative hero/artwork/animations. Added exact whole-inbox counts/paging and latest-approved-baseline completion reconciliation. Generated TypeScript build cache is ignored instead of tracked. Non-destructive draft and completed simulated seeds retain private generated credentials outside Git.

Verification: 133 final unit/PostgreSQL tests passed, all 15 API acceptance scenarios, critical browser journey across four role contexts, 5,833 final contrast samples with zero failures, independent numeric fixtures, 20-supplier API timings, clean committed-checkout Compose startup, restart persistence and isolated database/files restore with replay/access checks. Production Python/npm advisory audits report zero known findings after multipart correction. Original 79 source requirement records remain exact; actual paths/gates are reconciled in traceability and master tracker.

Remaining: actual NFR-01 first-use participants, authorized cloud/NFR-11 smoke, remote CI execution and external container CVE catalog. Automatic approval review rejected Docker Scout metadata egress; no bypass occurred. No real commercial commitment, public deployment, measured field savings or engineering certification is claimed. `LOCAL_SOFTWARE_VERIFIED` is recorded; full `LOCAL_READY`/`HOSTED_READY` remain undeclared.

## Guided customer flow - 14 October 2026, 644c63ae5f3c38cc9ee17338ebf7b4bd50a25742

User feedback identified too many simultaneous options. Customers now see a simplified register and one project task: brief → priorities → submission, then the relevant qualification, approval, order or delivery step. Past records are collapsed, future stages stay hidden, unchanged priority review avoids a new version, and record review preserves the current draft position. Named contractor selection replaces bid-UUID copying; only the latest reviewed engineering version and ready purchase approvals are offered. Technical workspaces and authoritative API/calculation/permission behavior are preserved.

Validated production build/typecheck/Ruff, an isolated four-role browser journey (1 passed), draft/visual checks (2 passed) and actual main read-only draft (1 passed), all without skips. Local app refreshed; no saved main data reset. Added a cross-platform isolated browser verification runner; kept initial failures and corrected harness/label/anchor issues. First-use human validation remains open.

## Customer project grid - 14 October 2026, 616db069ce00e4c93e47171b56b6c5a23f68d2d3

Replaced the customer project table with one responsive card per project. Project names lead the typography hierarchy; locations, simulated labels and current steps are subordinate. Each card retains a Continue action into the guided process. Plain neutral styling, search and empty states remain usable across desktop, tablet and phone.

TypeScript/production Docker build and live read-only browser checks pass. Ten cards match ten server projects, responsive columns are 3/2/1, search and keyboard navigation work, 191 contrast samples have zero failures, and existing project records are unchanged. API/domain source and historical backend evidence are unchanged; no new full procurement journey or backend suite result is claimed.

## Clean local demo data - 14 October 2026

At the user's explicit request, replaced accumulated main demo data with one new Punjab Solar - 5 MW draft and three verified simulated contractor profiles: Helio EPC, Suncrest Engineering and Prakash Solar. Removed fourteen previous projects, prior procurement records/imported accounts and six active private documents. Retained the six basic customer/reviewer/contractor-1..3/supplier-1 logins and passwords; cleared all previous sessions. A consistent private checkpoint is retained outside the site. No application source/schema changes or real commercial actions.

Actual PostgreSQL counts and six independent browser contexts pass. The customer sees one card and the fresh brief guide; uninvited contractor/supplier contexts have no projects. No unexpected JS/console errors; 48 sampled text contrast checks pass. Historical acceptance evidence retains its original tested datasets; the current minimal demo is not the original full-suite fixture.

## Private attachment fixes - 14 October 2026, 5bb012e996859c0ec77ec4bd928f0fa4096be081

Raised the default upload limit from 10 to 25 MiB and allowed multipart overhead in both proxy configurations after reproducing the oversized-photo 413. Added API upload policy and contextual named attachment targets using existing document permissions. Shared upload forms show accepted formats/limits, reject oversized files locally, preserve explicit server validation, clear files after success and scope state to the current workspace. Preaward contractors see proposal/profile guidance instead of forbidden project controls or resource UUID fields. Non-JSON 413 responses receive a readable error.

Five PostgreSQL checks, production build/typecheck/Ruff, isolated large-upload browser checks and actual main read-only rendering pass. 17/25 MiB files upload/download without byte changes; 26 MiB selections send no upload request. Competing evidence remains private. Main project status/revision and existing records preserved; isolated verification services stopped. See upload-integration.xml, upload-validation.xml, upload-browser.json and upload-main.json.

## Architecture and UX planning report - 14 October 2026

Added a self-contained architecture/UX report and plain-text copy for another AI to plan improvements. Includes the runtime diagram, role/screen inventory, workflow handoffs, twelve UX findings with source locations, current fixes, authoritative backend constraints and a ready-to-use planning instruction. Packaged six labelled simulated screenshots in an optional ZIP. Verified referenced source paths, paired report content and ZIP integrity; private configuration/credentials excluded. Documentation only; no product changes or new participant observations.
