# Release checklist

All boxes start unchecked. A plan document does not establish application readiness.

## Local functional release

- [ ] Fresh checkout setup and supported versions documented and tested.
- [ ] All 49 FR requirements, including P1, have passing evidence.
- [ ] All 15 NFR requirements have the required inspection or measured evidence.
- [ ] AS-01 through AS-15 pass; critical browser flows use distinct role sessions.
- [ ] One active contractor award, immutable versions, stale decision rejection and buyer-only release verified.
- [ ] Independent Factor Rating, AHP, TOPSIS, tender, allocation and date fixtures pass.
- [ ] Remaining procurement budget, fee/material reconciliation and shared capacity are transactionally correct.
- [ ] Competitive bids, quotes, files, exports, notifications and logs obey confidentiality.
- [ ] Sessions revoke; CSRF, reset, upload and direct-ID negative checks pass.
- [ ] Duplicate commands, concurrent awards, stale updates and parallel receipts cannot corrupt records.
- [ ] Receipt and inspection balances reconcile; rejected goods and replacements remain visible.
- [ ] Normal screen and up-to-20-supplier calculation performance measured against PRD targets.
- [ ] Keyboard, labels, focus, contrast and responsive key flows reviewed.
- [ ] Application restart preserves committed records and private evidence.
- [ ] Database plus files backup restored into an isolated environment with manifest reconciliation.
- [ ] No open critical/high core-workflow, security or data-integrity defect.

## Academic evidence and handover

- [ ] Source, tests, locks, migrations, build manifest and environment example included.
- [ ] Simulated input dataset and independent calculation evidence included.
- [ ] All PRD report types implemented with source version/date and simulated-data labels.
- [ ] Baseline and sensitivity experiments use comparable cohorts and disclose assumptions.
- [ ] Usability or field impact claims have actual evidence, or are labelled unmeasured.
- [ ] Operator guide, role guide, TDD, calculations and demo script are current.
- [ ] Traceability is reconciled with actual test and code paths.
- [ ] Final limitations and unresolved external dependencies are explicit.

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
