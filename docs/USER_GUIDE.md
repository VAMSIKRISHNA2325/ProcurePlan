# ProcurePlan Solar role guide

ProcurePlan follows a solar project from its brief to delivery evidence. The local case is **simulated academic data**. Prices, profiles, capacity and dates support reproducible evaluation; they are not verified engineering designs, savings or real purchase commitments.

Sign in at `/login` with your assigned account. Choose an assigned organization and role at `/workspace`; an account with several roles must choose explicitly. Use separate browser profiles for different people in a demonstration. Access follows the active membership and project relationship. The inbox shows notifications addressed to your account; opening a record still checks your current access. If access has changed, sign in again or choose the correct workspace.

## Customer: brief, priorities and contractor award

The customer project register uses a responsive grid, with one card per project. The project name is the main heading; location and simulation labels provide context. Read **Current step**, then choose **Continue** to open that project's guide. Use **Search projects** to narrow the grid by name, location or status.

Customers use a guided project page. It shows the current step and one relevant task, with a short explanation of what happens next. Future technical sections stay out of the main view. The project register offers **Continue** for each project; open it to resume from the saved server state.

For a draft, use **Continue to priorities**, then **Continue to submission**, then **Submit project brief**. Reviewing unchanged priorities does not create a new saved version. After submission the page guides qualification, invitations and the contractor recommendation. Select the contractor by name; no bid ID needs to be copied.

After award, the page shows the latest engineering plan, a pending purchase plan, or the next order awaiting release. An approval appears only when the preceding reviewer step is ready. If another participant is working, the page explains who is responsible; **Refresh status** checks for updates. Multiple draft orders are reviewed one at a time. When all current orders are closed, the final completion confirmation appears; server reconciliation remains mandatory.

Use **Review project details and previous decisions** to inspect a reached stage, change advanced settings where authorized, or open reports. **Return to current step** resumes the guide and preserves the draft review position. Supporting project documents use a simple upload without asking for a resource UUID. Contractor, supplier and reviewer workspaces retain their technical sections.

1. Create a solar project with name, region, separate DC/AC MW, INR budget, start and target dates. Set priorities and supplier guardrails. Review the brief, then submit it for contractor prequalification.
2. At **Find eligible contractors**, evaluate contractors. Capacity, service region and mandatory evidence are eligibility gates. Read failure reasons before comparing the eligible Factor Rating scores. Factor Rating shortlists contractors; it does not award the contract.
3. Invite the selected eligible contractors to one tender baseline and deadline. Each receives the same scope, terms and deadline. Preserve amendments as versions and give all invitees the common change.
4. After the deadline, review scope deviations and the technical evaluation. An evidenced omission may create an evaluated-cost adjustment. A lower mandatory technical specification remains noncompliant even if it is cheap. Compare the technical score, normalized commercial score and configured combined result; the academic default is 70:30 with a technical threshold of 70.
5. Approve the contractor award. Selecting an eligible contractor below rank one requires a recorded reason. The bid, evaluation, reason and award history remain available.

The tender bid BOQ and the detailed engineering BOQ are different records. A contractor award does not approve detailed material quantities or release a purchase order.

## Awarded contractor and reviewer: engineering baseline

The awarded contractor uses **Engineering BOQ** to submit versioned lines with stable line IDs, quantity, unit, specification and activity links. Submit a successor version when changing the design; compare the diff with the prior version. The independent reviewer evaluates the engineering baseline before customer approval. The customer approves or requests revision. Supplier RFQs must derive from the current approved engineering version.

Reviewers use their assigned project workspace and administrative queue to verify profiles and review technical evidence. An administrator must assign a reviewer to a new project. Versioned project templates can define reference scope and qualification rules; a custom solar brief supplies its own reference scope. Existing tender/decision snapshots retain their recorded configuration. Organizational relationships are checked when reviewing: a supplier cannot review its own offer by switching to another role. Reviewer authority does not confer customer purchasing authority.

## Contractor and suppliers: RFQs and quotes

In **Schedule**, the contractor defines activities, durations and finish-to-start predecessors, then links approved BOQ lines to installation activities. Cycles and invalid dependencies are blocked. Set material staging, safety and approval days before sourcing so required dates are visible to bidders.

In **RFQs & quotes**, create comparable packages from approved BOQ lines and invite eligible suppliers to a shared deadline. The supplier sees its invitations and its own submissions. Quote quantity, unit rate, freight, tax, discount, validity, lead time, warranty, production capacity and technical compliance on the required basis. Add required private evidence. Submitted revisions keep previous quotes intact.

Supplier profiles at `/profile` record service regions, category/unit capacity, certificate validity and other evidence. Saving a change creates an unverified revision; independent verification is required before it can establish eligibility. The displayed confidence and history sample size matter. Missing performance history uses the disclosed neutral academic rubric rather than fabricated results.

## Contractor: local AHP and TOPSIS

Customer priorities determine the approved cost, quality, schedule and risk group weights. Contractor pairwise comparisons allocate weights inside those groups. The experience preference remains a contractor-selection consideration and is not silently added to supplier criteria.

Use **AHP & TOPSIS** to create a session, define the local criteria and their benefit/cost direction, and enter reciprocal pairwise judgments on the displayed Saaty scale. Calculate local weights and consistency, then inspect each group. Local matrices contain one to seven criteria. Consistency is not applicable for one or two criteria; for larger matrices, approval requires the unrounded CR to be at most **0.10**. Revise inconsistent judgments and recalculate before approving weights. Global criterion weights are the approved group weight multiplied by the local weight.

Rank eligible quotes using current approved weights. Landed cost and lead time come from the submitted commercial terms; verified evidence supports quality. Inspect the eligibility failures, input matrix, normalization, weighted matrix, ideal/anti-ideal values, distances, closeness and ties. A low price cannot bring an ineligible supplier back into the ranking.

Negotiation creates a quote revision. Re-rank after quote, evidence, criterion, schedule or approved-weight changes. A new AHP session also requires recommendations using its current approved weights. Old runs remain evidence; a stale run cannot authorize an award. The interface may clear a recommendation after its sources change; calculate the current recommendation before proceeding.

## Contractor, reviewer and customer: feasible portfolio

In **Supplier portfolio**, compare the independent package winners with alternatives that satisfy the approved supplier-count limit, procurement budget, quality, capacity and required-date constraints. The academic allocation assigns one supplier to each package. Capacity is shared across applicable project reservations, not independently reusable for every package.

Read the tradeoffs in price, supplier count, TOPSIS score and effective cost before proposing the portfolio. A manual alternative must pass the same feasibility checks and requires a reason when it departs from the recommendation. Reviewer checks precede customer approval. The customer approves and reserves the effective procurement budget; provisional material amounts are replaced by the final material reservation under the disclosed open-book model. A blocked or stale proposal must be corrected before approval.

## Customer and suppliers: purchase orders

After the portfolio is approved, prepare draft orders in **Purchase orders**. Review the supplier, approved quantities, specifications, landed terms, staged deliveries and procurement dates. Only the customer can authorize release. Repeating a successful release does not create a second commitment.

A released order is historical evidence. Later schedule forecasts do not rewrite its terms. Before delivery/progress or receipt execution records exist, terms and line dates can use an explicit contractor proposal, independent review and customer-approved successor order. Quantity and price changes require a new approved engineering/procurement baseline; execution records also require that change process. Cancellation and re-sourcing follow the available controlled actions; they do not erase prior commitments or receipts.

Suppliers acknowledge their own released orders and record production/dispatch progress. A supplier's “delivered” status is a progress claim; it does not create a physical receipt or an accepted quantity.

## Schedule, physical receipts and quality

Material planning uses these dates:

| Date | Meaning |
| --- | --- |
| Required on site | Installation activity's earliest start minus material staging days. |
| Latest release | Required-on-site date minus chosen supplier lead time and safety days. |
| Latest initiation / Latest PO date | Latest release minus the approval period. |
| Procurement slack | Latest initiation relative to the calculation date. |

A long-lead transformer can require earlier purchasing than equipment installed before it. Revising a predecessor or milestone recalculates affected forecasts and slack. Read inbox alerts alongside the schedule; released contractual dates remain visible separately.

In **Receipts & quality**, the authorized site role records the actual delivery date and physical quantity against the released order line/tranche. Record partial deliveries separately. Inspect received goods and finalize accepted/rejected quantities that reconcile to the received amount. Excess receipts and duplicate inspection balances are blocked. Replacements reference the rejection and remain visible; they do not erase the rejected quantity.

Read the cohort disclosures with KPIs. On-time delivery uses commitments due by the report date and actual timely quantities. Quality acceptance uses finalized inspected quantities. Pending receipts and inspections are shown separately. A late partial delivery with defects must reduce the applicable measures while preserving the historical PO.

## Reports and history

**Reports** provides the project brief, prequalification, tender normalization/evaluation, engineering BOQ, supplier comparison, AHP, TOPSIS, portfolios, awards/negotiation, purchase orders, schedule/material dates, budget, delivery/quality performance, workflow KPI cohorts and academic study comparisons, according to your role. Read each workflow KPI numerator, denominator and version/cohort disclosure; repeated decision versions can count as separate observations. Customers receive approved supplier summaries; competing supplier offers remain confidential. Suppliers receive only reports supported by their own project relationship.

CSV exports include project identity/revision, date, source versions and the simulated-data disclosure. Exporting stores a frozen snapshot. **Previously frozen exports** retrieves that historical content subject to your current permission; later project changes do not rewrite it. Use the audit and version history when explaining a decision. Academic comparisons and sensitivity results describe frozen simulated inputs, not proven field savings or participant outcomes.

## When an action is blocked

Private attachments accept PDF, PNG or JPEG files up to 25 MB by default. The file picker shows the server's current limit and rejects oversized selections before upload. Project pages automatically identify permitted records by name. Before award, contractors attach supporting files to their own submitted proposal; company certificates belong to their profile. Project-level attachments become available to the awarded contractor. Customer and assigned reviewer access continues to follow their project roles.

| Message or status | Next action |
| --- | --- |
| Session unavailable / 401 | Sign in again. A reset or revoked session requires a new login. |
| Access denied / 403, or an unavailable record / 404 | Check the active workspace and legitimate relationship. Ask the workspace administrator to correct an assignment if required. |
| Revision changed / 409 | Reload the project and review the intervening change before submitting again. |
| Stale ranking, expired quote or changed evidence | Update the source and calculate a fresh eligible recommendation. |
| CR above threshold | Revise local pairwise judgments, calculate again and inspect the unrounded CR. |
| Budget, supplier limit, capacity or quantity violation | Correct the proposed quantities/selection or obtain a new approved configuration through the available workflow. |
| Invalid inputs / 422 | Correct the named fields, dates, units, evidence or dependencies. |
| File too large / 413 | Choose a file within the maximum size shown beside the file picker. |

The application retains the rejection reason where provided. Do not work around a blocked approval by changing roles or editing an old record. For account recovery or service problems, use the [operator guide](OPERATOR_GUIDE.md).
