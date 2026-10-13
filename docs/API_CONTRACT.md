# API contract v1

Same-origin /api/v1. All authenticated responses are private/no-store. UUID IDs; money as decimal strings; events UTC ISO timestamps; project schedule dates ISO dates (Asia/Kolkata calendar days). Errors have detail and request_id. 401 unauthenticated, 403 unauthorized, 409 stale/conflicting state, 422 invalid input. Commands send X-CSRF-Token, Idempotency-Key, and expected_revision. Authentication is entirely FastAPI-owned.

## Foundation

- GET /health; GET /ready (real DB readiness).
- POST /auth/login {email,password}; GET /auth/me returns {user:{id,name,email},memberships:[{id,role,org_id,org_name}],active_membership,csrf_token}; POST /auth/workspace {membership_id}; POST /auth/logout; POST /auth/reset-request {email}; POST /auth/reset {token,password}.
- GET /profiles; GET /profiles/me; PUT /profiles/me {data,expected_revision}; POST /profiles/{id}/verify {status,reason,expected_revision} (admin, audit).
- GET /notifications?unread_only=false&offset=0 returns notifications (at most 100), exact whole-user unread count, filtered total, offset and has_more. Stable newest-first ordering uses created_at and ID. POST /notifications/{id}/read only affects that user's notification.
- POST /documents (multipart project_id/resource_kind/resource_id/file); GET /documents/{id}/download.
- GET /admin/audit; POST /admin/reviewer {project_id,org_id,reason}; CLI initializes first admin.

## Project and contractor

- GET /projects; POST /projects {name,capacity_dc,capacity_ac,location,region,budget,start_date,target_date,priorities,guardrails}; GET /projects/{id}; PATCH /projects/{id} draft edit with expected_revision.
- POST /projects/{id}/submit; POST /projects/{id}/preferences (new approved version, normalized strategic weights and explicit supplier mapping).
- GET /projects/{id}/shortlist; POST /projects/{id}/shortlist/run; POST /projects/{id}/tenders {org_ids,deadline,reason,expected_revision}; GET /projects/{id}/tenders.
- GET /tenders/{id}; POST /tenders/{id}/bids {data,total,materials,fee,works,expected_revision}; GET /tenders/{id}/bids (customer/reviewer all, contractor own).
- POST /tenders/{id}/clarifications {message,org_id?,expected_revision}; POST /tenders/{id}/reopen {deadline,reason,expected_revision}; POST /tenders/{id}/evaluate {evaluations:[{bid_id,technical_scores,compliant,adjustments,reason}],expected_revision}.
- POST /projects/{id}/contractor-award {bid_id,run_id,reason,expected_revision}; POST /projects/{id}/reject-bids; POST /projects/{id}/cancel-award {reason,expected_revision}, blocking unresolved commitments.

## Engineering and sourcing

- GET/POST /projects/{id}/boqs; POST body {lines,change_summary,expected_revision}; POST /boqs/{id}/review {decision,reason,expected_revision}; POST /boqs/{id}/approve {decision,reason,expected_revision}; GET /boqs/{id}/diff.
- GET/POST /projects/{id}/rfqs; POST {boq_id,package,line_ids,org_ids,deadline,warranty,expected_revision}; GET /rfqs/{id}; POST /rfqs/{id}/amend {data,deadline,reason,expected_revision}.
- GET/POST /rfqs/{id}/quotes; POST {data,total,expected_revision}; GET /quotes/{id}; POST /rfqs/{id}/negotiations {org_id,message,expected_revision}.
- POST /rfqs/{id}/ahp {groups,criteria,expected_revision}; POST /runs/{id}/approve {expected_revision}; GET /projects/{id}/runs; POST /rfqs/{id}/rank {ahp_run_id,expected_revision}; GET /runs/{id}; POST /runs/{id}/replay.

## Allocation and execution

- POST /projects/{id}/portfolios {run_ids,selections?,reason?,disclosures?,expected_revision}; GET /projects/{id}/portfolios; POST /portfolios/{id}/approve {reason,expected_revision}.
- GET/POST /projects/{id}/schedule; POST {activities,links,change_summary,expected_revision}.
- GET/POST /projects/{id}/purchase-orders; POST {portfolio_id,expected_revision}; GET /purchase-orders/{id}; POST /purchase-orders/{id}/release {expected_revision}; POST /purchase-orders/{id}/acknowledge {expected_revision}; POST /purchase-orders/{id}/amend {data,reason,expected_revision} requires controlled buyer/reviewer approvals.
- POST /purchase-orders/{id}/deliveries {line_id,status,data,expected_revision}; POST /purchase-orders/{id}/receipts {line_id,quantity,received_date,replacement_for?,expected_revision}; POST /receipts/{id}/inspect {accepted,rejected,reason,expected_revision}; GET /projects/{id}/performance.
- GET /projects/{id}/reports/{family}; GET /projects/{id}/reports/{family}.csv; GET /projects/{id}/audit. Report families: brief, shortlist, scope, contractor-ranking, boq, quotes, ahp, topsis, portfolio, awards, purchase-orders, schedule, budget, performance. Confidential report families require assigned contractor/reviewer.

## UI conventions

Shared login; assigned workspace selector; role navigation. /workspace holds stage, next action, approvals and project list. /projects/{id} renders overview, shortlist/tender, engineering BOQ, sourcing/decision, portfolio, orders, schedule, deliveries and reports according to backend role projection. Forms show stale and validation errors. Material approvals show a review dialog with source versions and reason. No totals or permissions are trusted from the browser.

## Implemented additions and final contract

The generated [openapi.json](openapi.json) is the exact route/request contract; [contracts.ts](../apps/web/lib/contracts.ts) is generated from its DTO schemas. ProjectCreate supports ground_mounted_solar or custom project_type and a validated optional reference_scope. RFQs retain package-specific required evidence and certificates; missing mandatory documents excludes an offer before ranking.

GET /projects/{id}/exports lists private archived exports; GET /exports/{id} returns immutable CSV bytes after current relationship checks. Reports also include study and operations families. Study counterfactuals disclose frozen input versions and have no award authority; real participant usability is NOT_MEASURED.

POST /portfolios/{id}/cancel cancels unreleased procurement reservations with a reason; released commitments block ordinary cancellation. POST /purchase-orders/{id}/close requires original quantities, finalized inspections and rejected-goods replacements to reconcile. POST /projects/{id}/complete is customer-only and additionally checks closed order quantities, units and specifications against every latest approved engineering BOQ line. A later approved increase cannot be completed against old closed quantities.

Released purchase-order amendments preserve original terms and require independent reviewer/customer approval. This release supports controlled terms/date amendments before execution. Financial or quantity changes require a fresh approved baseline and sourcing rather than rewriting released commercial evidence.
