# Implementation decision register

Status: proposed academic defaults for development; not evidence of mentor or user approval. Full detail and rationale are in IMPLEMENTATION_PLAN.md section 3. Codex may proceed using these defaults, record validation needs and keep each version explicit.

| ID | Topic | Default | Status |
| --- | --- | --- | --- |
| D-01 | Buyer | Customer organization | PROPOSED_DEFAULT |
| D-02 | Commercial model | Open book; final material awards replace provisional materials | PROPOSED_DEFAULT |
| D-03 | Case | Simulated 5 MW, separate DC/AC fields, INR | PROPOSED_DEFAULT |
| D-04 | Contractor award | Technical 70%, commercial 30%, technical threshold 70 | PROPOSED_DEFAULT |
| D-05 | Scope | All P0 and P1; future scope excluded | PRD_BASED |
| D-06 | Supplier allocation | One supplier per package, portfolio guardrails enforced | PROPOSED_DEFAULT |
| D-07 | Supplier priorities | Four groups explicitly derived and approved from customer preferences | PROPOSED_DEFAULT |
| D-08 | AHP | Local geometric-mean weights; dominant eigenvalue for CR; RI table frozen | PROPOSED_DEFAULT |
| D-09 | Approval | Reviewer then customer BOQ approval; customer supplier portfolio/PO approval | PROPOSED_DEFAULT |
| D-10 | Schedule | Calendar days, FS dependencies, explicit initiation/release dates | PROPOSED_DEFAULT |
| D-11 | Confidentiality | Approved supplier summaries for customer; no competitor quote exposure | PRD_BASED |
| D-12 | Runtime | Next.js, FastAPI, PostgreSQL, Compose; compatible versions pinned at bootstrap | PROPOSED_DEFAULT |
| D-13 | Identity | Server managed revocable cookie session, CSRF, verified memberships | PROPOSED_DEFAULT |
| D-14 | Notifications | In app first; external email adapter optional | PROPOSED_DEFAULT |
| D-15 | Hosting | Local first; named external environment chosen later | OPEN_EXTERNAL |
| D-16 | KPI cohorts | OTD due commitments; QAR finalized inspections; pending quantities explicit | PROPOSED_DEFAULT |
| D-17 | Default score penalty | Portfolio gamma 0, explicit sensitivity cases | PROPOSED_DEFAULT |
| D-18 | Missing history | Disclosed neutral rubric score 50 with sample/confidence | PROPOSED_DEFAULT |

## New or changed decision template

- Decision ID and date:
- Product question and PRD reference:
- Options considered:
- Chosen rule and rationale:
- Status and deciding authority:
- Configuration/version affected:
- Data migration or stale-run impact:
- Test/evidence links:
- Revisit trigger:

Do not retroactively edit an approved decision silently; create a successor entry.


## Implemented defaults and validation record - 14 October 2026

The kickoff authorizes these proposed academic defaults for implementation. This record distinguishes software checks from mentor validation, which remains pending.

| Defaults | Rationale | Configuration / version boundary | Actual validation |
| --- | --- | --- | --- |
| D-01/D-02 customer buyer/open book | Preserve approval authority and avoid adding provisional materials twice | Buyer role is fixed in this release; landed quote lines and approved project guardrails are versioned | AS-06, AS-11, AS-12; cancellation and release tests |
| D-03 simulated 5 MW/INR | Supplied academic case; separate AC/DC dimensions | Customer brief, custom scope, units and money DTOs; simulated organization flag | AS-01 and custom brief test; completed_case_v1 from actual API journey |
| D-04 contractor 70:30/threshold 70 | PRD initial award model | Immutable admin tender template, frozen per tender; never includes Factor Rating in final score | Independent normalized bid scores and AS-04 through AS-06 |
| D-05/D-06 all P0/P1/one supplier per package | Preserve scope and avoid unauthorized split quantities | Portfolio max suppliers/budget/quality/dates; no split awards | Exhaustive independent allocation oracle, AS-08 through AS-11 and capacity race |
| D-07/D-08 hierarchy/GM/eigenvalue CR | Preserve customer strategic ownership and reproducible local judgments | Preference/AHP versions, RI table and algorithm version; CR ceiling 0.10 | Independent matrices, AS-09, frozen replay and supersession regressions |
| D-09 reviewer/buyer approvals | Prevent technical or interested-party self approval | Explicit assigned reviewer; relationship disclosures and immutable approval records | Four role browsers and multi-role negative tests |
| D-10 calendar days/FS/date separation | Academic schedule with explicit clock and buffers | Versioned DAG, line lead/staging/safety/approval days; PO commitments frozen | Independent dependency/date cases; AS-12 through AS-14; terms/date amendment test |
| D-11 through D-14 confidentiality/runtime/sessions/in-app | Single authoritative API and private role evidence | Same-origin boundary, revocable cookies/CSRF, private file volume, versioned templates and retry outbox | PostgreSQL/security/browser suite; locks/builds; final dependency audits |
| D-15 hosting | Avoid provisioning without named-target/spend authorization | Local Compose; prepared HTTPS override requires PUBLIC_ORIGIN/TLS_DIR/authorized host | Local health/role smoke; HTTPS config parsed only. Hosted smoke NOT_RUN |
| D-16 through D-18 KPI/gamma/missing history | Disclose denominators, avoid inventing evidence | Frozen performance cohorts; customer gamma defaults 0; neutral history 50 with sample/confidence; study perturbations are counterfactual | Hand KPI cases, AS-14, gamma/sensitivity and historical snapshot tests |
| D-19 generic usable interface | User direction during implementation | System fonts, neutral sidebar, simple controls/tables, descriptive headings; decorative artwork and animations removed | Typecheck/production Docker build; final browser visual check |

A price-only comparator uses exact landed totals on the same eligible cohort. The direct additive comparator uses TOPSIS vector-normalized benefit values and `1-r` for costs, with normalized weights. Sensitivity renormalizes weights and preserves local ratios in group-focused scenarios. Scheduling compares modeled calendar-day storage exposure; monetary savings and participant timing are NOT_MEASURED. Controlled released-PO amendments support terms and dates before execution; changed monetary quantities require a new approved procurement baseline.

## D-20 - Guided customer process, 14 October 2026

Authority: the user reported that the customer project page exposed too many options and requested guidance through the process. Customer pages now present one current task, progressive brief review, contextual waiting instructions and the next approval. Past records and technical detail are opened on demand; future stages are not navigation choices on a draft. The register is simplified to projects and Continue actions. Actual server status and saved BOQ/portfolio/order records determine the presented task; FastAPI still owns permissions, transitions and calculations. Customer approvals retain source versions, reasons and confirmation dialogs.

Validation: production TypeScript/build, an isolated real PostgreSQL four-role browser journey, a read-only main-app draft check, keyboard/focus/contrast and laptop/tablet rendering. The mutable full browser case needs a fresh five-contractor/six-supplier seed; previously imported completed cases change the global contractor cohort and are preserved in the main app. The new `scripts/verify_browser.py` runs that case in separate local volumes and stops only its own containers. This software check addresses reported confusion; it does not close the still-unmeasured NFR-01 participant review.

## D-21 - Customer project card grid, 14 October 2026

Authority: the user requested one box per project and a clear typography hierarchy. The customer register now uses a responsive card grid: project name, location, simulation label, current step and Continue action. System fonts and plain bordered cards follow the user's generic usable styling preference. The semantic hierarchy is page h1, register h2 and project h3; measured text sizes are 28/20/18px, with 14px current steps, 13px locations and 12px labels. Long names wrap and the grid adapts to available width. Search, saved server records and guided project navigation retain their behavior.

Validation: production build/typecheck and read-only Chromium on existing PostgreSQL data. All ten customer projects have one card. Desktop/tablet/phone layouts, search/no-results recovery and keyboard Continue pass; no overflow, unexpected JS/console errors, procurement writes or contrast failures in 191 sampled text elements. The contractor register was checked in a separate browser context. See trackers/evidence/project-grid-verification.json; first-use participant review remains open.

## D-22 - User-authorized clean local demo, 14 October 2026

Authority: the user explicitly requested removing all site data and creating one new project and a few contractors. This supersedes earlier instructions to preserve the accumulated main demo records. A consistent private database/evidence backup was completed first. The development database's thirty domain tables were reset transactionally, retaining the schema and all immutable-evidence/released-PO triggers. Only six basic demo identities/memberships were retained with unchanged passwords: customer, reviewer, contractors 1-3 and the basic supplier login. The supplier has no seeded profile or assigned project.

The authoritative API created and independently verified three simulated contractor profiles (Helio EPC, Suncrest Engineering, Prakash Solar), created Punjab Solar - 5 MW as a DRAFT, and assigned its reviewer. All fourteen previous projects and six active evidence files were removed; old tender/BOQ/quote/award/order/delivery/report data and imported completed-case accounts were cleared. Existing historical verification artifacts and the private checkpoint are archived evidence, not live site records. No invitations or commitments were issued. Actual PostgreSQL counts, six separate browser logins, the single card and initial guided brief pass; see demo-reset-verification.json and clean-demo-browser.json.

## D-23 - Larger uploads and permitted attachment targets, 14 October 2026

Authority: the user supplied failed-attachment screenshots. Actual Nginx evidence showed an 18,173,873-byte request rejected with 413 by the former 10m cap. A second screenshot showed the contractor lacked the awarded relationship for project-level uploads. The default file limit is now 25 MiB, with a 27m multipart request cap in local and TLS Nginx configurations. FastAPI publishes its configured limit/types; shared project/customer/profile forms show that policy, validate selections and give actionable size/type errors. Raw resource-ID inputs are replaced with named existing records filtered through the same authoritative upload policy. Preaward contractors use their own proposal or company profile; awarded project attachment permissions are preserved. No access rule is weakened.

Validation: five focused PostgreSQL checks pass, including large private byte preservation, oversized rejection without document persistence, actual role/owned-resource targets, competitor/foreign-resource denial and invalid/active-PDF rejection. Isolated real Chromium/Nginx/API/PostgreSQL uploads at 17 and 25 MiB succeed and exact downloaded bytes match; a 26 MiB selection is blocked before upload. Actual main project remains TENDER_OPEN at revision 7, zero procurement writes. TypeScript/production build/Ruff pass; 157 sampled text contrasts have zero failures. Current-source full-suite/participant/hosted checks are not inferred from these focused checks.

## D-24 - Revised V2 simulated marketplace, 13 December 2026

Authority: the user's private V2 implementation pack supersedes conflicting V1 procurement ordering for **new V2 projects**. The V1 PRD, acceptance text, IDs, legacy projects, reviewer led engineering and purchase order controls are retained as historical V1 behavior. A project `workflow_version` selects the policy path; legacy routes reject V2 projects. V2 Factor Rating is a contractor shortlist only. Verified technical, region, capacity, delivery and budget gates precede rankings. The customer issues the shared contractor RFQ and explicitly chooses a current eligible submitted bid. A contractor may source suppliers before award using an invitation owned proposal. Supplier catalog offers are indications until an explicit confirmed response. Requests are grouped once per supplier per contractor batch. OR-Tools selects one current confirmed supplier per line under material budget and optional supplier count; pre-award bids do not reserve firm funds or stock. Selection rechecks quotes, stock, capacity and budget under locks and reserves the selected total once.

The calculation version is `procureplan-v2.1`. Customer four weight priorities govern contractor shortlist, supplier TOPSIS and final actual bid comparison; mandatory criteria cannot be offset with money. A contractor proposal cannot reduce customer minimum quantities or change mandatory specification. Shared BOM edits during an open tender create a new baseline and invitations, superseding old responses. Submitted bid, message, response, allocation and BOM snapshots are append only. Observer membership has directory access only and is separate from administrator. The academic data, every external communication, and all resulting selections remain simulated and nonbinding. V2 post-award delivery planning/PO integration is explicitly unavailable; legacy execution remains on its prior path.

Evidence and still open V2 checks are in [V2 marketplace handover](V2_MARKETPLACE.md). This successor decision does not rewrite D-04/D-09 or the V1 source acceptance wording.

## D-25 - Punjab V2 sourcing, bid clocks and award forecast, 13 December 2026

Authority: the later targeted V2 workflow request supersedes D-24's immediate invitation acceptance and unavailable post-award V2 execution statements. New V2 projects are Punjab-only, with an explicit district and site. The simulated profile update changes seeded home location metadata idempotently while preserving identities, credentials, catalog, regional service coverage and genuine profiles. Category, region, capacity and indicative duration remain eligibility gates before ranking; a short target is explained rather than relaxed.

The customer stores exact-100 priority weights and separately bounded planning provisions. Optional percentage caps in `V2_WORKS_MAX_PCT`, `V2_FEE_MAX_PCT` and `V2_CONTINGENCY_MAX_PCT` are enforced by FastAPI and supplied to the same-origin sliders; a positive material allowance is still mandatory. Three tender clocks govern supplier replies, formal contractor acceptance and bids. `PREPARE` creates a private contractor BOM and leaves the invitation in `SOURCING`. Full current confirmed coverage, feasible supplier allocation and current contractor eligibility are required for `ACCEPT`; only then can a contractor submit a bid. The bid itemizes actual works, transportation, additional charges, fee and contingency; these replace planning provisions as commercial amounts at award. Selected material is reserved once. A unique current supplier quote per mandatory line is proven by exact independent feasibility checks without relying on a solver time limit.

Award atomically creates a versioned provisional schedule. It is not engineering approval or a PO. Approved engineering BOQ, customer PO release, immutable released terms, versioned schedule forecasts and append-only actual progress remain separate. Supplier delivery changes and recorded actuals inform a new forecast version without mutating released terms. The local academic flow and tests are in [targeted V2 workflow](TARGETED_V2_WORKFLOW.md) and [scheduling](V2_SCHEDULING.md); first-use human observations and hosted readiness remain open.

## D-26 - Exact manual inputs, private procurement PDFs and shared interface, 14 December 2026

Authority: the user's later PDF exports, editable sliders and professional UI request supersedes the earlier neutral-only appearance preference in D-19. The attached examples guide card, slider and action layout; their illustrative supplier counts are never application data. The requested light navy/teal palette applies across existing workspaces. This changes presentation without changing eligibility, ranking, scheduling, approval or PO responsibility.

Manual priority edits commit integer percentages through the existing exact-100 redistribution. Incomplete or invalid text remains a form draft and blocks saving. Monetary values retain integer paise; only dragging snaps to budget-relative increments. PostgreSQL remains the persisted draft and domain store. Four public workspace cards use the existing sign-in, session and reset mechanisms; an optional intended role must match an active server membership. The public Admin card selects monitoring observer access, not legacy engineering-review authority.

Contractor BOM and supplier-confirmation exports read saved authorized records under the project lock. The confirmation report requires current full valid coverage and the existing feasible allocation; exporting does not accept an invitation or create a commitment. Selected totals use saved allocation amounts and do not add included charges twice. PDF bytes and sources are frozen in the existing immutable Note model and scoped to the owning contractor. An expired acceptance window is labelled accurately without extending that window. Archived documents retain their original bytes and generation-time status; history flags superseded sources. No new schema migration is required.

Implementation, changed files, rendering details and honest verification boundaries are recorded in [PDF and interface handover](PDF_EXPORTS_UI.md) and EV-28. Original source requirement IDs, acceptance wording and unresolved participant/CI/hosting/concurrency checks remain unchanged.

## D-27 - Owner-authorized demo credential publication

Authority: the owner explicitly instructed: "THOSE ARE DEMO CREDENTIALS PUSH THEM..EXCEPT THE .ENV". Publish the nine existing simulated demo credential JSON files under `.runtime` on the feature branch. This supersedes earlier privacy wording for those demo login files only. The supplied academic package, reference copies, database dumps, screenshots, PDF samples and other runtime artifacts remain excluded.

Git ignore rules allow the existing root demo/import/datestamped credential files and nested V2 coverage credential JSON files while excluding other runtime content. Root `.env`, generated `*.env` and `.env.*` files remain ignored. Read-only content review found no actual environment secret copies, real token/private-key patterns or raw session/reset credentials in the demo credential JSON files. No merge, public application deployment, account modification or real commercial commitment.

Automatic approval review rejected an initial broader attempt to include the runtime archive/package because authorization explicitly covered demo credentials and the package had previously been marked private. The staged set was cleared and narrowed to those nine credential files and publication documentation before committing.

## D-28 - Self-contained setup on another laptop

Authority: the owner subsequently requested pushing all files required to open the working platform on another laptop, after observing missing content there. A clean clone previously lacked the private pack used by the default V2 importer; the README also selected a legacy-only seed path, and GitHub's default `main` branch is older than the working feature branch.

Publish only the required canonical 19 CSV tables and manifest as `fixtures/v2_demo`, preserving supplied IDs, bytes and hashes. The importer validates all 19 tables, including expected calculation oracles, so a portable fixture retains them without changing import validation or procurement rules. The original package's workbooks, reference documents, runtime archives and database backups remain excluded. This is the necessary runtime data explicitly authorized by the new cross-laptop setup request.

`python scripts/dev.py start` uses host Python's standard library and Docker. It generates per-laptop `.env` only when absent, starts/migrates the containers, imports the tracked V2 fixture and applies the existing Punjab demo update inside the API container. It writes actual V2 setup credentials to ignored `.runtime/local-credentials.json` without replacing published credential files. The developer-only host bootstrap and legacy seed remain available separately. Explicit `--pack` imports still work. PostgreSQL's host port is configurable for isolated verification; its internal port stays 5432. README clone instructions name the working feature branch explicitly. No merge or default-branch change.

Git distributes source and initial demo data; it does not replicate saved PostgreSQL projects or uploaded evidence. Exact-state transfer remains a separate backup/restore operation. Fresh-checkout verification and honest environment boundaries are recorded in EV-29; original acceptance wording, IDs and open hosting/participant/concurrency checks remain unchanged.
