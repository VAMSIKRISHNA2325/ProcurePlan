# ProcurePlan repository instructions template

Merge this content into applicable repository guidance only after reading the existing instructions. This template does not authorize overwriting an existing AGENTS.md or user code.

## Source of truth

The supplied PRD governs product intent. docs/IMPLEMENTATION_PLAN.md gives the agreed implementation decomposition; docs/DECISIONS.md records explicit defaults and later changes. Read the trackers before beginning work. The current scope includes all P0 and P1, not future features.

## Nonnegotiable domain invariants

- Eligibility before ranking. Factor Rating is shortlist only. Do not count it in contractor award.
- Technical noncompliance requires remedy and re-evaluation, not a price-only adjustment.
- Customer priorities constrain local AHP. CR above 0.10 cannot be approved. Preserve exact input versions.
- Budget and capacity are portfolio-wide; approved commitments reserve available balances transactionally.
- Final material commitments replace provisional material estimates, never add both.
- Approved BOQ is required for RFQs. Current comparable quote and calculation versions are required for supplier awards.
- Customer buyer authority is required for release. Immutable released POs change only through amendments.
- Role, organization, relationship and resource state are enforced server-side, including files and exports.
- Submitted and approved snapshots and audit records are not overwritten.
- Multi-role workspace switching cannot permit self approval or grant missing authority.
- Delivery, receipt and inspection are separate; quantities reconcile and duplicate requests are idempotent.

## Engineering conventions

Keep FastAPI services authoritative and pure decision functions independent of HTTP/database/system clock. Use PostgreSQL integration tests, Decimal money, explicit units, timezone-aware event times and a project calendar. Lock dependencies and track algorithm version. Keep application and audit logs free of credentials and confidential quote payloads.

Read before editing, preserve unrelated changes, and use small coherent commits where repository practice allows. Explain important domain reasoning in comments/docstrings. Do not introduce placeholder success responses or browser-only persistence for required workflows.

## Progress and evidence

Run meaningful checks for each change. DONE requires acceptance evidence. Record blockers with reproduction, attempts and next action; keep blocked requirements open. Never claim a test or deployment occurred when it did not. Save a handoff before context/session ends.

Prepare cloud artifacts fully before requesting any missing external authorization. Never issue real POs or invitations from simulated data. Test reset and restore only against explicit disposable targets.
