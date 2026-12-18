# Procurement documents and interface refinement

This continuation uses `feat/procureplan-v2-marketplace`. The procurement transitions,
calculation methods, PO authority and existing data remain governed by the V2 workflow.
Implementation follows the requested order: paired inputs, BOM PDF, confirmation PDF,
functional verification, role sign-in, shared visual refinement, final regression.

## Editable values

The priority range and text field share one committed integer percentage. Temporary
manual text is local form state until blur or Enter; invalid text blocks saving and
does not redistribute the other priorities. Escape restores the committed value.
Valid edits use the existing proportional integer redistribution. Reset restores
40/30/20/10. Money is represented as integer paise in the browser and Decimal in the
API. Dragging uses budget-dependent increments, while manual monetary values retain
their exact paise. The backend's configured provision caps and minimum material
allowance remain authoritative; saved drafts require correction if policy tightens.

## Private documents

- `GET /api/v1/v2/invitations/{id}/exports/bom.pdf` exports the current saved private
  contractor proposal, including additions and disclosed changes. Unsaved form state
  is not an export source. A supplied `proposal_version` must match the current record.
- `GET /api/v1/v2/invitations/{id}/exports/confirmation.pdf` additionally rechecks
  current full supplier coverage and the feasible allocation using the existing
  `valid_confirmations` and `current_allocation` functions. An optional `allocation_id`
  must match. The download does not accept an invitation or create a PO.
- `GET /api/v1/v2/invitations/{id}/exports` lists that contractor's immutable snapshots.
  `GET /api/v1/v2/invitations/{id}/exports/{snapshot-id}.pdf` returns the original bytes.
  History labels outdated source records as superseded. The PDF preserves the status
  and generation date recorded at export; current validity must be reviewed in the app.

Every export requires the active owning contractor membership and invitation relationship.
Customers, competitors, suppliers and monitoring administrators cannot export or retrieve
these private snapshots. The contractor invitation-detail route also requires the contractor
role; customer bid comparisons continue through their existing customer projection.

The API holds a shared project lock while reading/rendering a saved snapshot. It records
PDF bytes, a SHA-256 digest, exact source data, source IDs and generation date in the existing
`Note` model with kind `V2_PDF_EXPORT`, and writes an audit event. The existing PostgreSQL
immutable-note trigger protects historical bytes and provenance. Exporting does not increment
the project's business revision or change its commercial state. No schema migration is needed.

The BOM omits supplier prices. Confirmation reports group the selected allocation separately
from other current valid confirmations. Selected landed totals come from the saved allocation;
included quotation charges are informational and are not added again. Unsupported separate
tax/freight breakdowns, fabricated contacts, approvals and signatures are not generated.

## Rendering

[ReportLab](https://docs.reportlab.com/reportlab/userguide/ch3_fonts/) renders A4 landscape
documents using bundled, openly licensed Noto Sans regular/bold fonts, including the rupee
glyph. The font license is included under `apps/api/app/assets/fonts/OFL.txt`. Repeated table
headers, wrapping/splittable rows, margins, generation timestamps and numbered pages support
large BOMs. User text is escaped before it reaches ReportLab markup. Attachment filenames
are bounded ASCII values without path or HTTP-header characters. PDF bytes use authenticated,
private, noncached responses. Development-only PDF parsing/rendering supports verification.

## Workspace sign-in and shared interface

Four public sign-in cards select the intended customer, contractor, supplier or monitoring
admin workspace. They use one form and the existing authentication, reset, session and CSRF
mechanisms. The optional login `intended_role` field selects only an already active assigned
membership; a mismatch returns a generic error before creating a session. The public Admin
card maps to the existing monitoring `observer` membership and its platform-traffic landing.
Archived technical-review memberships keep their explicit `?role=reviewer` entry point.
Local authorized page links can survive sign-in; external redirects and login loops are rejected.

The shared interface uses the requested navy, teal, light-teal, amber and neutral palette,
system sans-serif typography, readable mobile controls and tabular numbers. Project/request
cards read actual server records. Contractor step completion is reconstructed from saved
proposals, requests, allocations, acceptance and bids rather than from navigation clicks.
Coverage bars show the actual confirmed-line counts. The Gantt chart retains authoritative
calculated dates, differentiates recorded completion and delay, and explains its target and
forecast markers. Notification history and exact unread counts remain persisted and unchanged;
the sidebar may abbreviate a large count visually while exposing the exact accessible count.

## Evidence

Final executed results and boundaries are recorded in EV-28 of `trackers/TEST_EVIDENCE.md`:
187 Python/PostgreSQL tests and 207 frontend tests passed. TypeScript, Ruff, production
build and local health/readiness/root checks passed. The disposable full procurement API
journey and five-bid concurrent award case passed. Final isolated browser verification
captured 62 desktop/mobile screenshots, 48,897 text contrast samples with no failures,
no document overflow and no unexpected runtime/console/network errors. All four sign-in
roles, wrong-role denial, private PDFs, stale reports, archive bytes and award/Gantt passed.

Sample PDFs, rendered pages and screenshots remain in ignored `.runtime/`. The owner
subsequently authorized publishing the existing simulated demo credential JSON files
(D-27). The supplied reference package, actual environment files and other runtime artifacts
remain private. No public deployment or branch merge is part of this continuation.

The browser journey used 28 disclosed API fixture writes and 26 setup logins; it entered
one supplier quotation through the UI and supplied the remaining confirmations through
setup APIs. Full PO/delivery/inspection closeout is API evidence. The browser checked a
password reset request; successful reset completion is covered by backend regressions.
Contrast sampling and two focus checks are not a complete accessibility audit. Actual
first-use participants, remote CI/hosting and cross-project reservation races remain open.

## Local review artifacts

These are private local links, intentionally excluded from Git and the public repository.
The current application is available at `http://localhost:3140/login`.

| View | Artifact |
| --- | --- |
| Four-card role selection | [Desktop](../.runtime/pdfux-evidence/final-login-role-selection.png), [mobile](../.runtime/pdfux-evidence/final-login-role-selection-mobile.png) |
| Priorities and exact cost provisions | [Desktop](../.runtime/pdfux-evidence/final-customer-dual-inputs.png), [mobile](../.runtime/pdfux-evidence/final-customer-dual-inputs-mobile.png) |
| Saved contractor BOM and PDF action | [Desktop](../.runtime/pdfux-evidence/final-contractor-proposal-pdf.png), [mobile](../.runtime/pdfux-evidence/final-contractor-proposal-pdf-mobile.png) |
| Complete coverage, PDF and explicit acceptance | [Desktop](../.runtime/pdfux-evidence/final-contractor-acceptance-pdf.png), [mobile](../.runtime/pdfux-evidence/final-contractor-acceptance-pdf-mobile.png) |
| Customer workspace | [Projects](../.runtime/pdfux-evidence/final-customer-workspace.png), [award/Gantt](../.runtime/pdfux-evidence/final-customer-execution-gantt.png) |
| Contractor workspace | [Overview](../.runtime/pdfux-evidence/final-contractor-workspace.png) |
| Supplier workspace | [Overview](../.runtime/pdfux-evidence/final-supplier-workspace.png), [inbox](../.runtime/pdfux-evidence/final-supplier-inbox.png) |
| Monitoring Admin | [Traffic](../.runtime/pdfux-evidence/final-admin-workspace.png), [feedback](../.runtime/pdfux-evidence/final-admin-feedback.png), [suggestions](../.runtime/pdfux-evidence/final-admin-suggestions.png) |
| Saved proposal BOM | [5-page PDF](../.runtime/pdfux-evidence/final-sample-bom.pdf) |
| Complete current supplier allocation | [18-page PDF](../.runtime/pdfux-evidence/final-sample-supplier-confirmation.pdf), [after explicit acceptance](../.runtime/pdfux-evidence/final-sample-supplier-confirmation-accepted.pdf) |

All screenshots and samples use explicitly simulated disposable project data. Functional
pre-redesign artifacts retain their own `functional-*.json`/`sample-*.pdf` names. Earlier
failed attempts are retained privately under `.runtime/pdfux-evidence/attempts/`.

## Changed files

| Area | Files |
| --- | --- |
| API integration and privacy | `apps/api/app/main.py`, `apps/api/app/modules/exports_v2.py`, `apps/api/app/modules/identity.py`, `apps/api/app/modules/marketplace_v2.py` |
| PDF rendering and public font assets | `apps/api/app/pdf_reports.py`, `apps/api/app/assets/fonts/NotoSans-Regular.ttf`, `NotoSans-Bold.ttf`, `OFL.txt` |
| Shared components | `apps/web/components/paired-range.tsx`, `document-download.tsx`, `workflow-ui.tsx`, `record-cards.tsx`, `shell.tsx`, `ui.tsx` |
| Shared theme and sign-in | `apps/web/app/globals.css`, `apps/web/app/login/page.tsx`, `login.module.css`, `apps/web/lib/login.ts`, `login.test.ts` |
| Customer planning | `apps/web/app/marketplace/new/page.tsx`, `apps/web/lib/v2-planning.ts`, `v2-planning.test.ts` |
| Marketplace, proposal and execution | `apps/web/app/marketplace/page.tsx`, `overview/page.tsx`, `invitations/[id]/page.tsx`, `projects/[id]/page.tsx`, `projects/[id]/execution/page.tsx`, `apps/web/app/inbox/page.tsx` |
| Python dependencies | `pyproject.toml`, `uv.lock`, `requirements.lock` (ReportLab runtime; PDF parsing/rasterization development only) |
| PostgreSQL and renderer regressions | `tests/integration/test_role_signin.py`, `tests/integration/test_v2_exports.py`, `tests/unit/test_v2_pdf_rendering.py` |
| Browser/API verification | `scripts/verify_v2_pdfux_isolated.py`, `verify_v2_pdfux_browser.py`, `verify_v2_flow.py`, `verify_v2_final_browser.py`, `verify_v2_targeted_browser.py`, `ui_dev.py`, `tests/e2e/test_workspaces.py` |
| Handover and evidence | This file, `docs/DECISIONS.md`, `trackers/CHANGELOG.md`, `trackers/SESSION_HANDOFF.md`, `trackers/TEST_EVIDENCE.md` |

No migration was added. The existing immutable-note trigger protects export snapshots, and
the existing identity/session models support role intent. No accounts, saved projects,
notification history, released purchase terms or existing PostgreSQL volumes were reset.
