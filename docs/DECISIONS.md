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
