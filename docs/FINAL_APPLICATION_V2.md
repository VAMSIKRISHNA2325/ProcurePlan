# ProcurePlan Solar: final local application handover

**Targeted workflow update, 13 December 2026:** The later Punjab, sourcing-before-acceptance, three-deadline, slider, provisional scheduling, procurement timing and actual-progress changes are described in [TARGETED_V2_WORKFLOW.md](TARGETED_V2_WORKFLOW.md) and [V2_SCHEDULING.md](V2_SCHEDULING.md). This document retains the prior final-application snapshot and its dated evidence; the targeted update supersedes its older acceptance ordering and schedule timing.

**Local state, 13 December 2026:** The revised simulated marketplace runs on `feat/procureplan-v2-marketplace` at `http://localhost:3140/login`. Docker Compose runs PostgreSQL, FastAPI, worker, Next.js and the same-origin proxy. The user supplied package, credentials, database dumps and browser screenshots stay outside Git. No deployment, merge, external invitation or real purchase commitment was made.

This document follows the later 36-section **Final Application Restructuring and Implementation** request. Earlier V2 pre-award evidence remains in `docs/V2_MARKETPLACE.md` and `trackers/V2_REQUIREMENTS_TRACEABILITY.md` as historical evidence. Original PRD acceptance IDs and wording remain in `docs/REQUIREMENTS_TRACEABILITY.csv`.

## What changed

The previous V2 interface mixed a customer project record with contractor sourcing and exposed an observer directory instead of the requested Admin monitoring space. It ended at contractor selection; post-award V2 actions were unavailable. Supplier quotations also lacked full commercial fields, and the contractor could not clearly request an alternative supplier after a declined line.

The revised interface has these primary links only:

| Role | Primary navigation | Landing page |
| --- | --- | --- |
| Customer | New Project, My Projects, Profile, Inbox | My Projects |
| Contractor | Marketplace, Overview, Profile, Inbox | Pending invitations |
| Supplier | Marketplace, Overview, Profile, Inbox | Unanswered grouped RFQs |
| Admin | Platform Traffic, Feedback, Improvement Suggestions | Platform Traffic |

Customer New Project is a guided brief, estimated catalog BOM review and eligible contractor shortlist ending at **Send RFQ to Selected Contractors**. The brief accepts dates, budget range, optional available land, category based mounting, priorities and additional requirements. BOM review supports catalog add/remove, supported specification variants and quantity/date changes. Specifications remain backed by verified catalog items and the technical matching rule. The customer project record shows actual response and bid progress, comparison, selection and its execution link. Contractor and supplier Marketplace and Overview are separate persisted views. The supplier form saves line decisions, price, included charges, product, delivery, warranty, validity and commercial conditions. A declined line can be sourced from another ranked eligible supplier. Accepted contractors may withdraw before bidding; active supplier requests are superseded.

After a customer selects a valid bid, the awarded contractor submits a distinct engineering BOQ for customer approval, saves a dependency based CPM schedule and material requirement plan, prepares grouped supplier orders and records physical receipt, inspection and milestones. The customer alone releases POs and completes a project after all order lines and milestones close. Suppliers see only their released orders and report delivery progress. The Gantt and inventory table use persisted schedule and order data. FastAPI owns transitions, permissions, ranking, allocation, dates, money and completion guards; the Next.js application calls `/api/v1` on the same origin. No domain record uses browser storage.

Admin is a monitoring role backed by the existing internal `observer` membership. Its traffic counts come from real local account/project/audit rows; feedback, issue reports and suggestions come from persisted submissions. It cannot read customer projects or directories, approve BOMs or bids, choose contractors or release orders. Legacy version 1 reviewer functionality remains version isolated for older records and is not in this four-role V2 navigation.

## Database and safety

- `a93c7e2b142f_final_marketplace_execution.py` adds feedback, engineering plan, orders, delivery, receipt, inspection and milestone relations.
- `b13e7a4dc1f0_execution_trigger_guard.py` fixes table specific immutable snapshot guards. Released commercial PO terms and approved engineering snapshots are protected by PostgreSQL triggers; evidence tables are append only.
- PostgreSQL migrations were applied to the running development database and a restored disposable test database. A private pre-change archive is at `.runtime/procureplan_dev_pre_final_v2.dump`. The development database was never reset for testing.
- The V2 importer continues to read the private pack and credentials outside Git. Demo inputs and screens are explicitly marked simulated. Customer award reserves the selected material allocation once; the project budget already includes works, fee and contingency.

## Verification actually run

| Check | Result |
| --- | --- |
| Fresh restored disposable PostgreSQL migrations through `b13e7a4dc1f0` | Passed |
| Disposable four-role API journey: 84 account logins, 32-line BOM, five invitations, accepted contractor withdrawal, 25 grouped supplier RFQs, requested-pair evidence, quote coverage, allocation, bid, award, plan, CPM, PO release, delivery, receipt, inspection, milestones and completion | Passed on final source after restoring and migrating a private snapshot |
| Existing Python unit and PostgreSQL integration suite in its own disposable database | 140 passed, 3 dependency deprecation warnings on final source |
| Frontend Node tests | 197 passed, 0 failed |
| Next.js production build and TypeScript; Docker web/API images | Passed |
| Ruff on changed Python modules and scripts | Passed |
| Four-role Chromium journey: guided BOM add/remove, RFQ, contractor/supplier workspaces, Admin monitoring, schedule, delivery, receipt and inspection | Passed |
| Customer guided BOM specification variant replacement, checked against persisted catalog SKU | Passed in a separate local browser draft |
| Continuation of the **same guided project**: supplier decline, new ranked supplier request, all quotations, feasible allocation and bid, customer award after competing contractor withdrawal, engineering approval, Gantt, PO, supplier delivery, contractor receipt and inspection | Passed across persisted browser runs; the customer award was initially rejected while another contractor remained accepted, then passed after the controlled withdrawal |
| Local `http://localhost:3140/api/v1/ready` and login page | PostgreSQL ready and HTTP 200 |

Private screenshots: `.runtime/v2-browser-final/` (`guided-bom-review.png`, `catalog-specification-change.png`, `contractor-matches.png`, `supplier-grouped-rfq.png`, `complete-bid-comparison.png`, `complete-customer-award.png`, `complete-customer-execution.png`, `complete-supplier-delivery.png`, `complete-contractor-inspection.png`, `admin-feedback.png`). The folder is ignored by Git.

## Demonstration path

1. Open `http://localhost:3140/login`. Read the **V2** account entries from `.runtime/demo-credentials.json`; do not paste passwords into slides or commits.
2. As Customer, open **New Project**, enter the brief, generate and edit the planning BOM, review the eligible shortlist, and send the RFQ. Show the resulting project under **My Projects**.
3. As an invited Contractor, use **Marketplace** to review the complete customer brief, BOM and supplier matches. **Prepare Sourcing Proposal** creates a private proposal while the invitation remains sourcing. Send grouped RFQs and use **Overview** to monitor coverage. Ask another eligible supplier if a line is declined. Formally accept only after current full-line confirmations and a feasible allocation.
4. As Supplier, open only the addressed request, submit the item quotation, then find it under **Overview**. A released PO appears there after customer release.
5. As Contractor, build the feasible allocation, formally accept by the acceptance deadline, then submit the actual-cost bid by its deadline. As Customer, compare current bids and select the contractor. The provisional schedule appears on award; open **View schedule, materials and execution**.
6. Submit and approve the engineering BOQ, calculate the Gantt and material schedule, prepare orders, release a PO as Customer, report delivery as Supplier, and record physical receipt and inspection as Contractor.
7. As Admin, show **Platform Traffic**, **Feedback** and **Improvement Suggestions**. A direct project API request returns 403.

## Cleanup and open checks

Removed `scripts/verify_v2_browser.py` and `scripts/verify_v2_observer_browser.py`: they encoded superseded page labels and the old observer directory. The final browser scripts replace their supported checks. No migration, source acceptance file, dataset, legacy route or unrelated user file was deleted.

- Arbitrary free-text BOM specifications remain constrained to catalog backed alternatives; unmatched specifications cannot be treated as technically eligible. Engineering BOQ quantity amendments after award are not exposed in V2.
- One live browser project was verified through the first inspected order line; full all-order closeout and Completed state were verified by the disposable PostgreSQL API journey. A final browser completion run on that same project remains open.
- Cross-project simultaneous supplier stock and contractor capacity races, first-time user study, remote CI and hosted deployment remain open evidence gates. A production invitation or PO must not be issued from this academic demo.

Run or restart locally from the repository root with `python scripts/dev.py up`, then `python scripts/dev.py smoke`. Do not reseed unless intentionally preparing demo data. The package and password files are private and ignored.
