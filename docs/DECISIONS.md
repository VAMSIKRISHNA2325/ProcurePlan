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
