# ProcurePlan Solar Codex Build Kit

Implementation update, 14 October 2026: the local application is now available. Use [README.md](README.md) for commands and [SESSION_HANDOFF.md](trackers/SESSION_HANDOFF.md) for executed evidence and open verification. The original planning-kit introduction below is preserved as the baseline description.

This kit tells Codex how to implement the complete P0 and P1 software described by the supplied ProcurePlan Solar PRD. It contains planning files, not application code. No application tests or deployment have been performed.

## Start

1. Extract the kit into your ProcurePlan repository. Merge with existing docs and trackers if necessary; preserve existing source and instructions.
2. Read docs/IMPLEMENTATION_PLAN.md. The editable Word copy supplied separately contains the same main plan.
3. Open CODEX_KICKOFF_PROMPT.md, copy its contents, and paste them into Codex in VS Code with the repository open.
4. Codex should inspect the repository, resolve the working defaults, implement Phase 00 outputs, and continue into the foundation. It should not merely repeat the plan.
5. In later sessions use CODEX_RESUME_PROMPT.md. The trackers are the progress record.

## Contents

| File | Use |
| --- | --- |
| docs/IMPLEMENTATION_PLAN.md | Full architecture, workflow, calculation, phase, test and release plan |
| docs/source/ProcurePlan_Solar_PRD_v1.0.docx | Unchanged copy of the supplied PRD |
| docs/source/PRD_TEXT.txt | Searchable text extracted from that document |
| docs/REQUIREMENTS_TRACEABILITY.csv | All 49 FR, 15 NFR and 15 AS records with planned phase and evidence fields |
| docs/CALCULATION_FIXTURES.md | Independent small cases for validating algorithms |
| docs/DECISIONS.md | Proposed academic defaults and decision record template |
| docs/RELEASE_CHECKLIST.md | Local, academic and hosted release gates |
| CODEX_KICKOFF_PROMPT.md | First session instruction |
| CODEX_RESUME_PROMPT.md | Continuing session instruction |
| AGENTS_PROCUREPLAN_TEMPLATE.md | Domain rules to merge with existing repository guidance |
| trackers/MASTER_TRACKER.csv | 56 initial tasks with dependencies and exit criteria |
| trackers/BLOCKERS.md | Blocker and rectification record |
| trackers/TEST_EVIDENCE.md | Test result register template |
| trackers/SESSION_HANDOFF.md | Current state and next action |
| trackers/CHANGELOG.md | Implemented change history |

## Scope

Customer → contractor qualification and tender → approved BOQ/BOM → supplier RFQs and AHP–TOPSIS → feasible portfolio and negotiation → customer-approved POs → schedule, deliveries, inspections, reports.

Recommended stack follows the PRD: Next.js/TypeScript, FastAPI/Python, PostgreSQL, versioned deterministic calculations and Docker Compose. Exact supported dependency versions are selected and locked at bootstrap.

The plan uses an indicative 20 week academic schedule. It does not promise that one prompt finishes an entire product in one session. Continue through the saved phase gates until every required behavior has evidence.
