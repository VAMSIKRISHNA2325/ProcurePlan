# ProcurePlan Solar limitations and verification boundaries

This document describes the **14 October 2026 working-tree handover**, not a completed release declaration. The implementation lead records actual commands, tested revisions and remaining requirements in [TEST_EVIDENCE.md](../trackers/TEST_EVIDENCE.md), [REQUIREMENTS_TRACEABILITY.csv](REQUIREMENTS_TRACEABILITY.csv) and [RELEASE_CHECKLIST.md](RELEASE_CHECKLIST.md). Code presence, a runbook or a CI definition cannot close a required check.

## External and academic boundaries

| Area | Boundary / pending evidence |
| --- | --- |
| Hosted application | No named cloud target, credentials, spending authorization or hosted HTTPS smoke result has been supplied. Container/local support does not establish hosted readiness. |
| Participant usability, NFR-01 | Real first-time-user observations have not been collected. The study payload reports `NOT_MEASURED`, zero participants. Automated keyboard/contrast checks do not replace this. |
| Field results | Organizations, prices, quantities, qualifications, capacity and delivery cases are simulated. No verified engineering adequacy, project savings, generation yield or supplier field performance is established. |
| Academic assumptions | DECISIONS.md contains proposed defaults including buyer of record, open-book model, threshold, 70:30 weights, calendar-day schedule and missing-history rubric. Mentor validation is not recorded as complete. |
| Communication | Notifications are in-app. The password-reset adapter creates a private local token; external email/SMS delivery and managed monitoring are not configured. |
| Real commercial use | The academic workflow must not issue real invitations or purchase commitments without separate organizational authorization and policy review. |

## Verification still requires an actual release run

Prior targeted PostgreSQL, calculation and browser work is recorded by the implementation lead. The final consolidated result, tested commit, fresh-checkout startup, restart durability, consistent database/files restore, CI run and requirement reconciliation must be recorded after execution on the final source. Do not infer these results from earlier targeted runs or this manifest.

The browser journey uses separate role contexts and a live production frontend, with some auxiliary API setup recorded explicitly. Its dataset is one RFQ package with two suppliers, not the eight-package AS-01–AS-15 API acceptance dataset. Its `browser-metrics.json` discloses runtime, viewports, sampling, failures and unmeasured cases. The browser case does not measure a late receipt or a 20-supplier browser calculation; the former has a separate API case and the latter needs a separately recorded NFR-04 measurement. Record actual normal-screen measurements against NFR-03 and their environment instead of treating a build or a unit test as latency evidence.

CI is configured for Linux locked dependencies, PostgreSQL migration, backend tests, lint/type checking and the production frontend build. Browser execution is opt-in and uses a separate app database. The workflow has not been declared executed by this documentation task. Skips, failures and absent artifacts leave corresponding gates open. No CI deployment job is included.

## Operational limits

The supplied backup/restore adapter targets the local Compose database at port 55432 and the Compose evidence volume. It briefly stops Compose API and worker; independently running host writers must be stopped separately. A host API's `.runtime/uploads` is a different store and is not archived by that adapter. Restore verifies the archive hashes and creates a new disposable database/files directory; evaluating authenticated restored records/files remains a separate check. It does not replace a live application or provide managed continuous backup, point-in-time recovery or zero-data-loss host-disaster recovery.

PostgreSQL, private evidence and a worker must remain available. The single-host design is not high availability. Notification delivery has bounded retries and needs operator investigation of failures. Hosted secret injection, TLS, protected storage, monitoring destinations, retention policy and upgrade/rollback rehearsal are deployment responsibilities still pending a named environment. Immutable commercial and audit history must not be removed by generic cleanup.

The build manifest records configured container digests and hashes of selected working-tree files. It does not record a final application image digest, signed provenance or release completion. Regenerate those hashes when the underlying files change and capture the actual release revision/image identifiers after the final build. The observed Windows host Node version differs from the pinned container/CI patch version; record which runtime produced each measurement.

## Deliberate version-one boundaries

Allocation selects one supplier per comparable material package; split quantities across suppliers are future scope. Scheduling uses calendar days and finish-to-start dependencies, with explicit staging, safety and approval periods; it does not model a construction resource calendar or qualified electrical design. Currency is INR with English-first presentation and simplified explicit landed-cost fields. Tax, freight and contractual requirements require case-specific review before real use.

Future-scope solar design/generation assistance, enterprise ERP/payment integration and field integrations are not implied by the procurement application. Academic cheapest/additive/portfolio/date comparisons and sensitivity scenarios explain frozen simulated inputs; they do not authorize awards or demonstrate causal real-world improvement.

These boundaries do not reduce the committed P0/P1 scope. Any required behavior without passing evidence remains open in traceability; future scope and unmeasured external outcomes must remain visibly distinct from implementation defects.
