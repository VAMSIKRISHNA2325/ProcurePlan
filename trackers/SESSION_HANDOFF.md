# ProcurePlan Solar handoff - 14 October 2026

The local application runs at http://localhost:3140/login through healthy Docker Compose PostgreSQL/API/worker/Next/nginx. Interface is deliberately generic and usable as requested. Final application source: `8e2d5831843cbaf50afa8baf040d5b0baf07d43f`; previous implementation commit `977b93d` and planning commit `23ef93a` preserved. Subsequent handoff commit updates evidence/docs only. No public deployment, real invitations or purchase commitments.

Demo customer: `customer@demo.procureplan.local`; contractor: `contractor-1@demo.procureplan.local`; supplier: `supplier-1@demo.procureplan.local`; admin/reviewer: `reviewer@demo.procureplan.local`. Shared generated local password remains in ignored `.runtime/demo-credentials.json`, already shared privately with the user. Completed-case accounts/password are separately in `.runtime/completed-demo-credentials.json`. Do not commit either file or reset existing records. Customer chooses assigned workspace after login. Completed-case version 1 is a simulated frozen-date case; live drafts/in-progress cases are preserved.

Final checks: 133 tests passed/no skips (60.05s), all AS-01 through AS-15 with real PostgreSQL; final case includes quantity/specification completion guard. Critical live browser journey: 36 UI actions/four role contexts/9 disclosed API setup operations; zero unexpected JS/console errors. Final generic UI read-only check: 5,833 contrast samples/zero failures, laptop/tablet, tabs/forms/dialogs. Exact whole-inbox unread/paging also verified through live Chromium. Python/npm production dependency audits zero known reported findings; local container non-root/package and bounded log checks pass. External OS CVE catalog is not run.

Measured warm browser p95: list 1.032s/detail 0.751s. 20 eligible suppliers/7 criteria/10 warm API samples: AHP+approval 0.165s and TOPSIS 0.202s p95. ASGI performance includes PostgreSQL/policies/transaction/calculation but excludes browser/proxy/TCP; see detailed artifacts. Independent expected numeric decisions and academic studies pass.

Clean committed checkout in `.runtime/checkout-smoke` verified separate local Compose volumes/ports, migrations, public readiness and four role logins; isolated containers stopped, volumes retained. Live schema `0004_notes`, 30 tables. Restart preserved baseline rows/private files. Private consistent checkpoint `.runtime/backups/release-20261013T215019Z` restored to `procureplan_restore_20261013t215019z_disposable` and `.runtime/restores/<database>`: 30 table counts/six files/replay/access/revocation match. Backup 8.248s, restore 1.083s, verification 6.359s. Initial failures are retained and corrected in BLOCKERS.md. No live data was replaced.

Traceability: 79 source fields/IDs/wording/priorities preserved exactly. 77 software requirements DONE; NFR-01 and NFR-11 VERIFYING. Master gates: 51 DONE; P01-04, P12-02, P12-04, P13-03 VERIFYING; P13-04 BLOCKED. Local software is verified, but full LOCAL_READY/HOSTED_READY is not declared.

Next independent actions:

1. NFR-01: collect actual first-time-user stage/next-action observations, correct demonstrated problems, retain honest evidence.
2. P12-02: resolve pending Docker Scout metadata-egress question and authenticated Docker access before any external catalog scan; automatic approval review rejected the API scan. Offline checks are already complete.
3. P01-04: execute configured CI in an authorized remote repository and retain results; local checks/CI syntax do not count as remote execution.
4. NFR-11/P13-04: obtain named host, explicit deployment/spending authorization, access, secrets/TLS and monitoring/backup destinations. Run staging and actual hosted role/health/security smoke before claiming readiness.

Do not run two integration suites concurrently against one disposable DB; the fixture now also holds a PostgreSQL session advisory lock. Browser live DB stays separate from the resettable test target. Run `python scripts/dev.py smoke`, `build`, `test` and `acceptance` as needed; backup/restore commands are in the operator guide. No unfinished local domain behavior is represented by browser storage, fixed winners or fake API success. Academic/engineering assumptions, first-use understanding, cloud execution and external scan remain honest verification boundaries.
