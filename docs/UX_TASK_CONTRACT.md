# UX task contract

Status: working contract for the UX overhaul, following D-19. The TypeScript types and key lists live in `apps/web/lib/tasks.ts`; routes are planned in `apps/web/lib/routes.ts`; plain-language copy is planned in `apps/web/lib/vocabulary.ts`. FastAPI remains the only authority: these planned endpoints are read-only projections computed with the same relationship checks as the commands. The browser never decides what may be done; it only shows what the server says is available.

## Endpoints

| Endpoint | Purpose |
| --- | --- |
| `GET /api/v1/projects/{id}/tasks` | `ProjectTasks` for the active membership: current stage, relationship, tasks it can do now, waits on others. 404 under the same rule as `GET /projects/{id}`. |
| `GET /api/v1/tasks` | `HomeTasks` over every project the active membership is related to (same set as `GET /projects`), each entry with `project_id`, `project_name`, plus `organization_tasks` for administrators. |

Both compute from stored records and the current time (UTC instants; "past the deadline" means `now > deadline`). They write nothing and take no CSRF/idempotency headers.

## Stage derivation (`stage`, `terminal`)

The project status only moves forward and is a milestone view; the stage follows the sub-records, mirroring the guided customer journey (`customer-project.tsx`):

1. `COMPLETED` -> `stage = complete`, `terminal = completed`. `CANCELLED` -> `stage = complete`, `terminal = cancelled`.
2. No active contractor award: `DRAFT` -> `brief`; every other status -> `contractor`.
3. Awarded and the latest engineering BOQ is missing or not `APPROVED` -> `engineering`.
4. Awarded, BOQ approved, and (a portfolio is `PROPOSED`/`REVIEWED`, or there is no `APPROVED` portfolio and no current purchase order) -> `suppliers`.
5. Otherwise -> `orders`.

"Current purchase order" means status not in `SUPERSEDED`, `CANCELLED`. "Latest BOQ" is the highest `version`.

## Relationship (`relationship`)

| Value | Meaning (existing helpers in `core/security.py`) |
| --- | --- |
| `owner` | Customer member of the owning organization, not also a member of the awarded contractor (buyer). |
| `reviewer` | Admin member of the assigned reviewer organization, independent of the contractor. |
| `contractor` | Contractor member of the organization holding the active contractor award. |
| `invited_contractor` | Contractor member of an organization invited to the project's tender that holds no award. |
| `supplier` | Supplier member invited to an RFQ of the project or holding one of its purchase orders. |
| `none` | Related by no rule above. The project endpoint answers 404 instead, so servers never emit this value; clients use it only as a safe default before the first response. |

## Ordering, due dates and overdue

`tasks` and `waiting` are ordered: `overdue` first, then earliest `due_at` (nulls last), then catalog order below. `overdue = due_at is not null and due_at < now`. `count` is always at least 1.

## Task catalog (`tasks[]`)

A task is emitted only when the active membership's relationship matches and the condition holds. `record` is what the task is about (`null` where noted). The UI target is resolved by `taskPath()` in `routes.ts`.

| Key | Relationship | Shown when | Record / count / due |
| --- | --- | --- | --- |
| `brief.submit` | owner | status `DRAFT` | project |
| `contractor.run_shortlist` | owner | status `CONTRACTOR_PREQUALIFICATION` | project |
| `contractor.invite` | owner | status `CONTRACTOR_SHORTLISTED` and the latest shortlist has at least one eligible contractor | project |
| `contractor.submit_proposal` | invited_contractor | tender `OPEN`, `now <= deadline`, organization has no current `SUBMITTED` bid | tender; due = tender deadline |
| `contractor.evaluate` | reviewer | tender `OPEN`, `now > deadline`, no award, at least one current bid | tender; count = current bids |
| `contractor.award` | owner | status `CONTRACTOR_RECOMMENDED` and the latest `TENDER` run is not `STALE` with at least one ranking | run (TENDER) |
| `contractor.decide_no_qualifying` | owner | status `BID_EVALUATION` (evaluation done, nothing qualified), or tender `OPEN`, `now > deadline`, and zero current bids | tender |
| `engineering.submit_plan` | contractor | awarded and there is no BOQ, or the latest BOQ is `CHANGES_REQUESTED`/`REJECTED` | latest BOQ or `null` |
| `engineering.review` | reviewer | latest BOQ `SUBMITTED` and the reviewer is not its author | boq |
| `engineering.approve` | owner | latest BOQ `REVIEWED` | boq |
| `engineering.set_schedule` | contractor | latest BOQ `APPROVED` and no schedule version exists | boq |
| `suppliers.request_quotes` | contractor | latest BOQ `APPROVED` and at least one BOQ line is in no `OPEN` RFQ; count = uncovered lines | boq |
| `suppliers.submit_quote` | supplier | RFQ `OPEN`, supplier invited, no current quote by the organization, `now <= deadline` | rfq; due = RFQ deadline |
| `suppliers.reply_negotiation` | supplier | an open negotiation thread with this supplier whose latest note came from the contractor | rfq |
| `suppliers.weight_criteria` | contractor | RFQ `OPEN`, at least one current quote, no `APPROVED` non-`STALE` AHP run for the RFQ | rfq |
| `suppliers.rank_offers` | contractor | RFQ `OPEN`, an `APPROVED` non-`STALE` AHP run exists, and no non-`STALE` TOPSIS run is newer than the latest quote and that AHP run | rfq |
| `suppliers.propose_plan` | contractor | every `OPEN` RFQ has a current TOPSIS run and no portfolio is `PROPOSED`/`REVIEWED`/`APPROVED` | project |
| `suppliers.review_disclosure` | reviewer | portfolio `PROPOSED` with `requires_review` | portfolio |
| `suppliers.approve_plan` | owner | portfolio `REVIEWED`, or `PROPOSED` without `requires_review` | portfolio |
| `orders.prepare` | contractor | portfolio `APPROVED` with no current purchase order made from it | portfolio |
| `orders.release` | owner | at least one purchase order `DRAFT`; count = drafts | first draft; due = earliest `latest_release` among draft lines |
| `orders.acknowledge` | supplier | the supplier's purchase order is `RELEASED`; count = such orders | first such order |
| `orders.update_progress` | supplier | order `ACKNOWLEDGED`/`IN_EXECUTION` with a line whose delivery status is not `DELIVERED` | order; due = next tranche due date |
| `orders.record_receipt` | contractor | order `RELEASED`/`ACKNOWLEDGED` with a line whose received quantity is below the ordered quantity | order; due = earliest unreceived tranche due date |
| `orders.inspect` | contractor | a receipt has no inspection; count = such receipts | order |
| `orders.close` | contractor | order is not `CLOSED` and passes the same reconciliation check the close command applies | order |
| `orders.review_amendment` | reviewer | a PO amendment proposal awaits review | order |
| `orders.approve_amendment` | owner | a reviewed PO amendment awaits customer approval | order |
| `orders.confirm_completion` | owner | at least one current order, all current orders `CLOSED`, project not `COMPLETED` | project |

## Waiting catalog (`waiting[]`)

An entry means the membership has no action of its own but progress depends on another party. `party` names who must act (see privacy). `since` = creation time of the record the other party must act on. `due_at` is set only where a real deadline exists.

| Key | Relationships | Shown when | Party / due |
| --- | --- | --- | --- |
| `contractor.wait_for_proposals` | owner, reviewer | tender `OPEN`, `now <= deadline` | contractor (count = invited organizations without a bid); due = deadline |
| `contractor.proposal_submitted` | invited_contractor | organization has a current bid, tender `OPEN` and no award | before the deadline: customer; after: reviewer; due = deadline |
| `contractor.wait_for_evaluation` | owner | tender `OPEN`, `now > deadline`, at least one current bid, not yet evaluated | reviewer |
| `contractor.not_selected` | invited_contractor | an award exists and it is not this organization | `null` |
| `engineering.wait_for_plan` | owner, reviewer | awarded and there is no BOQ, or latest BOQ `CHANGES_REQUESTED`/`REJECTED` | contractor |
| `engineering.wait_for_review` | owner, contractor | latest BOQ `SUBMITTED` | reviewer |
| `engineering.wait_for_approval` | contractor, reviewer | latest BOQ `REVIEWED` | customer |
| `suppliers.wait_for_requests` | owner, reviewer | latest BOQ `APPROVED` and no RFQ exists | contractor |
| `suppliers.wait_for_offers` | contractor, reviewer | an `OPEN` RFQ has invited suppliers without a quote | supplier (count); due = earliest such RFQ deadline |
| `suppliers.wait_for_plan` | owner, reviewer | at least one RFQ exists and no portfolio is proposed or approved | contractor |
| `suppliers.quote_submitted` | supplier | organization has a current quote on an `OPEN` RFQ | contractor; due = RFQ deadline |
| `suppliers.wait_for_review` | owner, contractor | portfolio `PROPOSED` with `requires_review` | reviewer |
| `suppliers.wait_for_approval` | contractor, reviewer | portfolio `REVIEWED`, or `PROPOSED` without `requires_review` | customer |
| `orders.wait_for_orders` | owner, reviewer | portfolio `APPROVED` with no current purchase order | contractor |
| `orders.wait_for_release` | contractor, reviewer | a purchase order is `DRAFT` | customer |
| `orders.wait_for_acknowledgement` | owner, contractor | a purchase order is `RELEASED` | supplier |
| `orders.wait_for_delivery` | owner, contractor, reviewer | an order is `ACKNOWLEDGED`/`IN_EXECUTION` with goods not fully received | supplier; due = next tranche due date |
| `orders.wait_for_receipt` | supplier | the supplier recorded dispatch/delivery that is not yet received or inspected | contractor |
| `orders.wait_for_amendment_review` | contractor | a PO amendment proposal awaits review | reviewer |
| `orders.wait_for_amendment_approval` | contractor, reviewer | a reviewed PO amendment awaits customer approval | customer |
| `orders.wait_for_closure` | owner | current orders exist and not all are `CLOSED` | contractor |
| `orders.wait_for_completion` | contractor, reviewer, supplier | all current orders `CLOSED` and project not `COMPLETED` | customer |

A key never appears in both `tasks` and `waiting` for the same record and membership.

## Organization tasks (`organization_tasks[]`, administrators only)

| Key | Shown when | Count |
| --- | --- | --- |
| `admin.verify_profile` | profiles in `UNVERIFIED` status exist that the administrator may verify (independent of their own organization) | number of such profiles |
| `admin.assign_reviewer` | projects without an assigned reviewer exist (same set as `GET /admin/reviewer-queue`) | number of such projects |

## Label formats (`record.label`; also produced by `lib/names.ts`)

| Kind | Label |
| --- | --- |
| project | project name |
| tender | `Tender v{version}` |
| bid | `{organization name} proposal v{version}` |
| boq | `Engineering plan v{version}` |
| schedule | `Schedule v{version}` |
| rfq | package name |
| quote | `{supplier name} · v{version}` |
| run, kind AHP | `Weights (AHP) · {package name}` |
| run, kind TOPSIS | `Offer ranking (TOPSIS) · {package name}` |
| run, kind TENDER | `Contractor evaluation` |
| run, kind SHORTLIST | `Contractor shortlist` |
| portfolio | `Purchase plan v{n}`, n = position by creation time among the project's portfolios, starting at 1 |
| po | `Order {n} · {supplier name}`, n = position by creation time among the project's purchase orders, starting at 1 |
| receipt | `Receipt {n} · {order label}`, n = position by receipt date within the order |
| amendment | `Order change {n} · {order label}` |
| profile | organization name |

## Privacy rules (NFR-14)

- Entries are generated only for records the membership can already read through the existing endpoints; no task, wait, label or count may reveal a competitor's bid, quote, price, name or existence to an invited contractor or supplier.
- `party.org_name` is non-null only when the viewer can already obtain that organization's name through an authorized endpoint (customer and staff see the awarded contractor and reviewer; the customer sees the selected suppliers on a plan and orders; a supplier sees the customer organization only through its own orders). Otherwise `null` and the UI uses the role name.
- `contractor.not_selected` and counts of other parties' responses are the only places a viewer learns about other organizations' participation, and only as counts.
- Wrong workspace, wrong organization or no relationship returns the same 404 as the project endpoints.

## Routes

Stage pages (all under `/projects/{id}`): `` (Now page), `/brief`, `/contractor`, `/engineering`, `/suppliers`, `/orders`, `/reports`. Full-page editors: `/brief/priorities`, `/contractor/proposal`, `/contractor/evaluation`, `/engineering/plan`, `/engineering/schedule`, `/suppliers/request`, `/suppliers/plan`, `/suppliers/{rfqId}`, `/suppliers/{rfqId}/quote`, `/suppliers/{rfqId}/weights`, `/orders/{poId}`, `/orders/{poId}/receipt`. Organization pages: `/workspace` (Home), `/projects`, `/inbox`, `/profile`, `/profile/edit`, `/admin`, `/admin/{verification,reviewers,templates,accounts,audit}`.

Legacy hash links (`/projects/{id}#<hash>`) redirect: `overview`->`/brief`, `contractors`->`/contractor`, `engineering`->`/engineering`, `schedule`->`/engineering`, `sourcing`->`/suppliers`, `decisions`->`/suppliers`, `portfolio`->`/suppliers`, `orders`->`/orders`, `receipts`->`/orders`, `reports`->`/reports`.

Decisions that open a confirmation dialog (approve, release, award, review) live on their stage page; `taskPath()` links there. Editors that need a whole page link to the editor route.
