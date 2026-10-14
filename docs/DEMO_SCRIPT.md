# ProcurePlan Solar academic demo

Every organization, price, capacity and order used here is **SIMULATED LOCAL DEMO ONLY**. Demonstrate software behavior and disclosed decision assumptions. Do not issue real invitations, purchase commitments or claim verified savings, engineering validation or participant usability. Source acceptance IDs and wording below are preserved from [the PRD](source/PRD_TEXT.txt).

## Prepare the evidence and live application

Follow [the operator guide](OPERATOR_GUIDE.md) to bootstrap, start Compose, migrate, create `procureplan_test`, seed and smoke-check `http://localhost:3140`. Keep `.runtime/demo-credentials.json` private. The live browser API uses the demonstration database; PostgreSQL integration tests use the separate disposable test database and may truncate it. Do not run integration suites concurrently.

Run the complete acceptance journey separately so its evidence is easy to identify:

```text
.venv/Scripts/python.exe -m pytest tests/integration/test_acceptance.py -q
```

On Linux use `.venv/bin/python`. This test creates authenticated, separate role clients and runs actual transitions on PostgreSQL. Its controlled test clock reproduces tender deadlines and late delivery; no production clock or workflow is bypassed. It covers eight material packages and the six-vendor/four-vendor portfolio case. The independently calculated expectations are in the test and [decision_reference.json](../fixtures/decision_reference.json). Preserve the command, timestamp, tested revision and actual result in the evidence register. This document does not mark the test executed for a future release.

For the visual journey, install Chromium and opt in:

```powershell
.venv/Scripts/python.exe -m playwright install chromium
New-Item -ItemType Directory -Force trackers/evidence | Out-Null
$env:PROCUREPLAN_BROWSER_TESTS = "1"
$env:PROCUREPLAN_BROWSER_URL = "http://localhost:3140"
.venv/Scripts/python.exe -m pytest tests/e2e -q
```

Linux equivalent:

```bash
.venv/bin/python -m playwright install --with-deps chromium
mkdir -p trackers/evidence
PROCUREPLAN_BROWSER_TESTS=1 PROCUREPLAN_BROWSER_URL=http://localhost:3140 .venv/bin/python -m pytest tests/e2e -q
```

The browser test creates a new simulated project and uses independent Chromium contexts for customer, contractor, supplier and reviewer. It exercises the live production frontend with some explicitly recorded API setup, one supplier package, two supplier offers, contractor competition, release, physical receipt/inspection and exports. It complements the eight-package API acceptance case. Read `browser-metrics.json`: require `status: PASSED`, inspect failed requests and measured conditions, and retain `not_measured`. Its receipt case is not the late-delivery case; late defective behavior belongs to the PostgreSQL acceptance journey. Screen timing includes navigation/render/network-idle conditions and is not a general hosting benchmark.

Use `scripts/verify_browser.py` with the project virtualenv for a repeatable fresh browser case if the main app already contains completed-case imports or many in-progress demonstrations. It keeps those records intact and uses a separate local PostgreSQL/Compose project. Customer walkthroughs now use the current-step guide: brief review → priorities → submission, followed by qualification, recommendation and contextual approvals. Previous evidence and reports are opened under the collapsed project-records section; technical roles retain their tabs.

## Presenter walkthrough

Use the project ID recorded by the successful browser journey to revisit its current state at `/projects/<project-id>`. For a from-scratch presentation, create a new project through the same screens and use the browser artifacts for transitions whose deadlines require elapsed time. Do not silently change live system time or populate a completed status directly. Use separate browser profiles and assigned credentials rather than sharing one active workspace between people.

| Step | Presenter and screen | What to show |
| --- | --- | --- |
| 1 | Customer, project creation and Overview | 5 MW DC and separate AC value, region, INR budget, dates, saved priorities, approved guardrails and next project stage. |
| 2 | Customer, Contractor selection | Five contractors; capacity and region failures; only three factor-ranked candidates; identical tender baseline/deadline for invitees. |
| 3 | Contractor and reviewer, tender | Own private bid, SCADA omission adjustment and lower-specification transformer rejection. Explain technical/commercial scores separately. |
| 4 | Customer, contractor evaluation | Select an eligible second-ranked bid with a reason; show the preserved evaluation and award history. |
| 5 | Awarded contractor, reviewer, customer, Engineering BOQ | Engineering versions 1 and 2, line diff, independent review, customer approval; distinguish the bid BOQ. |
| 6 | Contractor, Schedule and RFQs & quotes | Finish-to-start links and material dates, approved lines packaged for RFQs, own supplier quote and private evidence. |
| 7 | Contractor, AHP & TOPSIS | Inconsistent local matrix blocked at CR about 0.18; corrected judgments, customer group weights, global weights and complete eligible ranking. |
| 8 | Supplier and contractor, negotiated revision | Original and revised quote versions; old TOPSIS stale; fresh ranking preserves the approved AHP where unchanged. |
| 9 | Contractor, reviewer, customer, Supplier portfolio | Use the eight-package API evidence for six independent winners constrained to four vendors. Explain feasibility and cost/score tradeoff before review and approval. |
| 10 | Customer and supplier, Purchase orders | Draft terms, earliest long-lead initiation/release, customer-only release, supplier acknowledgment and dispatch claim. |
| 11 | Contractor, Schedule and Inbox | A predecessor/milestone shifts by ten days; forecast material dates/slack and notifications update; released terms remain frozen. |
| 12 | Site role, Receipts & quality | Physical partial receipt of 60, inspection accepts 50 and rejects 10. Use the late API cohort to explain quantity-based OTD and quality acceptance. |
| 13 | Supplier, direct access; Reports | Competitor quote denied and logged; authorized report export and frozen historical download; simulated-data disclosure. |
| 14 | Reviewer, academic study | Comparable frozen-input baselines and sensitivity; disclose neutral history, local assumptions, unmeasured field savings and participant results. |

## Exact acceptance scenarios

These are the source scenarios and expected results, not a declaration that all release checks have passed. The reproducible API path is `tests/integration/test_acceptance.py`; the live browser case has the narrower dataset described above.

| ID | Scenario | Expected result |
| --- | --- | --- |
| AS-01 | Customer creates a 5 MW project, sets priorities and submits the brief. | Project reaches CONTRACTOR_PREQUALIFICATION; weight version is saved. |
| AS-02 | Five contractors are evaluated; one fails capacity and one fails service region. | Only three eligible contractors receive factor ranks; failures show reasons. |
| AS-03 | Customer invites the top three contractors. | Each receives identical tender baseline and deadline. |
| AS-04 | Contractor B excludes SCADA and Contractor C proposes a lower transformer rating. | Scope-normalization matrix flags both deviations and evaluated costs reflect mandatory adjustments. |
| AS-05 | Contractor A has best technical score; Contractor C has lowest price. | Combined 70:30 score ranks the best-value bid; customer sees both dimensions. |
| AS-06 | Customer awards the second-ranked contractor. | System requires reason and stores approval; no data are overwritten. |
| AS-07 | Selected contractor submits detailed BOQ/BOM Version 2. | Customer sees changes from Version 1 and approves or requests revision. |
| AS-08 | A supplier fails capacity but is cheapest. | Supplier is ineligible and excluded from TOPSIS. |
| AS-09 | Contractor pairwise comparisons produce CR 0.18. | AHP session cannot be approved until comparisons are revised below threshold. |
| AS-10 | Supplier quote is revised after negotiation. | New quote version triggers re-ranking; original version remains available. |
| AS-11 | Top-ranked suppliers create six vendors but customer limit is four. | Portfolio comparison proposes a compliant limited-supplier alternative or requests approval. |
| AS-12 | Transformer lead time is longer than installation sequence suggests. | Latest PO date is earlier than several packages installed before it. |
| AS-13 | Project milestone shifts by 10 days. | Affected required dates and procurement slack recalculate; notifications are generated. |
| AS-14 | Supplier delivers partial defective quantity late. | Receipt, rejection and performance KPIs update without changing historical PO terms. |
| AS-15 | Supplier attempts to open a competitor quote URL. | Backend returns access denied and logs the event. |

The API fixture gives A technical 90 and quoted INR 10,000,000; B technical 80 and quoted INR 11,000,000 with INR 200,000 evidenced SCADA adjustment. A scores **93** and B **82.7857142857** on the 70:30 rule. C's lower transformer specification excludes it despite the cheapest quote. The customer awards second-ranked B with a reason. This AS-05 fixture is distinct from the separate small numerical fixture in CALCULATION_FIXTURES.md; preserve both rather than changing the source scenario.

For the late quantity case, 60 received and inspected units with 50 accepted and 10 rejected give quality acceptance **83.3333333333%**. The test's due cohort is wholly late, so OTD is **0%**; pending quantities and frozen commitment dates remain explicit. Do not apply those values to a differently dated live project.

## Close the evaluation honestly

Show the actual test reports, frozen decision/source versions, browser screenshots and metrics from the tested revision. Distinguish measured automated screen checks from first-time-user usability. No real participant study, cloud HTTPS deployment or field engineering/savings measurement is established by these simulated workflows. Check [LIMITATIONS.md](LIMITATIONS.md) and reconcile [requirements traceability](REQUIREMENTS_TRACEABILITY.csv) and [release gates](RELEASE_CHECKLIST.md) before claiming readiness.
