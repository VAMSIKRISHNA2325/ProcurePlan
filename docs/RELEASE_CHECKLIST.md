# Release checklist

Execution review: 14 October 2026, application source `8e2d5831843cbaf50afa8baf040d5b0baf07d43f`. Checked items have local evidence in trackers/TEST_EVIDENCE.md. Full LOCAL_READY and HOSTED_READY remain undeclared; open items below are required verification or external deployment dependencies.

## Local functional release

- [x] Fresh checkout setup and supported versions documented and tested.
- [x] All 49 FR requirements, including P1, have passing evidence.
- [ ] All 15 NFR requirements have the required inspection or measured evidence.
- [x] AS-01 through AS-15 pass; critical browser flows use distinct role sessions.
- [x] One active contractor award, immutable versions, stale decision rejection and buyer-only release verified.
- [x] Independent Factor Rating, AHP, TOPSIS, tender, allocation and date fixtures pass.
- [x] Remaining procurement budget, fee/material reconciliation and shared capacity are transactionally correct.
- [x] Competitive bids, quotes, files, exports, notifications and logs obey confidentiality.
- [x] Sessions revoke; CSRF, reset, upload and direct-ID negative checks pass.
- [x] Duplicate commands, concurrent awards, stale updates and parallel receipts cannot corrupt records.
- [x] Receipt and inspection balances reconcile; rejected goods and replacements remain visible.
- [x] Normal screen and up-to-20-supplier calculation performance measured against PRD targets.
- [x] Keyboard, labels, focus, contrast and responsive key flows reviewed.
- [x] Application restart preserves committed records and private evidence.
- [x] Database plus files backup restored into an isolated environment with manifest reconciliation.
- [ ] No open critical/high core-workflow, security or data-integrity defect.

## Academic evidence and handover

- [x] Source, tests, locks, migrations, build manifest and environment example included.
- [x] Simulated input dataset and independent calculation evidence included.
- [x] All PRD report types implemented with source version/date and simulated-data labels.
- [x] Baseline and sensitivity experiments use comparable cohorts and disclose assumptions.
- [x] Usability or field impact claims have actual evidence, or are labelled unmeasured.
- [x] Operator guide, role guide, TDD, calculations and demo script are current.
- [x] Traceability is reconciled with actual test and code paths.
- [x] Final limitations and unresolved external dependencies are explicit.

## Hosted release when authorized

- [ ] Named environment and spending/deployment authorization exist.
- [ ] Secrets injected, debug disabled, TLS active, database private, demo access controlled.
- [ ] Images and dependencies pinned; release and migrations tested in staging.
- [ ] Bootstrap administrator created through documented procedure; demo passwords not public.
- [ ] Monitoring and backup destinations work; backup/restore evidence retained.
- [ ] Application rollback and compatible database migration policy documented.
- [ ] Hosted health checks and role workflow smoke test pass.
- [ ] Production readiness claims are limited to the tested academic deployment scope.

Record LOCAL_READY and HOSTED_READY separately, with commit, date and evidence. A cloud credential blocker does not imply local implementation failed; it also does not justify claiming hosted completion.

NFR-01 needs actual first-time participants; NFR-11 requires a real authorized cloud host. Core integrity/privacy/authorization tests found no unresolved critical/high issue, but external container advisory clearance remains open after Docker Scout auto-review rejection and absent login. Remote CI also remains NOT_RUN (P01-04). Clean checkout used fresh isolated Compose volumes and exact committed source; Docker may reuse identical hash-locked dependency layers. Recovery/role boundaries and optional test-mode skips are disclosed in the evidence register.

NFR-01 needs actual first-time participants; NFR-11 requires a real authorized cloud host. Core integrity/privacy/authorization tests found no unresolved critical/high issue, but external container advisory clearance remains open after Docker Scout auto-review rejection and absent login. Remote CI also remains NOT_RUN (P01-04). Clean checkout used fresh isolated Compose volumes and exact committed source; Docker may reuse identical hash-locked dependency layers. Recovery/role boundaries and optional test-mode skips are disclosed in the evidence register.
