# ProcurePlan Solar End to End Implementation Plan

Prepared for Codex implementation and the four member IPE project team. Planning baseline dated 14 October 2026. Source: ProcurePlan Solar Product Requirements Document version 1.0 dated 10 October 2026, supplied in this conversation.

## 1 Purpose and completion boundary

Build ProcurePlan Solar as a persistent, authenticated procurement application for ground mounted solar projects. Implement the complete chain from a customer brief through contractor selection, approved BOQ and BOM, supplier sourcing, purchase orders, delivery, inspection and decision reports. The deliverable is working software with traceable calculations and repeatable deployment, not only screens or an offline demonstration.

This implementation scope includes every P0 and P1 functional requirement in the PRD. P0 is the minimum viable workflow; P1 completes the requested software, including multiple roles per account, clarifications, portfolio alternatives, dependency checks, schedule changes, deliveries, inspections, performance and notifications. PRD section 20 future features remain outside version 1: payments, ERP integrations, live tracking, autonomous awards, certified engineering design, split quantity awards and nationwide public onboarding.

The attached build kit is a plan and execution scaffold. It does not contain an implemented application or claim that any software tests have passed. All tracker rows begin as NOT_STARTED. The existing offline prototype was described by the PRD but was not supplied for code inspection; Codex must inspect it if available before deciding what to reuse.

Completion requires a real PostgreSQL workflow through all four workspaces, all FR and NFR checks, all 15 PRD acceptance scenarios, calculation reference evidence, clean installation, and a tested backup and restore. Local academic readiness and an actual hosted release are separate completion states. A missing cloud account can block hosting without blocking local implementation.

## 2 How to use this kit

1. Extract the ZIP into the root of the intended ProcurePlan repository, keeping its docs and trackers folders together. If the repository already uses those paths, merge the files carefully instead of replacing existing work.
2. Keep the supplied PRD under docs/source. Read README_START_HERE.md and this plan before implementation.
3. Open the repository in VS Code with Codex. Paste CODEX_KICKOFF_PROMPT.md into the first implementation session. The prompt tells Codex to inspect the repository, create its technical design, and then execute the phases.
4. Merge AGENTS_PROCUREPLAN_TEMPLATE.md into the repository instructions only after reading any existing AGENTS.md. Preserve applicable existing rules.
5. Use CODEX_RESUME_PROMPT.md in later sessions. Codex must recover progress from files and evidence rather than assume the previous session finished.
6. Demonstrate each completed phase using the seeded case and update the trackers. Do not mark a requirement complete merely because its page renders.

## 3 Product decisions and working defaults

The PRD deliberately leaves some choices open. The following are proposed, configurable implementation defaults, not additional facts from the PRD. Record them in DECISIONS.md during Phase 00. Proceed with academic development using these defaults unless the user changes them; obtain mentor validation before claiming the study assumptions are approved. Changing a default must create a new configuration version and invalidate affected unapproved decisions.

| Decision | Working default | Consequence |
| --- | --- | --- |
| Buyer of record | Customer organization | Contractor prepares orders; authorized customer releases them. |
| Commercial model | Open book procurement management | Compare preliminary total project estimate plus fee on a common basis; later material commitments replace the estimate rather than being added twice. |
| Demonstration scale | 5 MW primary case with DC and AC capacity stored separately | Matches AS-01; values and engineering quantities are labelled simulated and reviewed. |
| Contractor award | 70 percent technical, 30 percent commercial; technical threshold 70 of 100 | Configurable per tender, frozen before bids open. Factor Rating is excluded from final award score. |
| Currency and units | INR, centralized unit catalogue, English first | No currency conversion or tax filing. Record tax treatment and freight inclusion explicitly. |
| Reviewer | Project assigned technical reviewer, administrable through the admin workspace | Review technical compliance and BOQ before customer approval. Administrator status alone does not grant buyer authority. |
| Supplier award | One supplier per procurement package | RFQs may contain multiple lines; full software compares unconstrained and limited supplier portfolios. |
| Priority mapping | Five customer groups for contractor selection; four supplier groups | Supplier experience is not silently introduced as a fifth group. Show and save the mapping described in section 8. |
| Time | UTC event timestamps; project timezone Asia/Kolkata; calendar days for planning | Date only schedule calculations use the project calendar. Deadlines remain exact timezone aware instants. |
| Quote access | Assigned contractor sees invited supplier offers; customer sees approved summaries | Supplier and contractor competitors cannot read each other's offers, documents, exports or notifications. |
| Approval policy | Reviewer validates technical changes; customer approves BOQ, supplier portfolio and PO release | A normal implementation default stronger than the PRD's conditional supplier award approval. Avoid self approval through workspace switching. |
| Hosting | Local Docker Compose first, same containers on one chosen host later | Provider independent. Paid provisioning is a later, explicit action. |
| External services | In app notifications; local private evidence storage | Email and object storage are adapters, not prerequisites for completing local software. |

Technical specification, certification and genuine capacity failures are hard eligibility failures. A customer cannot simply override them. A configurable budget, supplier count or requested date can change only through an explicit approved amendment that causes re-evaluation. Record conflicts of interest and require an independent reviewer for related party selections.

## 4 Architecture and repository organization

Use the PRD's modular monolith direction. Select Next.js with TypeScript for the web interface, Python FastAPI for all domain APIs and calculations, and PostgreSQL for persistent records. Use SQLAlchemy and Alembic for transactions and migrations, Pydantic for request and response validation, NumPy for numeric calculations, and OR-Tools for the bounded portfolio model. Pandas is useful for imports and study exports, not required inside every request.

Keep the browser, Next.js and FastAPI responsibilities clear. The browser renders forms and explanations. Next.js supplies layouts and presentation. FastAPI owns authentication, permissions, transitions, calculations and writes. Do not implement a second competing authentication or award engine in Next.js. Publish /api/v1 under the same origin through a reverse proxy; authenticated responses must not be shared through public caches.

Use server managed opaque sessions in HttpOnly cookies rather than storing bearer credentials in localStorage. Persist only a hash of each random session token in PostgreSQL, with expiry and revocation. Protect mutating requests with CSRF tokens and origin validation. Use an established Argon2id password library and its maintained configuration. Keep secrets in environment injection, not committed files.

Use Secure cookies under HTTPS, bounded session lifetime, session rotation after authentication, and rate limits for login and reset attempts. Password reset tokens must be single use, short lived and stored hashed; reset responses must not reveal account existence. For uploads, enforce an explicit extension and MIME or file signature allowlist, byte size limit and generated storage key outside the public webroot. Quarantine unsafe files, disallow executables and active HTML, serve downloads as authenticated attachments, and apply the project's document access policy on every request.

At Phase 00, check current official documentation, choose supported mutually compatible framework, Python, Node and PostgreSQL versions, and lock them. Do not install an unspecified latest release repeatedly. Record runtime versions, lockfiles, container base digests and the calculation algorithm version in the build manifest. This plan deliberately avoids unverified future patch pins.

| Repository location | Responsibility |
| --- | --- |
| apps/web | Next.js pages, role layouts, forms, accessible tables, charts and API client |
| apps/api/app/core | Configuration, sessions, authorization, errors, logging and transaction helpers |
| apps/api/app/modules | Identity, profiles, projects, tenders, BOQ, sourcing, procurement, schedule, delivery and reports |
| apps/api/app/decision | Pure eligibility, factor rating, tender, AHP, TOPSIS, allocation and scheduling functions |
| apps/api/alembic | Reviewed, ordered database migrations |
| apps/worker | Same backend package running notification and export jobs from a database outbox |
| tests/unit and tests/integration | Calculation fixtures, policy checks and PostgreSQL transaction tests |
| tests/e2e | Playwright scenarios using separate customer, contractor, supplier and reviewer sessions |
| fixtures | Versioned simulated input case, expected results and CSV or workbook references |
| infra | Compose files, proxy configuration, environment examples and backup scripts |
| docs | PRD, technical design, calculations, API contract, runbooks and decision records |
| trackers | Tasks, blockers, test evidence, change history and next session handoff |

Do not start with microservices, Redis, Kubernetes, a message broker or an AI agent procurement subsystem. A worker can poll a PostgreSQL outbox and retry safely. Calculation functions should accept typed inputs and return typed outputs without database or HTTP dependencies. Route handlers validate, authorize and call services; services own transactions; repositories isolate data access. Add professional comments explaining domain reasons and invariants, not every obvious line.

Local Compose services are web, api, postgres, worker and reverse proxy, plus persistent database and private upload volumes. A local mail capture service is optional for testing password resets. Health checks distinguish process health from database readiness. Migrations run as a controlled one time job, not concurrently in every API worker.

## 5 Data model and integrity contract

Create a field level data dictionary during Phase 01. Use UUID identifiers, foreign keys, explicit states, created_at, updated_at and actor fields. Organization membership and project assignments provide relationship access. Separate commercial roles from the active workspace so changing the workspace cannot create new privileges.

| Entity group | Essential records and fields |
| --- | --- |
| Identity | users, organizations, memberships, role grants, sessions, password reset tokens; status, token hash, expiry, revocation and granted_by |
| Profiles | contractor and supplier profiles, categories, service areas, evidence, verification decisions, capacity by category and time window, historical performance |
| Project | owner organization, capacity DC and AC, location, budget, currency, calendar, target dates, contracting model, lifecycle summary, project assignments |
| Preferences | immutable versions of strategic weights, supplier mapping, guardrails, criteria definitions and approval thresholds |
| Contractor decision | eligibility results and reasons, factor runs, source values, normalization bounds, scores, evidence and shortlist invitations |
| Tender | baseline version, reference scope, scoring rubric, deadlines, invitations, clarifications, reopened rounds and proposal versions |
| Evaluation | bid line mappings, deviations, reviewer adjustments, technical rubric scores, commercial basis and final calculation runs |
| Contractor award | exact bid version, final evaluation run, customer approval, override reason, active flag and cancellation history |
| BOQ and BOM | logical line IDs, revision IDs, parent assemblies, quantity, unit, specification, scope ownership, activity links, version diff and approval |
| Sourcing | RFQ versions, invitations, line quantities and dates, supplier quote revisions, item costs, freight, tax basis, validity and terms |
| Supplier decisions | criteria version, AHP matrix, local and global weights, CR, TOPSIS matrix and distances, allocation constraints, results and exception requests |
| Procurement | supplier award versions, approvals, capacity reservations, POs, immutable released PO lines, amendments and supplier acknowledgements |
| Execution | schedule versions, activities, dependencies, material requirements, shipments, receipt events, inspections, rejection disposition and performance aggregates |
| Evidence and operations | private document metadata and hashes, audit events, outbox events, notifications, export jobs and calculation artifacts |

Store money in fixed precision Decimal and PostgreSQL numeric, serialized as decimal strings. Use a centrally specified rounding rule, initially half up to two currency decimals at line totals; persist unit rates at higher precision and reconcile totals. Store quantities with explicit units; never add kW, kWp and MW without a deliberate conversion. Numeric decision calculations use float64, full precision internally and rounded display values only.

Required database controls include unique tender plus contractor plus revision, unique RFQ plus supplier plus revision, one active contractor award per project, one active supplier award per package, unique membership on user_id plus organization_id plus role, positive quantities and nonnegative prices. Use a partial unique index where the rule applies only to active records. Submitted or approved revisions are immutable; create amendments instead of updating historical payloads.

Every calculation run stores canonical input snapshot, input hash, source revision IDs, criteria and weight versions, algorithm version, actor, timestamp, result and warnings. Preserve source matrices and intermediate outputs. Reproduction compares the same snapshot under the pinned environment with documented numeric tolerance; do not promise bit identical output across arbitrary solver versions.

Every important transition writes its domain state, audit event and outbox event in one transaction. Use an expected revision counter for draft edits and return 409 on stale writes. For awards, budget commitments, receipt quantities and releases, lock the relevant rows and recheck the latest state inside the transaction. Use a client idempotency key with payload hash for material commands so retries return the original outcome and conflicting payloads cannot reuse the key.

Keep calculation staleness explicit. Quote, preference, criteria, BOQ, tender or schedule revisions invalidate dependent unapproved runs, recommendations and drafts. Approved historical results remain readable. An existing released PO changes only through a controlled amendment; recalculation must never silently rewrite its price, quantity or promised date.

## 6 Permissions and workflow states

Apply one reusable policy layer to APIs, list queries, file downloads, exports, notifications and background jobs. Check authenticated user, active organization, role, project relationship, invitation or award relationship, action and resource state. Never accept a client supplied owner ID as proof of permission. Return 401 when authentication is absent and a consistent 403 or non-enumerating 404 for forbidden resources; retain the actual security event internally.

| Actor | Allowed responsibility | Important boundary |
| --- | --- | --- |
| Customer | Own brief, priorities, contractor invitations and award; BOQ approval; final supplier and PO approval | Cannot access another customer's project or confidential competing supplier quote payloads. |
| Contractor | Own invited tender bid; awarded project BOQ, RFQs, decision analysis and draft orders | Cannot access competitor bids or another contractor's project; cannot release as buyer without separately assigned authority. |
| Supplier | Own profile, invited RFQs, own revisions, own POs and shipment updates | Cannot see competitors, contractor evaluation worksheets or unrelated documents. |
| Reviewer | Assigned verification, technical evaluation, normalization and technical approval | Needs project assignment; cannot approve its own interested commercial submission. |
| Administrator | Account administration, templates, criteria and authorized audit | No automatic customer spending authority; privileged actions need a reason and audit. |

Implement the exact project status vocabulary from PRD section 11.3: DRAFT, CONTRACTOR_PREQUALIFICATION, CONTRACTOR_SHORTLISTED, TENDER_OPEN, BID_EVALUATION, CONTRACTOR_RECOMMENDED, CONTRACTOR_AWARDED, DETAILED_BOQ_REVIEW, BOQ_APPROVED, SUPPLIER_SOURCING, SUPPLIER_EVALUATION, PROCUREMENT_APPROVAL, PO_RELEASED, IN_EXECUTION, COMPLETED and CANCELLED.

Treat that status as a milestone summary, not the only authorization control. Different packages can be sourcing, ordered and delivered concurrently. Render a per-package stage and completion counters; the project can remain IN_EXECUTION while an uncommitted package is revised. Do not regress the entire project automatically because one package needs work.

| Resource | Normal states and guarded transitions |
| --- | --- |
| Tender | DRAFT to OPEN to CLOSED to EVALUATED to AWARDED; all rejected creates a new round; reopen requires authorized reason and common deadline update. |
| Bid or quote revision | DRAFT to SUBMITTED to SUPERSEDED or WITHDRAWN; submitted payload never changes; late revision requires an explicitly open round. |
| BOQ revision | DRAFT to IN_REVIEW to TECHNICALLY_APPROVED to CUSTOMER_APPROVED; rejection returns a new draft revision; old approved versions remain. |
| Decision run | DRAFT or CALCULATED to VALIDATED to APPROVED; STALE blocks new award use but preserves historical results. |
| Supplier portfolio | PROPOSED to REVIEWED to CUSTOMER_APPROVED; infeasible is a result, not an awardable state. |
| Purchase order | DRAFT to PENDING_APPROVAL to APPROVED to RELEASED to ACKNOWLEDGED to PARTIALLY_RECEIVED to CLOSED; cancellation or amendment is a separate audited command. |
| Delivery and inspection | PLANNED to DISPATCHED to RECEIVED; receipt tracks pending, accepted and rejected quantities; closure requires all inspection and replacement obligations resolved. |

For each transition, document actor, required state, preconditions, transaction locks, audit payload, emitted notification and rejection code. Controlled contractor cancellation must resolve downstream RFQs, commitments and access before reassignment. Project completion requires all packages resolved, receipts reconciled and no unresolved approvals or change requests.

## 7 API and user interface contract

Define /api/v1 in OpenAPI and generate or type check the frontend client from it. Use pagination and filters for lists. Standardize errors as code, message, field_errors and request_id. Return amounts as decimal strings, event times as UTC ISO timestamps, and schedule dates as ISO dates. Use separate response models for confidential and summary data.

| API area | Representative commands and queries |
| --- | --- |
| Identity | login, logout, me, workspace selection, account invitation, role grants, password reset and session revocation |
| Projects | create or patch draft, submit, preference versions, reference scope, eligibility run, factor run and shortlist |
| Tenders | create baseline, invite, publish, clarify, submit bid revision, close, normalize, technically evaluate, recommend, award or reject all |
| BOQ | create revision, diff, dependency validation, request review, technical approval, customer approval and change request |
| Sourcing | create RFQ from approved revision, invite, submit or revise quote, evaluate eligibility, AHP session, TOPSIS run and portfolio run |
| Approval | request exception, approve amendment, propose supplier award and confirm approved quote and run versions |
| Execution | draft PO, request approval, release, acknowledge, revise schedule, record dispatch, receive, inspect and close |
| Reporting | role filtered dashboards, report previews, export jobs, private document downloads, audit history and notifications |

All ranking and award commands must reference exact version IDs. An award body includes project or package, selected bid or quote version, decision_run_id, expected_revision and override_reason when needed. The server resolves prices and weights from its stored snapshots rather than trusting totals sent by the browser.

Build a calm, useful application: shared public explanation and login, workspace selector, role navigation, project stage, next action, deadline and clear reasons for blocked actions. Customer pages cover brief, priorities, shortlist, tender comparison, award, BOQ review, procurement summary and reports. Contractor pages cover invitations, bid builder, project BOQ, RFQs, AHP, ranking, portfolio, negotiation, PO drafts and schedule. Supplier pages cover profile, RFQs, quote revisions, POs, deliveries and performance. Reviewer pages cover verification, technical queues, deviations, templates, overrides and audit.

Every workflow needs loading, empty, validation, permission, stale version and failure states. Use accessible labels, keyboard focus, tables with headers, descriptive score legends and confirmation screens for material approvals. Show calculation inputs and why a recommendation changed. Use responsive layouts at typical laptop and tablet widths and ensure narrow screens can scroll large comparison tables without losing labels. Separate a public information page from private workspaces; never expose demo credentials on a deployed login page.

## 8 Calculation specification

Implement this section as docs/CALCULATION_SPEC.md before coding its functions. The supplied PRD owns the formulas. The edge policies below are implementation proposals that make those formulas unambiguous and testable. Independent spreadsheet or hand worked expected results must be recorded before accepting engine output; do not generate an expected answer by calling the function under test.

### 8.1 Eligibility and contractor Factor Rating

Apply mandatory rules first and retain one reason per failed check. Only eligible contractors enter the cohort. For each criterion store name, unit, benefit or cost direction, evidence source, valid range, normalization rule, missing data policy and strategic group. Default criteria follow the PRD: similar experience, on time performance, quality, safety, resources and availability.

For nonnegative benefit values use r = 100 x / max(x). For strictly positive cost values use r = 100 min(x) / x. Compute P = sum(w r) with weights summing to one. If a denominator is zero, do not divide or invent an epsilon: a constant zero benefit column is nondiscriminating and may use a documented common score of zero with a warning; a zero cost value needs an explicitly approved alternate rubric before ranking. Fixed rubric scores already on 0 to 100 are not normalized a second time.

Missing mandatory evidence fails eligibility. Missing optional history uses a disclosed neutral rubric score, initially 50 of 100, with unverified confidence; do not treat it as measured performance. Save cohort and normalization bounds because adding a contractor can change relative scores. Use full precision for rank, display ties within configured tolerance and a stable ID sort only for presentation. Customer selection remains explicit.

### 8.2 Tender evaluation and commercial basis

Freeze the common scope and rubric before opening the tender. Map each contractor line to baseline scope and classify included, excluded, alternative, lower specification or not applicable. An omitted SCADA item receives a reviewer supported cost adjustment if the procurement responsibility is resolved. A lower transformer rating remains technically noncompliant until a revised compliant proposal or documented equivalent is accepted. Adding money alone cannot cure technical failure.

Store each adjustment with quantity, unit, source, amount, rationale, reviewer and revision. Prevent the same omission being charged at both package and line level. Normalize taxes, freight, exclusions and inclusions consistently for all bids.

Evaluated bid cost = quoted comparable project estimate + missing mandatory scope + approved commercial adjustments. The open book form separately records provisional materials, civil and installation work, contractor fee, freight, tax and contingency treatment. The final budget later replaces provisional materials with approved supplier commitments; never add supplier costs to a contractor estimate that already includes them.

Technical score T = sum(u t), with rubric scores on 0 to 100 and weights summing to one. Only technically compliant bids with T at least the tender threshold enter commercial scoring. For positive evaluated costs, C = 100 lowest compliant evaluated cost / evaluated cost. Final score F = 0.70 T + 0.30 C by default. Factor Rating is not an input to F. Non-top eligible selection needs justification; an ineligible bid cannot be awarded. Zero qualifying bids leads to revise or retender, not a fabricated winner.

### 8.3 Customer hierarchy and AHP

Customer project preferences include cost, quality, schedule, risk and experience. Experience applies to contractor selection. For supplier sourcing, explicitly propose redistributing the four remaining groups as Gg = Pg / sum(Pcost, Pquality, Pschedule, Prisk), display the result and save customer approval of the mapping. An experience-only preference vector is invalid for supplier sourcing. Do not silently copy five weights into a four-group supplier engine.

Allocate five to seven supplier subcriteria across the four groups without double counting. Each group gets its own local reciprocal AHP matrix; a group containing one criterion has local weight one. Global criterion weight is Gg times local weight. This preserves the customer group totals; a separate flat AHP over all criteria would not. If a positive group has no applicable criterion, revise and approve the mapping before ranking.

For a matrix A, require positive finite entries, a diagonal of one and reciprocal pairs. The editable upper triangle uses the Saaty 1 to 9 scale or reciprocals. Compute GM_i = exp(mean(log(a_ij))); local w_i = GM_i / sum(GM). Separately compute the dominant eigenvalue lambda_max of A for the consistency diagnostic, then CI = (lambda_max - n)/(n - 1), and CR = CI / RI. Retain geometric-mean priorities as specified by the PRD. Validate the eigenvalue result, clamp only tiny negative CI caused by floating-point noise, and document tolerances.

For the initial 1 to 7 criterion support, freeze and source the standard RI constants in the calculation spec: n 1 and 2 have RI zero; n 3 to 7 use 0.58, 0.90, 1.12, 1.24 and 1.32. For n 1 or 2 display consistency not applicable and pass only a valid reciprocal matrix; never divide by RI zero. For n at least 3, approval requires unrounded CR at most 0.10 for every nontrivial local matrix. Reject nonfinite output. Report influential inconsistent comparisons as guidance without claiming a unique automatic correction.

Changing weights, criteria or customer mapping creates a new AHP version. Quote price changes do not automatically require new judgments; they reuse the approved weights and trigger eligibility, TOPSIS and allocation again.

### 8.4 TOPSIS and explanations

Build X from eligible, comparable, unexpired supplier offers for one package. Use aligned units and criterion directions. For each column compute r_ij = x_ij / sqrt(sum_i x_ij squared), then v_ij = global_w_j r_ij. The ideal is the maximum weighted value for a benefit criterion and the minimum for a cost criterion; the negative ideal reverses that rule. Use Euclidean distances Splus and Sminus and C = Sminus / (Splus + Sminus). Higher C ranks first.

No eligible supplier returns NO_ELIGIBLE_ALTERNATIVES. One eligible supplier returns a single option decision with a warning and no claim of competitive superiority. A constant column contributes no discriminatory distance; an all-zero column contributes zero and records a warning. If every alternative is identical so both distances are zero, return a tied result, proposed neutral closeness 0.5, and require explicit selection. Do not make missing evidence or NaN a numeric score. Reject negative values for the initial nonnegative criteria unless a future transformation is explicitly defined.

Store X, normalized matrix, weighted matrix, ideal points, distances, scores and warnings. Explain weighted criterion values and distance components; they are not additive percentage contributions to the final closeness. For stable output use score tolerance, shared displayed ranks for ties, and stable IDs to order equal entries. Adding or removing alternatives can change TOPSIS ranks; preserve the alternative cohort with every run.

### 8.5 Portfolio allocation and feasibility

Ranked packages are recommendations, not automatically a feasible project portfolio. Use binary x_is for assigning supplier s to package i and y_s for using supplier s. Enforce sum_s x_is = 1, x_is <= eligibility_is, x_is <= y_s, y_s <= sum_i x_is, sum_s y_s <= supplier_limit and the approved effective budget. Enforce quantity capacity within each declared supplier category and time window, including other reserved awards where the capacity resource is shared. Do not add incomparable units into one capacity total.

Use the PRD objective Z = sum_i,s C_is x_is - gamma sum_s y_s. Scores are 0 to 1; gamma is a declared score penalty per supplier, not money. Default gamma to zero and demonstrate a documented nonzero sensitivity case. Start with equal package importance; any future package weights require approval and a new objective version. Present landed procurement cost and coordination cost separately from objective score.

Effective procurement cost = purchases + freight + installation allocated once + fixed coordination cost per additional supplier. Add expected delay or rework cost only when a justified input model exists; otherwise show not modelled rather than inventing a probability. Customer guardrails must also be checked against manually selected portfolios without relying on the solver UI.

Available procurement budget is the approved project budget less contractor fee, separately committed works and services, reserved contingency and existing procurement commitments outside the candidate allocation. Show that reconciliation explicitly. Replacing a provisional material allowance must not subtract or add it twice. Reserve approved commitments transactionally and check remaining budget again at release so concurrent packages cannot each spend the same balance.

Compare per-package rank one, same-category bundles where applicable, lowest feasible cost and the constrained portfolio. Show supplier count, cost, score, lead times and exceptions. Use a bounded OR-Tools mixed integer model, store solver version, constraints, time limit and status. Report OPTIMAL, FEASIBLE_NOT_PROVEN, INFEASIBLE or TIME_LIMIT without conflating them. For ties prefer lower effective cost, then fewer suppliers, then stable IDs through explicit secondary optimization. Verify small fixtures by exhaustive enumeration independently of the solver.

If infeasible, show the actual violated or conflicting constraints and alternative approved amendments. Never silently raise budget, relax technical eligibility or claim an optimal portfolio after a timeout. Supplier awards reference the approved allocation snapshot, quote versions and customer guardrail version.

### 8.6 Schedule aware procurement

Use a versioned activity directed acyclic graph. Start with finish to start dependencies, nonnegative durations and optional nonnegative lag, plus explicit earliest start constraints. Compute each early start from its predecessors' finish dates and the project start. Reject cycles, missing predecessors and cross-project links. A desired commissioning date is a target constraint; do not shift every activity arbitrarily merely to make it appear achievable.

Required on site = activity early start - staging buffer. If a line supports multiple activities, store all links and use the earliest relevant requirement for its delivery tranche. For a one-supplier package with several lines, preserve line dates; the most urgent line governs the initial package order unless the quote provides separately planned tranches.

Latest release date = required on site - supplier delivery lead time - safety buffer. Latest approval initiation date = latest release date - approval duration. This clarifies the PRD's Latest PO Date formula, which includes approval duration and therefore means initiation in this implementation. Show both labels and keep the original mapping in the report. Define lead time as elapsed days from released PO to site arrival, including transport once.

Procurement slack before initiation = latest initiation date - current project date. After initiation track approval deadline; after release track promised arrival versus required date. Positive means time remains, zero means due today and negative means overdue. Recalculating an approved schedule creates a new forecast and alerts; it never edits original PO commitments. A 10 day milestone change must identify only affected successor activities and material requirements.

### 8.7 Receipts and performance

Supplier dispatch updates are claims about shipment progress. Contractor receipt and inspection establish actual quantities. Track cumulative shipped, received, pending inspection, accepted, rejected and replacement quantities per PO line. Enforce received = accepted + rejected + pending inspection for each reconciled receipt. Block accidental over-receipt unless an authorized PO amendment permits it; repeated request IDs cannot duplicate stock or performance events.

Define the PRD OTD measure using planned delivery commitments due by the reporting cutoff: on-time completed commitments divided by all due commitments, including overdue undelivered commitments. Each planned tranche counts once; splitting it into shipment events cannot inflate the denominator. A tranche completes when its required quantity is received, with quality tracked separately. Also report quantity-weighted on-time delivery. QAR = accepted quantity / received quantity for finalized inspection cohorts, aggregating numerator and denominator rather than averaging percentages; show pending inspection quantities separately. A zero denominator displays not available, not perfect performance.

Price accuracy = 100 times (1 - absolute(final - quoted) / quoted), using the same tax and scope basis and the awarded quote as the default baseline. Nonpositive quoted cost is invalid for this metric. Retain the raw value and, if used in the illustrative reliability index, clamp the component to 0 to 100 with disclosure. Reliability weights from PRD section 10.10 are illustrative and must be labelled; normalize service and rating onto 0 to 100, and missing inputs produce an incomplete index rather than invented scores. Keep an as-of time and sample count with every KPI; later performance changes never rewrite historical ranking inputs.

## 9 Execution phases and exit gates

Each phase must deliver database changes, domain behavior, APIs, the relevant interface, tests and documentation together. Work through dependencies in order. Use the tracker tasks as the granular backlog; the phase descriptions below define completion. The PRD's 20 week academic schedule remains an indicative planning frame, not a promise about Codex runtime or a guarantee that technical review can be skipped.

### Phase 00 Repository discovery and decision baseline

Inspect repository structure, existing instructions, git status, prototype files, dependencies and runnable commands. Preserve existing changes and create an isolated branch if appropriate. Inventory implemented, partial and missing features with evidence. If the offline prototype is unavailable, record that limitation and proceed from the supplied PRD; do not pretend its code was migrated.

Create TECHNICAL_DESIGN.md, DECISIONS.md, CALCULATION_SPEC.md, DATA_DICTIONARY.md, API_CONTRACT.md and the requirement map. Confirm package definitions, unit conventions, scope ownership, reviewer authority, commercial basis and priority mapping using the working defaults. Exit gate: every PRD requirement has a phase, owner, intended test and unresolved decisions are explicitly logged.

### Phase 01 Foundation and persistence

Create the monorepo, locked dependencies, Compose environment, formatting and lint commands, API skeleton, OpenAPI and CI. Introduce migrations for identity, organizations, projects, documents, audit and outbox; subsequent phases add their domain tables. Set up log redaction, request IDs, health and readiness. Establish frontend design tokens and common form and table components.

Exit gate: a fresh checkout starts from the documented command, migrations apply to a real PostgreSQL database, health passes, the web calls the API, and records survive restart. CI proves this on a clean database without relying on a developer's local state.

### Phase 02 Identity and relationship authorization

Implement login, logout, account invitations, password reset adapter, session revocation, role grants, workspace switching, project assignments and contractor or supplier verification. Provide an explicit CLI or setup command for the first administrator; no hardcoded deployed credentials. Role changes revoke or immediately invalidate affected sessions.

Exit gate: four workspaces route correctly; multiple roles do not broaden unauthorized access; supplier A cannot retrieve supplier B's resource by changing an ID; CSRF and revoked sessions fail; uploads and downloads use the same policies.

### Phase 03 Project brief and contractor shortlist

Build solar template and custom brief, draft validation, preferences, preliminary scope, evidence review, contractor eligibility, Factor Rating, comparison, shortlist and reasoned overrides. Explain missing history and simulated evidence. Store the exact weights and eligibility cohort used.

Exit gate: AS-01 and AS-02 pass; five contractors yield three eligible contractors when capacity and region failures are seeded; ineligible contractors cannot be invited through direct API calls; weights and explanations match reference results.

### Phase 04 Tender and contractor award

Implement tender baseline, common response template, invitations, deadline enforcement, clarifications, bid BOQ, schedule, exclusions and fee breakdown. Add reviewer normalization, technical qualification, commercial and combined scoring, recommendation, reject all, non-top award and controlled cancellation.

Exit gate: AS-03 through AS-06 pass; all invited parties receive the same version; competing bids stay private; late or stale submissions fail; two simultaneous award requests can produce only one active contractor. The budget model proves provisional materials are not counted twice.

### Phase 05 Detailed BOQ and procurement baseline

Build contractor owned detailed revisions, line identity, quantity and specification diff, dependency checks, change reasons, reviewer approval, customer approval and approved package generation. Separate preliminary bid BOQ from the approved execution BOQ. Keep engineering validation visible.

Exit gate: AS-07 passes; unauthorized editing fails; RFQ creation from an unapproved baseline fails; an amendment correctly invalidates uncommitted decisions while released POs remain historical commitments.

### Phase 06 Supplier profiles and RFQs

Implement categories, evidence expiry, capacity, regions, RFQ packages, line item invitations, deadlines, confidential clarifications, quote drafts, submitted revisions and package-specific eligibility. Support deterministic landed cost with explicit freight, installation and tax inclusion.

A material RFQ scope or terms change creates a common amended baseline for all affected invited suppliers, an explicit response window and a request to reconfirm or revise offers. Invalidate prior comparisons until offers use a comparable approved baseline. Confidential commercial negotiation cannot silently change the shared technical scope.

Exit gate: AS-08 and AS-15 pass; quotes persist and remain private; the cheapest ineligible offer is excluded; expired quote validity and missing mandatory documents block new awards; a supplier can respond only to an authorized invitation.

### Phase 07 AHP and TOPSIS

Implement local matrices, reciprocal entry UI, weight charts, CR validation, approved customer mapping, TOPSIS input assembly, rankings and explanations. Persist all calculation snapshots and intermediate values. Add independent reference fixtures before accepting the engine.

Exit gate: AS-09 passes; a matrix near CR 0.18 cannot be approved; n 1 and 2 work without division by zero; customer group sums are preserved; identical and single alternatives are clearly labelled; replay of a stored run reproduces its result within tolerance. Include at least three criteria in one local group in the inconsistent fixture, plus one in each other group, so six criteria can exercise CR rejection without abandoning the customer hierarchy.

### Phase 08 Portfolio and negotiation

Build constraint evaluation for manual and solver proposed portfolios, supplier count and capacity checks, alternatives, conflict disclosures, negotiation request, revised quotes, stale run invalidation, impact comparison and supplier award approval. Support one round in the seeded case and repeated bounded rounds in the data model.

Exit gate: AS-10 and AS-11 pass; a quote revision cannot be awarded with an old run; six individually preferred suppliers are replaced by a feasible plan with no more than four when the case allows it; an infeasible case remains visibly blocked; independent enumeration agrees with solver fixtures.

### Phase 09 Schedule and purchase orders

Build activity dependencies, earliest starts, material links, buffers, backward dates, draft supplier-wise POs, approvals, customer release and acknowledgements. Group orders by project, buyer, supplier, currency and compatible terms, preserving individual line dates. Implement approved amendments and forecasts separately.

Exit gate: AS-12 passes; transformer ordering can precede items installed earlier; every PO line references an approved BOQ and supplier award; two repeated release commands do not create duplicate commitments; release without buyer approval, mapping or fresh decisions fails.

### Phase 10 Delivery inspections and notifications

Implement milestone revisions, affected schedule recalculation, transactional in-app notifications, outbox retry, production and dispatch states, partial receipts, defects, inspection evidence, replacements and performance history. Show deadlines and pending actions in all dashboards.

Exit gate: AS-13 and AS-14 pass; only affected material dates change; notifications remain confidential and do not duplicate on worker retries; partial defective late receipt produces correct accepted, rejected, pending and KPI totals; over-receipts and premature closure fail. For AS-13 move an actual predecessor milestone or earliest-start constraint by ten days. Separately verify that changing only the target commissioning date changes variance rather than inventing a new activity schedule.

### Phase 11 Reports and academic evaluation

Implement every report listed in PRD section 16.1 as role-filtered on-screen data and CSV or PDF exports. Include project, source version, run ID, generation date and simulated-data statement. Freeze exported snapshots so later edits do not change the meaning of an old report. Sanitize CSV formula-like cells and prevent document content from exposing private fields.

Run contractor baseline comparisons, price-only and direct weighting versus AHP–TOPSIS, independent versus constrained allocation, immediate versus backward ordering, priority scenarios and plus or minus 10 and 20 percent sensitivity. Renormalize perturbed weights, preserve hard eligibility, and record what changed. Usability timing requires actual participants or must be marked not measured.

Exit gate: all required report families are available, exports obey confidentiality, figures reconcile with the database, and academic conclusions describe simulated outcomes without claiming verified savings or real project effectiveness.

### Phase 12 Integration security and performance

Execute all 15 AS scenarios, all negative authorization paths, concurrent edits and awards, browser role journeys, calculation edge fixtures, keyboard checks and measured performance. Confirm list and detail screens meet the PRD's approximately 2 second target and up to 20 supplier AHP and TOPSIS calculations meet 3 seconds in a declared environment. Record measured percentile, dataset, cold or warm conditions and hardware; a unit test does not prove UI latency.

Run dependency and container checks, address exploitable high risk findings, inspect error and application logs for secrets, and remove fixture shortcuts from the normal application path. Exit gate: no open critical or high severity integrity, privacy, authorization or core-workflow defect; remaining lower severity limitations have a documented impact and release decision.

### Phase 13 Deployment recovery and handover

Prepare the selected host configuration, HTTPS, private database network, environment secrets, persistent volumes, migration release command, health checks, operator bootstrap and backup destination. Complete local and staging validation before any public release. Where provider access or spending approval is missing, finish deployable artifacts and record the precise hosting blocker.

Back up PostgreSQL and matching private documents with a manifest. Restore into an isolated environment and reconcile record counts, document hashes, access controls and a historical calculation. Record observed restore time and backup age. Keep an application image rollback and a schema compatibility strategy; do not reverse a destructive migration blindly.

Exit gate: documented clean start, restart durability, backup restore evidence, operator guide, user guide, 10 minute demo, calculation workbook or equivalent independent evidence, final traceability and known limitations. Mark LOCAL_READY only after local gates; mark HOSTED_READY only after the named deployment is verified.

## 10 Indicative team schedule

Use the PRD's 20 week window as a baseline with a weekly working demonstration. Codex can accelerate implementation work, but engineering assumptions, review, user testing and validation still need people. Track actual completion and blockers instead of repeatedly changing dates to imply progress.

| Weeks | Phases | Visible outcome |
| --- | --- | --- |
| 1 to 2 | 00 | Frozen requirements, case data and calculation reference |
| 3 to 4 | 01 and 02 | Persistent app, identity and protected workspaces |
| 5 to 6 | 03 | Customer brief and explainable contractor shortlist |
| 7 to 9 | 04 | Comparable tender bids and approved contractor award |
| 10 to 11 | 05 | Versioned approved BOQ and procurement packages |
| 12 to 14 | 06 to 08 | RFQs, AHP, TOPSIS, negotiation and feasible portfolio |
| 15 to 16 | 09 and 10 | Approved POs, schedule changes and delivery evidence |
| 17 to 18 | 11 and 12 | Reports, experiments, integration and defect resolution |
| 19 to 20 | 13 | Recovery validation, deployment and submission package |

Suggested ownership is Member 1 for customer and contractor workflows, Member 2 for BOQ and supplier sourcing, Member 3 for calculations and scheduling, and Member 4 for quality, deployment and evidence. These are proposed responsibilities, not named assignments. Each owner reviews another member's critical work. Parallel Codex tasks can cover isolated modules or tests once interfaces are agreed; schema changes, security policy, migrations and final integration need a single coordinating owner.

## 11 Dataset and verification plan

Create a versioned simulated 5 MW case with two customer organizations to test isolation, at least five contractors, three comparable tender submissions, eight major procurement packages and three to five suppliers per package. Reuse some supplier organizations across packages so a four-supplier constraint can be feasible. Include six distinct top-ranked suppliers in the initial unconstrained scenario to exercise AS-11. Store verification labels, input sources and fixture version with the data.

Seed the PRD's exceptions deliberately: contractor capacity failure, region failure, omitted SCADA, technically unacceptable transformer, expensive high quality supplier, cheap ineligible supplier, inconsistent AHP, revised quote, excessive supplier count, long transformer lead time, shifted milestone and late defective partial receipt. Add second-organization records and other suppliers' documents for leakage checks. Provide separate empty, in-progress and completed demo states; don't hardcode completed state transitions into ordinary APIs.

Test layers are calculation unit tests with independent expected values; PostgreSQL integration tests for permissions, transactions, constraints and snapshots; API contract tests; and Playwright journeys across independent browser contexts. Test replay, duplicate commands, concurrent awards, stale updates, quote expiry, constraint infeasibility, schedule cycles, receipt reconciliation and backup restore. Prefer risk-driven tests over snapshots that merely copy the implementation.

Use requirements traceability CSV for every FR, NFR and AS. Evidence rows include requirement ID, command, fixture, expected outcome, actual result, execution time, commit and artifact location. Initially each is NOT_RUN. Keep a 1e-9 default tolerance for normalized weights and scores in fixed float64 fixtures, with a separately justified solver objective tolerance. Exact money totals use Decimal equality under the declared rounding rule.

The kit includes CALCULATION_FIXTURES.md with small independently checkable cases for Factor Rating, tender scoring, AHP, TOPSIS, portfolio feasibility, date offsets and receipt totals. These are specifications for tests Codex must implement; no application test has been executed during this planning task.

Critical negative assertions include direct API role bypass, cross-organization list and export leakage, file ID guessing, notification links, self approval through multiple roles, CSRF, revoked sessions, malicious uploads, stale ranking award, duplicate release, negative quantities, excess receipt, reference cycles and double counted costs. Use real PostgreSQL for behavior that depends on locks or partial unique indexes; SQLite is not adequate evidence for these gates.

CI must run lint and type checks, backend and decision unit tests, PostgreSQL migrations and integration tests, frontend tests and the selected browser journeys. A protected release run additionally executes the full acceptance set, backup restore and deployment smoke tests. Record skipped tests honestly and keep the corresponding requirement open.

## 12 Codex execution loop and tracker rules

For each task, read the current files and constraints, describe the next small verifiable slice, implement it, run the relevant checks, inspect the result, correct failures and update evidence. Only then move the task to DONE. Do not spend entire sessions producing plans while leaving the authorized implementation unstarted. Do not skip failing gates to make the tracker green.

Task states are NOT_STARTED, IN_PROGRESS, BLOCKED, VERIFYING and DONE. The master tracker records task ID, phase, requirement links, dependencies, output, gate, owner, status, commit and evidence path. DONE requires the output and its acceptance evidence. Existing code is not automatically DONE until inspected and verified against this PRD.

Each blocker records an ID, failing requirement, exact symptom, reproduction, evidence, probable cause, attempted fixes, next action, owner and severity. Keep a blocked dependency open while working on independent tasks. Do not repeatedly run the same failing command without changing a hypothesis. A missing deployment credential blocks deployment only; a missing tax policy can use the documented academic default until review.

Every session ends with files changed, commands run and results, completed requirement IDs, open blockers and the next executable task in SESSION_HANDOFF.md. If context is exhausted, save that handoff before stopping. Never state that code, tests, provider setup or deployment ran without execution evidence. Never overwrite user changes to recover a clean working tree.

Use subagents for independent tasks such as API schema review, calculation fixture review or an isolated screen once contracts are stable. Assign exclusive file ownership while they work, then integrate and test centrally. Avoid concurrent edits to migrations, authorization policies or lockfiles.

## 13 Release operations and final acceptance

The operator guide must provide documented commands for dependency setup, environment validation, build, migration, demo seed, administrator creation, start, stop, backup, restore and smoke checks. Deliver a project command wrapper such as scripts/dev.py so Windows or WSL users can use the same workflow. Commands in this plan are specifications for scripts Codex must implement, not claims that those scripts already exist.

Proposed command contract: python scripts/dev.py doctor; bootstrap; up; migrate; seed-demo; test; acceptance; backup; restore; and smoke. Destructive seed reset and restore commands must require an explicit disposable target and must reject an ordinary production environment. Store actual generated commands in README only after testing them.

| Release gate | Required evidence |
| --- | --- |
| Functional | Every P0 and P1 FR mapped to implemented behavior and a passing check; all AS-01 to AS-15 pass. |
| Decision integrity | Reference calculations agree; input snapshots replay; stale and ineligible awards fail. |
| Commercial integrity | Consistent bid scope, explicit tax and freight basis, no double counted materials, approved buyer commitments. |
| Security | Cross-role, cross-project, file and export isolation; revocable sessions; CSRF; safe uploads; no exposed secrets. |
| Durability | Committed data and evidence survive restart; an isolated restore succeeds with matching manifests. |
| Performance and access | Recorded PRD latency checks; accessible primary journeys; reproducible versions and environment. |
| Handover | Source, lockfiles, migrations, tests, data, TDD, calculation spec, runbooks, demo and limitations are complete. |
| Hosted release | Named environment, HTTPS, verified configuration, migration evidence, monitoring and smoke test; otherwise explicitly pending. |

For a single-host academic deployment, persistent storage plus database durability addresses normal restart recovery. Periodic backups address host loss with a nonzero recovery point unless continuous backup is added. Do not translate the PRD's restart durability requirement into an unsupported zero data loss disaster recovery claim. Database and document backups must cover a consistent checkpoint, using a brief write freeze if necessary for the initial implementation.

Required operator monitoring includes API errors, authentication abuse, failed outbox jobs, disk usage, backup age, database readiness and failed calculation runs. Keep sensitive bid values and session tokens out of general logs. Document periodic maintenance, retention and evidence deletion policies; avoid auto-deleting audit and commercial history through a generic cleanup job.

## 14 Expected final software package

Codex's completed implementation must include the web and API source, worker, migrations, infrastructure files, dependency locks, tested environment example, sample data, independent calculation fixtures, all test suites, generated API documentation, domain and permission documentation, build manifest and operations guide. Include a walkthrough showing one project from customer brief to accepted delivery and a second walkthrough for a non-top award, stale ranking rejection and a schedule change.

The academic evidence package includes the original requirement map, calculation methodology, versioned case dataset, scenario outputs, sensitivity results, limitations, user validation results if actually collected, final report outline and demo script. Preserve the IPE contribution: qualification, comparability, decision analysis, supplier coordination, backward scheduling and traceability.

The final implementation status report must distinguish implemented and verified, implemented but unverified, blocked, and future scope. Full completion cannot be declared while a required workflow is represented only by a placeholder, browser localStorage, hardcoded winner or simulated success response.

## 15 Sources and planning notes

The supplied PRD is authoritative for product requirements, formulas, roles and the academic scope. Architecture choices, edge policies and the phase decomposition in this plan are implementation recommendations. No current repository code, deployed service or engineering design was audited in preparing this document.

Official technical references checked during planning are listed below. They support the implementation approach, not claims that ProcurePlan is already secure or complete. Resolve exact supported dependency versions again at project bootstrap.

- FastAPI modular applications: https://fastapi.tiangolo.com/tutorial/bigger-applications/
- FastAPI container deployment: https://fastapi.tiangolo.com/deployment/docker/
- Next.js frontend and backend boundary: https://nextjs.org/docs/app/guides/backend-for-frontend
- SQLAlchemy optimistic version counters: https://docs.sqlalchemy.org/en/latest/orm/versioning.html
- OR-Tools mixed integer modelling: https://developers.google.com/optimization/mip/mip_example
- OWASP session management: https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html
- OWASP file uploads: https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
- AHP RI table cross-check, Morales and de Vries 2021, Table 3: https://doi.org/10.3389/frsus.2021.667105

The repository build kit also contains the untouched supplied PRD, its text extraction for search, the Codex kickoff and resume prompts, instructions template, complete requirement traceability and editable execution trackers.
