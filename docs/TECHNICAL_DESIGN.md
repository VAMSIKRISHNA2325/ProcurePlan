# Technical design v1

Source: ProcurePlan Solar PRD 1.0, all 49 FR, 15 NFR and 15 AS. Academic defaults D-01 through D-18 apply; mentor validation is pending. No certified engineering, payments, ERP, split awards or autonomous award decisions are included.

## Runtime boundary

Next.js App Router and TypeScript present four workspaces. /api/v1 is forwarded to a Python FastAPI modular monolith. PostgreSQL, SQLAlchemy 2 and Alembic store domain records. Pure Python decision functions use NumPy and bounded OR-Tools allocation. A PostgreSQL outbox worker creates private in-app notifications. Docker Compose provides PostgreSQL, API, web, worker and Nginx. No second authentication or decision engine exists in Next.js.

## Identity and relationships

Users have verified organization memberships with customer, contractor, supplier and admin roles. Server-managed random sessions store token hashes, selected membership, expiry, revocation and CSRF hash. Every mutation checks origin and CSRF. Roles are reloaded per request. Policies check membership, organization, project ownership, reviewer assignment, tender/RFQ invitation, contractor award and resource state. Administrative access does not grant buyer authority. An actor cannot approve their own commercial submission through workspace switching.

Private documents retain actor, organization, project/resource linkage, generated key, MIME, size and SHA-256. Safe downloads are attachments after the same resource policy check. Reports and notifications use explicit role projections; customer summaries omit competitor quotes.

## Persistence and concurrency

Relational IDs and foreign keys connect identity, projects, tender invitations, bid revisions, engineering BOQ revisions, RFQs, quote revisions, decision runs, portfolios, awards, POs and receipt/inspection events. JSONB holds immutable typed snapshot detail and calculation matrices; it does not replace parent foreign keys or monetary columns. Numeric money uses Decimal, half-up line rounding to INR 0.01. Quantity units are explicit.

Commands lock the project/resource row, validate expected_revision, recheck source versions and append audit/outbox in one transaction. Idempotency records are scoped to actor+command+key, bind a payload hash and retain the response. Conflicting key reuse returns 409. A unique active contractor award and per-package supplier award prevent races. Approval reserves the effective cost under the project lock; release consumes that reservation without adding it again. A quote, baseline, preference or schedule revision invalidates unapproved dependent runs. Released PO snapshots remain immutable.

## Vertical slices and gates

00 establishes contracts and independent fixtures; 01 persistence and operations; 02 identity/private evidence; 03 project priorities and shortlist; 04 normalized tender and award; 05 engineering BOQ; 06 RFQ/private offers; 07 hierarchy/AHP/TOPSIS; 08 negotiation/feasible allocation; 09 DAG dates and POs; 10 receipt/inspection/outbox; 11 reports/experiments; 12 role, concurrency, security, latency and accessibility checks; 13 restore and handover. Dependencies and acceptance gates remain in MASTER_TRACKER.csv. Tests cover API, PostgreSQL transactions and independent browser sessions. Code alone never closes a gate.

## Agreed implementation contracts and ownership

The lead owns app/models.py, app/core/*, app/main.py, migrations, manifests, infrastructure, seed, test integration and trackers. The decision agent owns app/decision/* and tests/unit/test_decisions.py. The workflow agent owns app/modules/workflow.py and app/modules/schemas.py. The UI agent owns apps/web/app/*, apps/web/components/* and apps/web/lib/*; package inputs and lockfiles remain lead-owned.

Workflow router prefix is /api/v1. Dependencies are app.core.security.current_actor and app.core.db.get_db. Actor exposes user, membership, user_id, org_id, role. Policy functions require_role(actor,*roles), project_access(db,actor,project_id,write=False), awarded_contractor(db,actor,project), reviewer(db,actor,project), buyer(actor,project). Mutations use app.core.commands.command(db,actor,project,action,payload,key,expected_revision,handler) and emit(db,actor,project,event,payload,recipients=[]). The helper commits only after handler and audit/outbox succeed. HTTP handlers use Pydantic request types and JSON-safe responses.

The exact table/class attributes and endpoints are in DATA_DICTIONARY.md and API_CONTRACT.md. Agents must report a needed contract change before using a divergent field or route. Integration belongs to the lead.
