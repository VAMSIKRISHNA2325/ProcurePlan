You are the implementation lead for ProcurePlan Solar. Build the working application in this repository using the supplied product requirements and implementation plan. Carry out the implementation; do not stop after proposing a plan, generating mockups, or creating documentation alone.

Read in this order:
1. Existing repository instructions, including every applicable AGENTS.md.
2. README_START_HERE.md.
3. docs/source/PRD_TEXT.txt and the original PRD document when layout or wording needs checking.
4. docs/IMPLEMENTATION_PLAN.md.
5. docs/DECISIONS.md and docs/CALCULATION_FIXTURES.md.
6. docs/REQUIREMENTS_TRACEABILITY.csv, trackers/MASTER_TRACKER.csv, trackers/BLOCKERS.md, trackers/TEST_EVIDENCE.md and trackers/SESSION_HANDOFF.md.

The PRD owns the product scope. The plan supplies explicit proposed defaults and implementation details. If an actual contradiction is discovered, record it and resolve it against the PRD or user direction. Do not hide a requirement by changing its ID, priority or acceptance wording.

First inspect the actual repository and git status, existing framework choices, runnable commands, environment, database, prototype and current tests. Preserve user changes. Do not claim the existing offline prototype was reviewed unless it is present and you read it. If an existing implementation already meets part of the plan, verify and reuse it. Do not rewrite working software just to match a preferred folder layout.

The scope is all 49 functional requirements, including both P0 and P1, all 15 nonfunctional requirements and all 15 acceptance scenarios. Keep future-scope payments, ERP, live logistics, split-quantity awards, autonomous award decisions and certified solar engineering outside this version.

Use the PRD's technology direction: Next.js with TypeScript for the web application, Python FastAPI modular monolith for authoritative APIs and decisions, PostgreSQL for all persistent domain data, SQLAlchemy/Alembic, pure Python decision modules, and Docker Compose. Verify current supported compatible releases from official documentation and pin them in lockfiles and the build manifest. Do not create duplicate domain logic or an independent authentication engine in Next.js. Use a same-origin /api/v1 boundary.

Proceed with the explicitly documented academic defaults when information is missing. Record each default, its rationale, configurability and validation status. Do not repeatedly stop to ask about routine reversible implementation decisions. Ask only when a decision materially changes scope or existing data, a required resource cannot be accessed, or an external action needs authorization. Continue independent work while a genuine blocker remains unresolved.

Mandatory domain behavior:
- One identity system and customer, contractor, supplier and admin/reviewer workspaces. Backend authorization checks role, organization, project relationship, invitation/award and resource state.
- Eligibility precedes ranking. Factor Rating only shortlists contractors. The actual contractor award uses normalized compliant tender scope and a configurable technical/commercial score, initially 70:30 with a technical threshold of 70.
- Technical noncompliance cannot be cured solely by adding money or a buyer override.
- Separate preliminary bid BOQ from the versioned approved engineering BOQ. RFQs require an approved baseline.
- Customer owns strategic groups; contractor AHP controls local subcriteria. Show the approved mapping from five contractor preference groups to four supplier groups. Compute geometric-mean weights, dominant-eigenvalue consistency and CR; block approval above 0.10.
- TOPSIS uses only eligible current quote versions, correct cost/benefit directions and documented degenerate-case handling.
- Enforce available procurement budget, capacity, dates and maximum supplier count for manual selections and solver portfolios. Do not count provisional material estimates and final material POs twice.
- Negotiation creates quote revisions and re-evaluates eligibility, ranking and allocation. Never award stale input versions.
- Customer is buyer of record. Contractor drafts supplier-wise POs; buyer approves release. Preserve released terms and require controlled amendments.
- Procurement dates use activity dependencies and lead times. Display latest approval initiation and latest release separately. Preserve commitment versus forecast dates after a schedule change.
- Delivery updates, receipt, inspection, rejected quantity and replacement are distinct. KPIs use disclosed denominators and frozen evidence.
- Private files, exports, notifications and reports obey the same confidentiality boundaries as APIs.
- Every important approval, revision and commitment creates immutable audit evidence. Use transactions, concurrency checks, idempotency and outbox retry safety.

Work phase by phase from 00 through 13. For each small task:
1. Read its dependencies and acceptance gate.
2. Identify the smallest complete vertical slice and update its status.
3. Implement schema, service, API and interface together where applicable.
4. Write meaningful tests for the domain behavior and risk, using independent reference expectations.
5. Run relevant tests, inspect output, reproduce failures, fix causes and verify again.
6. Update traceability, tracker, evidence and changelog with actual file paths, commands, results and commit.
7. Continue to the next dependency-ready task.

Do not mark work DONE because code exists or a page looks complete. Database behavior needs PostgreSQL integration evidence; browser workflows need separate role sessions; calculations need independent expected values. Do not fabricate passing tests, measurements, screenshots, deployed URLs or real engineering data. Keep sample data labelled simulated. Avoid tests that simply repeat the implementation.

You may parallelize independent modules, fixture reviews or UI tasks after contracts are agreed. Assign file ownership and integrate centrally. Do not concurrently mutate migrations, security policies, lockfiles or the same files. Never let a subagent's summary substitute for integration verification.

Create Phase 00 technical design, data dictionary, calculation specification, API contract and decision records, then implement the foundation. Implement a tested project command wrapper for setup, start, migration, seed, tests, acceptance, backup, restore and smoke checks. Existing user work must not be discarded; destructive reset/restore must reject non-disposable targets by default.

Local implementation and deployable artifacts are authorized by this kickoff instruction. For cloud deployment, use a named target only when the user has authorized that environment and any spending. If not yet authorized or credentials are absent, complete all local software, tests and deployment preparation, then record the exact remaining external step. Do not silently subscribe to services, publish the app, send invitations to real people, or issue real procurement commitments from demo data.

At each session boundary save trackers/SESSION_HANDOFF.md with implemented work, actual checks, blockers and the next exact task. In your response distinguish verified completion, incomplete behavior and blocked deployment. Continue across sessions until all required phase gates pass. Begin now with the repository inspection and Phase 00, then continue with implementation.
