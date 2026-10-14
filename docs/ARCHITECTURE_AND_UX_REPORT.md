# ProcurePlan Solar Architecture and UX Report

Prepared on 14 October 2026 for an AI that will propose a UX improvement plan.

ProcurePlan Solar is a working application for coordinating a ground-mounted solar project from its initial brief through contractor selection, engineering approval, supplier procurement, purchase orders, delivery and inspection. Four roles share a project, but their responsibilities and access differ. The customer interface now guides one task at a time. Several contractor, supplier and reviewer interfaces still expose technical structures that require substantial domain and software knowledge.

The next UX plan should make each role's next task, required inputs, approval responsibilities and waiting states easy to understand. The requested visual direction is plain, generic and usable, with clear typography. The planning task concerns the experience of the existing application and must preserve its authoritative backend, privacy and decision controls.

## Product and users

The application is a project procurement workflow. It evaluates eligibility, supports explainable comparisons and records human decisions. A good price cannot compensate for mandatory technical noncompliance.

| Role | Main goal | Responsibilities and access |
| --- | --- | --- |
| Customer or project owner | Obtain a suitable project within the agreed constraints | Create the brief, set priorities, select a contractor, approve engineering and supplier plans, release purchase orders and confirm completion. |
| Contractor or EPC | Win an invited tender, then execute the awarded project | Submit its own proposal. After award, prepare the engineering baseline, supplier requests, decision inputs, purchase orders, schedule and site quality records. |
| Supplier | Respond to relevant requests and fulfill its own orders | Maintain a capability profile, submit its own offers, revise terms, acknowledge released orders and update production or dispatch. Competing offers are private. |
| Administrator or technical reviewer | Maintain independent verification and accountable decisions | Verify profiles, assign reviewers, review engineering and technical evidence, manage templates, accounts and authorized audit records. The implemented `admin` role combines administrative and reviewer functions; project review still requires assignment. |

The expected customer knowledge level comes from the owner's feedback: customers need guidance and should not see all options simultaneously. Other roles have domain expertise, but expertise in solar procurement should not require knowing JSON or database identifiers.

Terminology used in the application:

- **EPC:** engineering, procurement and construction contractor.
- **BOQ and BOM:** bill of quantities and bill of materials. A preliminary tender submission and the approved execution engineering baseline are separate records.
- **RFQ:** request for quotation for a material or service package.
- **Factor Rating:** a capability comparison used to shortlist eligible contractors; it does not award the contract.
- **AHP:** Analytic Hierarchy Process, used for local pairwise judgments within customer-approved priority groups.
- **TOPSIS:** comparison of eligible offers by their distance from preferred and unfavorable criterion values.
- **Portfolio:** the combined supplier selections across packages, checked against project constraints.
- **PO:** purchase order. The contractor prepares it and the customer releases it.
- **Snapshot or version:** a preserved set of inputs, results or commercial terms that supports a particular decision.

## System architecture

### Runtime components

The implementation is a modular monolith with a separate web frontend and background worker. Docker Compose runs the local system at `http://localhost:3140`.

```text
Browser
  |
  | Same-origin pages and /api/v1 requests
  v
Nginx reverse proxy
  |                              |
  | Application pages            | /api/v1
  v                              v
Next.js and React              FastAPI
  |                              |       |
  | Render forms, views,          |       +--> Private evidence file volume
  | navigation and transient UI  |
  | state                        +----------> PostgreSQL
  |                                             ^
  +-- API requests through the same origin      |
                                                |
                                   Worker polls durable outbox jobs
                                   and creates private notifications

Alembic migration job manages the PostgreSQL schema at startup.
```

| Component | Implemented technology | Responsibility |
| --- | --- | --- |
| Web interface | Next.js 16.4, React 19.3, TypeScript 5.9 | Render the role workspaces, forms, task guides, comparisons and reports. |
| API | Python 3.13, FastAPI, Pydantic | Authenticate, authorize, validate, execute transitions and calculate decisions. |
| Persistence | PostgreSQL 17, SQLAlchemy, Alembic | Store domain records, relationships, commercial balances, versions, audit evidence and jobs. |
| Decision functions | NumPy and OR-Tools | Implement eligibility, Factor Rating, tender scoring, AHP, TOPSIS, feasible allocation and schedule calculations. |
| Worker | Python using the same backend package | Process outbox events and date-related reminders, with retry/backoff and private recipients. |
| Edge and files | Nginx and a private persistent file volume | Route requests, bound upload sizes and keep evidence outside the public webroot. Downloads pass through API authorization. |

These are installed project versions, not claims about the newest available releases. A TLS configuration is prepared; the running demonstration is local.

### Ownership of state and decisions

FastAPI owns identity, permissions, domain transitions and calculations. Next.js presents server records and sends commands through `/api/v1`. PostgreSQL is required for domain persistence. Browser state holds temporary interface choices and unsubmitted edits; browser storage is not the domain database.

The schema contains thirty domain tables. Important groups include identity and memberships; profiles; projects and preferences; tenders, invitations and bid versions; engineering BOQs; RFQs and quote versions; decision runs and portfolios; awards and reservations; purchase orders and schedules; deliveries, receipts and inspections; documents, audit logs, notifications and outbox jobs. Relational foreign keys link the groups. JSONB stores detailed version payloads and calculation evidence.

Money is stored as fixed-precision decimal values and transmitted as decimal strings. The interface formats INR for display. Quantities carry explicit units. Event timestamps use UTC, while project date planning and user-facing deadlines use the Asia/Kolkata calendar and time zone.

Major workflow commands check the active membership and relevant relationship, lock applicable records, compare the expected revision, recheck decision freshness and commit the change with audit/outbox evidence. Idempotency records bind a request key to its command and payload. Profile edits and uploads use their own handler transactions rather than every feature sharing that command wrapper. Approved versions and released terms are preserved, including PostgreSQL immutability protections.

For UX, this means a successful review must identify the actual version being approved. A stale-input error requires a fresh review of changed sources. A client-side total or enabled button cannot authorize an award, budget reservation or order release.

### Identity and privacy

Users have assigned organization memberships and select an active workspace. Server-managed session cookies, CSRF checks and origin checks protect requests. Switching workspaces changes the active authority and reloads the workspace; it does not grant another organization's permissions.

Project access depends on ownership, reviewer assignment, invitation or award. Invited contractors can access their own proposal; the awarded contractor receives execution responsibilities. Supplier access follows its invitation, quote and released order. Customer views expose permitted summaries. Missing commercial fields can therefore mean intentionally restricted information rather than missing data.

Private uploads currently accept PDF, PNG and JPEG files. The default file limit is 25 MiB, shown as 25 MB. Nginx allows a 27 MiB request to accommodate multipart overhead. FastAPI publishes the current policy and validates size, MIME/signature, resource linkage and access. Project attachment choices are named records filtered by the same server upload policy.

### Frontend structure and data flow

The frontend uses App Router routes, client React components, a shared authentication context and a shared project context. `useRecords` fetches records for the active workspace/revision, rejects obsolete responses and masks records from a previous workspace. Mutations refresh the project after success. Loading and error states are implemented locally in the components; there is no live collaboration or automatic streaming update layer.

| Source area | UX responsibility |
| --- | --- |
| `apps/web/components/shell.tsx` | Workspace picker, sidebar, breadcrumb, top bar and sign-out. |
| `apps/web/app/workspace/page.tsx` | Customer card grid; other-role dashboards and project registers. |
| `apps/web/app/projects/new/page.tsx` | Three-step project creation wizard. |
| `apps/web/app/projects/[id]/page.tsx` | Fetch project context, select the customer guide or technical tabs, execute commands and refresh. |
| `apps/web/components/customer-project.tsx` | Customer task selection, draft review, waiting instructions and optional previous records. |
| `project-tender.tsx`, `project-engineering.tsx`, `project-sourcing.tsx` | Proposal, engineering and supplier request/offer interfaces. |
| `project-decisions.tsx`, `result-views.tsx` | AHP judgments, ranking evidence and supplier portfolio comparisons. |
| `project-execution.tsx`, `project-reports.tsx` | Orders, schedule, receipts, inspection and report navigation. |
| `evidence-upload.tsx`, `profile-evidence.tsx` | Shared upload policy, permitted targets, validation and saved download links. |
| `ui.tsx`, `globals.css`, `lib/api.ts` | Shared controls, dialogs, tables, typography, API calls and error presentation. |

The API is mainly organized into `modules/identity.py` and `modules/workflow.py`, with separate schemas, security/command helpers, models and pure calculation modules. `docs/openapi.json` and generated TypeScript request definitions describe the request contract. An improvement can replace technical entry widgets with structured forms while retaining those payloads and backend rules.

## Current screen and navigation inventory

| Route or view | Current experience |
| --- | --- |
| `/` | Plain introduction to the procurement workflow and a sign-in entry. |
| `/login` | Shared email/password login, assigned-account guidance and password reset entry. There is no public self-registration flow. |
| `/workspace`, customer | One card per project, project search, current-step text, Continue, New solar project and project updates. |
| `/workspace`, other roles | Metrics, a project table, latest activity and assigned-work queues. These roles still use a denser dashboard. |
| `/projects/new` | Project intent; strategic priorities and guardrails; review and create a draft. Custom reference scope currently uses JSON. |
| `/projects/{id}`, customer | One current task grouped into six major steps, with earlier records opened on demand. |
| `/projects/{id}`, invited contractor | Overview and Contractor selection tabs. The contractor submits its own tender response. |
| `/projects/{id}`, awarded contractor or assigned reviewer | Technical tabs for Overview, Contractor selection, Engineering BOQ, RFQs & quotes, AHP & TOPSIS, Supplier portfolio, Purchase orders, Schedule, Receipts & quality and Reports. |
| `/projects/{id}`, supplier | A restricted subset of Overview, sourcing, orders, receipts and reports, backed by its actual relationship. |
| `/profile` | Capability/profile information, revision/status, a profile-edit dialog, evidence upload and assigned memberships. Some capability content is shown as JSON. |
| `/inbox` | Private updates, all/unread filters, mark-read, project links and pagination. |
| `/admin` | Profile verification, reviewer assignment, operational health, templates, accounts and audit records. |

The sidebar contains Overview, Projects, Action inbox and Organization profile, plus Review & verification for administrators. Projects links to a section of the workspace page. The workspace picker stays visible. Technical project tabs update a URL hash through local component state; navigation and browser-back behavior deserve targeted testing.

## Workflow and role handoffs

The customer sees six major steps. These summarize several backend states; they are not six interchangeable tabs. Task readiness also depends on saved engineering, portfolio and order records.

| Customer step | Work and handoff | Conditions the UX must communicate |
| --- | --- | --- |
| Project brief | Customer reviews intent, priorities and submits the brief. | Saving a draft and submitting a brief have distinct meanings. Submission starts qualification. |
| Choose a contractor | Customer shortlists/invites; contractors respond; reviewer evaluates; customer awards. | Eligibility precedes ranking. A tender may be waiting for proposals, its deadline or technical evaluation. |
| Approve engineering | Awarded contractor submits detailed BOQ; reviewer checks it; customer approves or requests changes. | Tender scope is preliminary. Sourcing requires the approved engineering version. |
| Approve purchase plan | Contractor obtains supplier offers, runs comparisons and proposes a feasible portfolio; required review and customer approval follow. | Approved customer priorities, supplier eligibility, current sources, capacity and budget constrain selection. |
| Orders and delivery | Contractor prepares orders; customer releases; suppliers acknowledge/update; contractor receives/inspects and reconciles quantities. | Order preparation and release are distinct. Rejections and replacements affect completion. |
| Complete | Customer confirms completion against the current approved scope. | Closed orders and latest approved quantities, units and specifications must reconcile. History remains available. |

Within a draft, the current guide has three review positions: Check the project details, Confirm what matters most, and Ready to submit. These follow the separate three-step creation wizard. Contractor/supplier work is more tool-oriented: a queue links to a section, where forms and preserved versions appear.

## User preferences and completed UX changes

The project owner has explicitly requested:

- Generic, usable styling with little visual decoration.
- Guidance through the process instead of presenting every option together.
- A project grid with one box per project.
- Clear typography hierarchy.
- A small, clean demonstration dataset.

Several changes already address that feedback and should be treated as the current baseline:

| Change | Current behavior |
| --- | --- |
| Plain visual style | System fonts, neutral surfaces, simple borders and blue controls. Decorative hero artwork was removed. |
| Guided customer process | One relevant task, waiting guidance and previous records opened on demand. Customer approvals use the current applicable record. |
| Project cards | Name, location, simulated label, current step and Continue. Measured hierarchy: page 28 px, section 20 px, project 18 px, step 14 px, location 13 px and small label 12 px. |
| Attachment correction | Server-supplied limit, clear size/type feedback, named permitted records and guidance when no attachment target is available. No resource UUID entry in this upload flow. |
| Clean demo | One simulated Punjab Solar project and three verified simulated contractors: Helio EPC, Suncrest Engineering and Prakash Solar. At the latest saved check, the project was TENDER_OPEN. The basic supplier login has no seeded capability profile or assignment. |

The larger historical screenshots and full acceptance fixtures have different datasets. A minimal demo does not provide every later-stage screen with live data.

## Remaining UX findings

The implementation facts below come from the current code and recorded screens. Their effects on first-time task completion are hypotheses until tested with people. Suggested priority is a planning input, not a measured severity score.

### UX01 Technical input formats in ordinary tasks

**Suggested priority: high.** Contractor bid scope and technical evaluation use JSON editors. Supplier forms expose JSON criterion evidence. Custom project scope, amended RFQ terms, conflict disclosures and several administrator settings also expose structured data. A domain expert can understand the business question yet struggle with syntax, required keys or nested records.

A plan should specify field-by-field builders, sensible defaults and preview/review states that produce the existing API payload. Preserve optional advanced inspection where it serves reviewers. Relevant files: `project-tender.tsx`, `project-sourcing.tsx`, `project-decisions.tsx`, `admin-templates.tsx` and the creation wizard.

### UX02 Users still manage technical identifiers

**Suggested priority: high.** Upload resource IDs are fixed, but engineering lines expose stable IDs, activity IDs and dependent-line IDs. Supplier offers request evidence document IDs. Approved AHP and portfolio selections can show run UUIDs; optional manual portfolio choices require an RFQ-to-quote ID mapping. Reviewer assignment still asks for an organization ID.

The UX needs meaningful names, package/version context and selectors. Stable identifiers must remain in stored records, but ordinary users should select a named object and let the application resolve its ID. Scope selectors to the selected project/package so incompatible approved records are not offered as plausible choices.

### UX03 Task availability varies across screens

**Suggested priority: high.** The customer guide and attachment picker use contextual readiness, while many technical screens remain collections of role-specific tools and actions. The attachment failure demonstrated the cost of offering an action that a valid role could not perform in its current relationship.

Extend the same task/readiness principle to proposal creation, engineering, sourcing, ranking and orders. For each action, show the prerequisite, responsible participant and recovery path. An API extension for named available actions could help; that is a proposed architecture option, not an implemented general service.

### UX04 First project setup repeats review steps

**Suggested priority: medium.** Project creation asks for intent, priorities and review, then opens a draft guide that reviews details, priorities and submission again. The separate draft/submission boundary is useful, but the repeated work may feel circular.

Ask the planning AI to compare a continuous guided flow with a shorter saved-draft review. Retain an explicit customer submission decision and make the saved state clear. Validate the chosen flow with a first-time user rather than assuming fewer screens always improve it.

### UX05 Waiting states need clear responsibility

**Suggested priority: high.** Several stages depend on another organization or a deadline. The customer guide already explains many waiting states and offers Refresh status, but the wider experience lacks a consistent view of who has the next action, what is pending and when progress is expected. Notifications are private in-app records; the browser is not continuously synchronized.

Specify waiting, overdue, submitted, awaiting technical review, awaiting customer approval and changes-requested states for each role. A useful handoff message explains the next owner and the action needed; it should not suggest that the current user can bypass review.

### UX06 Financial decisions need a consistent business summary

**Suggested priority: high.** The system distinguishes provisional materials, contractor fee/works, final material cost, contingency, coordination cost, reservations and released commitments. Tables expose parts of this information, but a user needs a consistent explanation of the amount being approved and its effect on the remaining budget.

Plan decision summaries around the actual financial model. Show what changes after an approval and the source version involved. Final material reservations replace provisional material estimates; a redesign must preserve that accounting relationship.

### UX07 Decision evidence can overwhelm the conclusion

**Suggested priority: medium.** Rankings, scope comparisons, matrices, consistency values, distances, detailed constraints and raw snapshots support explainability. Some appear as dense tables or JSON disclosures. A user needs to understand the recommendation and hard failures before inspecting all intermediate calculations.

Define summary, comparison and detailed-evidence layers. Preserve excluded alternatives and failure reasons. Keep the distinction between shortlist scores, technical qualification, final contractor scores and supplier ranking visible. Lower price must never visually imply that a technically excluded option is selectable.

### UX08 Navigation mixes project lists and workspaces

**Suggested priority: medium.** Overview and Projects lead to the same workspace route with different anchors. Breadcrumbs are broad. The same project route shows very different layouts by role; administrators combine operational and technical review tasks. Tabs use hash replacement and local state.

Specify route labels, active states, direct links, return paths and role-switch behavior. Test browser Back and links into an existing project. Improve the user's understanding of the current organization, role and project without adding a second permission system.

### UX09 Mobile readability and touch use need broader review

**Suggested priority: medium.** The customer grid adapts to desktop/tablet/phone widths, and a profile upload check at 390 px had no document overflow. Shared and technical interfaces still use small table text, helper labels, dense forms and horizontally scrolling tables. Common button minimum heights are approximately 38–40 px. Older styles and newer neutral overrides coexist in `globals.css`.

Plan a consistent typography/spacing scale and review complex mobile tasks, not just container width. Test long names, large text, keyboard and screen-reader use, table overflow and modal scrolling. Existing computed contrast samples do not establish complete accessibility.

### UX10 Recovery from validation and stale inputs is uneven

**Suggested priority: high.** API failures appear through a shared notice, usually near a form or panel. Validation details can contain field paths; conflicts generally request a reload. Busy buttons change text and prevent repeated submission, but errors are not consistently attached to individual fields. Temporary form edits can be affected by leaving a screen or reloading.

Define field errors, summary errors, retry states, unsaved-change handling and recovery after changed source versions. Preserve user input where appropriate while requiring renewed review before a stale approval. The client currently generates a fresh idempotency key for each API call; file uploads do not use the workflow command's idempotency record. A lost-response retry therefore needs an explicit design for checking the committed result or retaining a supported retry key. Persisted draft support would need an explicit backend design; domain data must not silently move into browser storage.

### UX11 Current and historical versions need stronger differentiation

**Suggested priority: medium.** Versions and immutable history are essential. Customers usually see the latest applicable approval; technical screens often show several versions, runs and states. UUID-first options and raw version diffs make it harder to tell which record is current and why another became stale.

Specify a current-record summary, named historical entries and meaningful change comparisons. Show the effect of changing a quote, BOQ, priority or schedule. Keep older evidence available without offering it as an eligible current award input.

### UX12 Domain language and advanced settings need contextual help

**Suggested priority: medium.** Terms such as guardrails, portfolio, required-on-site date, CR, global weight and capacity window appear alongside numeric settings. New-project priorities include supplier limits, minimum quality, contingency and coordination cost. Profile screens also contain evidence and confidence structures.

Identify what each role needs to understand at its current task, explain it nearby and defer advanced settings where appropriate. Use brief examples of units, date meaning and relative importance. The preferred experience is guidance within the task, rather than a decorative onboarding tour.

## Constraints for the UX improvement plan

| Control to preserve | Consequence for the proposed experience |
| --- | --- |
| FastAPI authority and PostgreSQL persistence | UX changes render server data and invoke validated commands. Frontend action visibility complements server checks. |
| Active membership and project relationships | Every view and action follows the current organization, role, invitation, award and reviewer assignment. |
| Private competitor evidence | Better comparisons use authorized projections. Customer summaries and supplier/contractor competitors retain their confidentiality boundaries. |
| Eligibility before ranking | Hard failure reasons remain visible and disqualified alternatives cannot become selectable through styling or price emphasis. |
| Human contractor award | Factor Rating remains a shortlist tool; technical/commercial evaluation and customer award remain distinct. |
| Customer-controlled priorities | Local AHP remains within approved customer groups. Experience applies to contractor selection and does not silently become an extra supplier group. |
| Separate tender and engineering baselines | Preliminary scope and approved execution quantities retain different labels, records and approval states. |
| Current source versions | Changed or expired inputs require fresh calculations/review. Interfaces cannot use stale approved-looking records to authorize decisions. |
| Transactional financial and capacity controls | Approval summaries reflect actual reservations, shared capacity and current costs. Provisional materials are not counted twice. |
| Customer order release | Contractor preparation, customer release and supplier acknowledgement remain separate actions with clear consequences. |
| Immutable records | Revisions/amendments preserve original terms and audit evidence; history is not overwritten for visual convenience. |
| Simulated academic case | Demonstrations remain labelled simulated. The UX plan covers existing procurement coordination, with payments, ERP, autonomous awards and certified engineering outside this release. |

Preserve the original requirement IDs and acceptance wording in the PRD and traceability: 49 functional requirements, 15 nonfunctional requirements and 15 acceptance scenarios. The UX01–UX12 labels in this report are analysis labels, not replacements for source requirement IDs.

## Evidence and usability validation

There are automated browser checks with separate role contexts, PostgreSQL integration tests and calculation expectations. Relevant recent evidence includes the guided customer journey, responsive project cards and upload/privacy fixes. Real first-time participant usability remains unmeasured; automated task completion does not prove that a customer understands the workflow.

The retained full backend result is 133 tests at an earlier source revision. The latest upload change has five focused PostgreSQL checks and an isolated browser check. Its 17/25 MiB uploads preserved downloaded bytes, its 26 MiB selection sent no upload request, and competing proposal evidence remained private. Historical performance, contrast and recovery results retain their original scopes; use them as context rather than treating them as new whole-application measurements.

For a UX plan, validate representative tasks with each role: create/submit a project, respond to an invitation, prepare engineering lines, quote a package, review a recommendation, release an order, record a receipt and recover from changed inputs. Measure unaided completion, time to find the next action, input errors, wrong-role attempts and ability to explain the approval's consequence. Agree numeric targets before testing and compare the redesigned flow with the current one.

The current main demo is deliberately small. Later-stage task tests should use separate simulated test data. `scripts/verify_browser.py` provides an isolated full-workflow environment; main demo activity should be preserved.

## Requested output from the planning AI

Use the following instruction together with this report:

> You are a senior UX architect working on ProcurePlan Solar. Produce a practical UX improvement plan for the existing application described here. Keep the visual design plain, generic and usable, with clear typography and one dominant next action where appropriate. Treat confirmed implementation facts, completed fixes and untested usability hypotheses separately.
>
> Prioritize the remaining problems across customer, contractor, supplier and administrator/reviewer roles. Explain the priority by user impact and implementation dependency. Cover role-specific information architecture, guided task flows, handoffs and waiting states, structured replacement forms for technical inputs, decision/approval summaries, error recovery, current/history views, responsive behavior and accessibility.
>
> For each proposed change, identify the affected screen and source component, the trigger and intended new behavior, a concrete example, whether existing APIs suffice or a backend change is needed, effort/dependencies, and a measurable acceptance check. Preserve backend authorization, confidentiality, eligibility gates, customer strategic control, source freshness, financial/capacity reservations, immutable history and explicit order release. Preserve original requirement IDs and acceptance wording.
>
> Provide a phased implementation roadmap, representative screen outlines and a usability test plan. Identify questions or assumptions that materially affect the plan. Explain any proposal that changes a business workflow rather than just presenting it more clearly. Start from the current guided customer flow, project cards and corrected attachment behavior. The requested output is a plan; implementation follows a separate decision.

## Source and screenshot references

Application source reviewed: `5bb012e996859c0ec77ec4bd928f0fa4096be081`. Architecture and rule references: `docs/TECHNICAL_DESIGN.md`, `docs/API_CONTRACT.md`, `docs/openapi.json`, `docs/IMPLEMENTATION_PLAN.md`, `docs/source/PRD_TEXT.txt`, `docs/DECISIONS.md`, `AGENTS.md` and `docs/USER_GUIDE.md`.

Evidence references: `trackers/evidence/customer-guide-verification.json`, `project-grid-verification.json`, `clean-demo-browser.json`, `upload-browser.json`, `upload-main.json`, `upload-integration.xml` and `upload-validation.xml`. These retain dated snapshots and distinct test datasets.

The accompanying image bundle includes:

| Screenshot | What it shows |
| --- | --- |
| `browser-clean-demo-projects.png` | One project card after cleanup, while that project was still a draft. Its later tender status is not reflected in this image. |
| `browser-clean-demo-brief.png` | The first customer brief review task before submission. |
| `browser-upload-main-contractor.png` | The actual invited contractor overview and contextual attachment guidance before its own proposal exists. |
| `browser-upload-too-large.png` | A clear oversized-file error and named project attachment target in isolated test data. |
| `browser-upload-mobile-profile.png` | Mobile capability profile, raw data presentation and evidence upload controls. |
| `browser-topsis-ranking.png` | A historical technical decision screen from the earlier full workflow; later upload changes do not make this a fresh whole-screen verification. |

The report and images contain project implementation details and simulated examples, with no login passwords, session cookies or private configuration.
