# Targeted ProcurePlan Solar V2 workflow

This is the local, simulated academic workflow on `feat/procureplan-v2-marketplace`. The original PRD IDs and acceptance wording remain in `docs/REQUIREMENTS_TRACEABILITY.csv`; this note describes the later targeted changes.

## Customer planning and Punjab eligibility

The five-step customer wizard saves its brief, exact-100 priority weights and budget provisions in PostgreSQL. A saved draft reopens at `/marketplace/new?draft=<project-id>`; `PATCH /api/v1/v2/projects/{id}/planning` is customer-only, idempotent, revision checked and DRAFT-only. Inputs that would regenerate a manually edited BOM return 409 for review. The planning provisions leave a positive material allowance. Contractor bids contain their **own actual** works, fee and contingency amounts; customer provisions do not become bid amounts. On award, those actual components become the project's cost fields, while selected materials are reserved once.

The monetary sliders fetch the current customer policy from `GET /api/v1/v2/planning-limits`. FastAPI enforces the same budget-relative works, contractor fee and contingency caps on create and draft update. Operators may set whole-number percentages from 0 to 100 with `V2_WORKS_MAX_PCT`, `V2_FEE_MAX_PCT` and `V2_CONTINGENCY_MAX_PCT` (default 100 each) in `infra/env.example`/Compose; the combined provisions must still leave a positive material budget. A saved draft that exceeds subsequently tightened limits shows the excess and requires correction before continuing. Client slider ranges aid input but do not replace server validation.

New V2 projects require `region=Punjab` and a Punjab district plus site address in `location`. The private demo-only updater adjusts seeded simulated profile home fields idempotently while retaining service coverage, IDs, logins, passwords, verification and catalog rows. It does not change genuine accounts. Category capability, region, available capacity and indicative schedule are evaluated before Factor Rating; the shortlist API returns exclusions and a schedule diagnostic. Rahul's 58-day CAT01 target excluded all category-capable contractors because the fastest indicative duration was about 84 days. Lengthening the target in the draft is a planning decision, not an eligibility override.

## Invitation and bid clocks

One tender has three recorded timestamps in UTC, displayed in Asia/Kolkata:

1. **Supplier response deadline:** grouped preliminary RFQs close.
2. **Contractor acceptance deadline:** a contractor with current full-line confirmations and feasible allocation can formally accept.
3. **Bid deadline:** only a formally accepted contractor may submit a quote-backed bid.

`PENDING` invitations expose the full customer brief, baseline BOM and top-five per-line supplier matches (with all eligible offers expandable). `PREPARE` creates a private versioned contractor BOM and sets `SOURCING`; it does not accept the customer invitation. Contractor edits, grouped supplier requests, supplier confirmations and an optimal/feasible allocation occur while sourcing. `ACCEPT` rechecks the current allocation, full mandatory coverage, contractor eligibility and deadline. A supplier alternative is informative but is not a confirmed source for a mandatory line. Neither a planning provision nor a cheap bid can cure technical noncompliance. Bid comparison and award recheck current inputs. The customer may award early only when remaining invited contractors have resolved their applicable acceptance or bid windows. Winners and nonwinners receive separate selection outcomes; losing supplier requests close with a reason.

A contractor may enter a proposed equipment specification with a reason. The proposal is saved as a visible `PROPOSED_SPECIFICATION` deviation for customer review; the customer's mandatory catalog specification remains binding for supplier matching and bid eligibility until an authorized catalog-backed revision. The comparison displays both specifications. Bid totals itemize actual works, transportation, additional charges, contractor fee and contingency separately from customer planning provisions.

The API uses `V2Tender.data` for supplier and acceptance deadlines, retaining the existing bid deadline column and historical records. Earlier tenders without these keys derive deadlines from their saved issue time and configured windows. No new deadline columns are required.

## Award, scheduling and actuals

Award atomically creates a versioned **provisional** schedule from the selected quote-backed allocation. It is a forecast, distinct from customer-approved engineering BOQ and from any released PO. The schedule template, dependency CPM, target comparison, material readiness, lead times, staging/safety/approval buffers and inventory holding estimate are documented in `docs/V2_SCHEDULING.md`. A target that cannot be met remains visibly infeasible.

`c27d4f7a912b_v2_activity_progress.py` adds append-only activity start/progress evidence to PostgreSQL. Completion still requires recorded milestones and physical procurement evidence. Later delivery or activity events can inform a new versioned forecast; original schedule snapshots and released commercial PO terms remain immutable. Customer and contractor execution pages read the same persisted schedule and progress data.

When an approved revised forecast changes a material's need, planned delivery or forecast delivery date for a released or in-delivery order, the API sends a scoped `v2.delivery.forecast.changed` notification to that order's supplier. It identifies changed lines and dates and explicitly leaves the released PO terms unchanged. The customer receives the schedule revision event. Suppliers see only their own order and forecast update, not the complete project procurement plan or another supplier's terms.

## Local privacy and execution

Use `python scripts/dev.py up` and `python scripts/dev.py smoke` from the repository root; visit `http://localhost:3140/login`. Credentials remain in ignored `.runtime/demo-credentials.json`. The supplied pack, database dumps and screenshots remain ignored and private. All RFQs, quotes, POs and profiles in this workflow are simulated. Do not deploy, merge, send real invitations or create real commitments from this case.

## Verification and boundaries

EV-27 in `trackers/TEST_EVIDENCE.md` records the targeted results and their dates. The disposable PostgreSQL API journey covers the policy endpoint, complete updated transition sequence, itemized actual bid costs, proposed specification disclosure, provisional schedule, released orders, append-only activity progress, supplier forecast notification, versioned forecast and closeout. A separate five-bid journey checked one winner under concurrent award attempts. The frontend Node suite recorded 201 passes; the Python unit/PostgreSQL suite recorded 154 passes with three dependency warnings. TypeScript, Ruff, production Next build and final local Compose health/ready/root smoke passed. A targeted local Chromium journey passed after the financial-policy integration in separate customer, contractor and supplier contexts; screenshots are in ignored `.runtime/v2-browser-targeted/`.

On a fresh, newly imported disposable PostgreSQL database, all 83 simulated customer, contractor and supplier profiles had Punjab home districts. All 15 contractor candidates were eligible at the minimum, midpoint and maximum AC capacity of each of five supported categories using that category's normal maximum target duration. Each of 42 catalog SKUs had 12 distinct currently eligible supplier organizations for a one-unit requirement due in 120 days. Current availability in a used database can fall as simulated awards reserve stock. The system continues to reject unsupported short targets and shows the schedule reason; Rahul's 58-day CAT01 target is one such case. Cross-project simultaneous stock/capacity races, first-time participant understanding, remote CI and hosted operation are still open checks.
