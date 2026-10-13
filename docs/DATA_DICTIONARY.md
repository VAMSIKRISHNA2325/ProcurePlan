# Data dictionary v1

All IDs are UUID strings, created_at is UTC, money is numeric(18,2), unit rates numeric(18,6), quantity numeric(18,4). JSONB defaults are separate objects. All parent relations use restrictive foreign keys. Snapshot payloads are immutable once submitted. Mutable aggregates carry integer revision, initially 1.

| SQLAlchemy class / table | Fields beyond id and created_at | Constraints / purpose |
| --- | --- | --- |
| Organization / organizations | name, simulated bool | Legal commercial actor |
| User / users | email, name, password_hash, active | Unique normalized email |
| Membership / memberships | user_id, org_id, role, active | Unique user/org/role; assigned roles only |
| Session / sessions | user_id, membership_id nullable, token_hash, csrf_hash, expires_at, revoked | Unique token hash; no plaintext secrets |
| Profile / profiles | org_id, kind, status, data JSONB, revision | Unique org/kind; VERIFIED gates participation; data includes capacities, regions, certificates, history |
| Project / projects | owner_org_id, reviewer_org_id nullable, name, status, capacity_dc, capacity_ac, location, region, budget, currency, start_date, target_date, fee, works, contingency, reserved, contractor_org_id nullable, simulated, revision | Positive capacities/budget; nonnegative commitment columns; exact PRD status vocabulary |
| Preference / preferences | project_id, version, data, approved, actor_id | Unique project/version; strategic groups, mapping and guardrails |
| Tender / tenders | project_id, version, deadline, status, data, revision | Common reference scope, weights, threshold, terms; immutable open baseline |
| Invitation / invitations | project_id, tender_id nullable, rfq_id nullable, org_id, kind, baseline_version | Exactly one tender or RFQ; unique parent/org |
| Bid / bids | project_id, tender_id, org_id, version, data, total, materials, fee, works, status, actor_id | Unique tender/org/version; preliminary BOQ stays in bid snapshot |
| Boq / boqs | project_id, version, status, data, actor_id, reviewer_id nullable, approver_id nullable | Unique project/version; stable line IDs/quantity/unit/spec/activity in data; independent engineering snapshot |
| Rfq / rfqs | project_id, boq_id, package, version, deadline, status, data, revision | Quantity, unit, spec, warranty, ROS, categories, documents, terms |
| Quote / quotes | project_id, rfq_id, org_id, version, baseline_version, data, total, status, actor_id | Unique RFQ/org/version; explicit landed components and validity |
| DecisionRun / decision_runs | project_id, rfq_id nullable, kind, data, input_hash, algorithm_version, status, actor_id | Immutable inputs/result/intermediates; staleness is explicit |
| Portfolio / portfolios | project_id, run_ids JSONB, data, total, status, actor_id, approver_id nullable, revision | Exact current quote versions; capacity reservations and guardrails |
| Award / awards | project_id, kind, resource_id UUID, org_id, bid_id nullable, quote_id nullable, run_id, portfolio_id nullable, active, data, actor_id, approver_id nullable | Partial unique active project contractor; partial unique active resource supplier |
| PurchaseOrder / purchase_orders | project_id, supplier_org_id, portfolio_id, status, total, data, actor_id, approver_id nullable, released_at nullable, revision | Draft source lines and frozen released terms; controlled amendments |
| Schedule / schedules | project_id, version, data, actor_id | Unique project/version; activity DAG and material links; forecast only |
| Delivery / deliveries | project_id, po_id, line_id, status, data, actor_id | Supplier progress distinct from physical receipt |
| Receipt / receipts | project_id, po_id, line_id, quantity, received_date, data, actor_id | Positive quantity; cumulative original and replacement totals separate |
| Inspection / inspections | project_id, receipt_id, accepted, rejected, data, actor_id | Nonnegative inspected quantities; one final inspection per receipt |
| Note / notes | project_id, resource_id, kind, org_id nullable, data, actor_id | Common tender clarifications, private RFQ negotiation, controlled amendment/performance evidence and frozen report snapshots |
| Document / documents | project_id nullable, org_id, resource_kind, resource_id nullable, filename, storage_key, mime, size, sha256, actor_id | Private keys; allowlisted attachments only |
| Audit / audit_logs | project_id nullable, actor_id, org_id, action, data | Append only; no passwords/tokens; exact source IDs |
| Outbox / outbox | event, dedupe_key nullable, data, attempts, available_at, processed_at nullable | Same transaction as important actions; payload carries project/recipient scope, unique deadline dedupe key, bounded retry/dead-letter state |
| Notification / notifications | user_id, project_id nullable, outbox_id, title, destination, read_at nullable | Unique outbox/user; no competitor commercial payload |
| Idempotency / idempotency | actor_id, action, key, payload_hash, response | Unique actor/action/key; mismatch fails |
| ResetToken / reset_tokens | user_id, token_hash, expires_at, consumed_at nullable | Single use hashed secret |
| AuthAttempt / auth_attempts | identity_hash, succeeded, created_at | Persisted login/reset rate limit, no credentials |
| ConfigTemplate / config_templates | kind, name, version, data, reason, actor_id | Unique kind/version; tender, supplier or project settings; immutable versioned template and audited reason |

Project summary states are a milestone view; per-package states govern concurrent sourcing/execution. Approved customer mappings and supplier guardrails are versioned preferences. Profile data uses explicitly dimensioned capacity resources: category, unit, window, amount. Calculations retain frozen evidence sources and sample confidence labels.

There are 30 domain tables, excluding Alembic's version table. The current model and four migrations are authoritative. REPORT_SNAPSHOT notes store exact escaped CSV bytes, source versions and generation metadata; current relationship policies protect archived retrieval. Custom project type/reference scope is retained in the versioned preference payload rather than a second browser-owned project record. Notifications are user scoped and support stable 100-row pagination; unread count is calculated over the entire user's inbox.
