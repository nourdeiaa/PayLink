# Phase 2 package review notes

> **Status, 17 December 2026.** These notes describe the package as it was reviewed from a source archive without Git
> history. That gap is now closed for most items: the repository has the real history and the hashes are in
> `docs/tdd-evidence.md`, every `[TEAM TO FILL]` in `docs/report/report.md` is filled and the PDF is rebuilt (5 pages), the
> Phase 2 prompt log has 11 entries, the ElectroCo v2 size is measured, the green pipeline run is linked in the report, and
> the local deployment and automatic rollback were rehearsed on a team laptop (`docs/deploy-rehearsal.md`). Still open: the
> 8-minute demo video.

## Changes made in this corrected package

1. **Event outbox reliability:** `dispatch_pending()` now acknowledges an event only after all registered subscribers succeed. If any subscriber fails, its error and attempt count are stored and the event remains pending for a later worker pass.
2. **Bounded retry pass:** a worker pass selects one bounded batch, so a failing event is not retried continuously in the same call.
3. **At-least-once delivery documented:** successful subscribers can see an event again when another subscriber fails. Subscribers therefore must be idempotent. The notification handler already checks for an existing notification; reconciliation skips files already marked processed.
4. **Regression test:** the event test now verifies that payment completion is unaffected, a failed event remains pending, and a later successful worker pass completes it without duplicate notifications.
5. **AI prompt support:** added five reusable Phase 2 prompt templates for event reliability, payment-state TDD, wallet concurrency, ElectroCo v2 isolation, and deployment/performance evidence. They are clearly labeled templates, not fabricated historical interactions.
6. **Report refreshed:** rebuilt `docs/report/PayLink_Phase2_Report.pdf` from the current Markdown after updating the outbox delivery description. The duplicate outer copy of the same PDF was removed from the package.
7. **Phase 1 cross-check:** the Phase 2 requirements document matches the requirements document in the supplied Phase 1 archive byte-for-byte. The Phase 1 prompt log is retained in the Phase 2 prompt log.

## Verification performed in this packaging environment

- Python bytecode compilation of `app/` and `tests/`: **passed**.
- Report generation: **passed**, producing a 4-page PDF (within the 15-page limit).
- Automated pytest execution: **blocked before collection** because the runtime does not have the PostgreSQL driver `psycopg` and no PostgreSQL test service is available.
- Ruff lint: **not run** because Ruff is not installed in this runtime.
- No Git repository or commit history was included in the supplied ZIP. Do not treat proposed TDD sequences, Git tags, hashes, deployment screenshots, pipeline runs, or load-test results as verified evidence.

## Team actions still required before submission

- Install project dependencies and run the complete PostgreSQL-backed test suite: `pip install -r requirements-dev.txt`, start PostgreSQL, then `pytest --cov` and `ruff check .`.
- Run the deployment, rollback rehearsal, and `python tools/loadtest.py --rate 100 --seconds 60` on the team's target environment; retain the actual output.
- Complete every `[TEAM TO FILL: ...]` item in `docs/report/report.md`, including the actual repository URL/tag, TDD commit hashes, green pipeline and rollback evidence, ElectroCo v2 diff, load-test result, and AI prompt-log totals/real critiques.
- Record only AI prompts that were actually sent and reviewed. The new prompt-template file is not a substitute for the required interaction log.
- Create genuine red/green/refactor commits in the team's Git repository; no history can be reconstructed from the supplied archives.


## Post-audit corrections applied to the Phase 2 package

- Added optional `customers.email` support to registration and customer responses.
- Added Alembic migration `0002_customer_email` (down-revision `0001`) with a nullable unique email column.
- Added the EMAIL notification provider/channel. Customers with an email address receive SMS, EMAIL and PUSH; customers without an email address continue to receive SMS and PUSH.
- Added automated coverage for email delivery and for email-provider failure/retry to `UNDELIVERED`.
- Updated README and API documentation to describe optional email notifications.
- Changed CI push triggers to include all branch pushes; the deploy job remains restricted to pushes on `main`.
- Corrected the documented REST route count to 36 route handlers in `app/api/routes.py`.
- Added pattern-specific critique checklists and a Phase 2 prompt-log capture table. These are preparation aids, not fabricated historical AI evidence.

## Still cannot be completed from a source ZIP alone

The source archive has no `.git` history, no access to the team's GitHub runner, no team-machine performance environment, and no actual recorded demo. Therefore genuine TDD commit hashes, ElectroCo v2 diff output, green workflow/deployment evidence, rollback evidence, actual load-test results and the demo video must still be produced by the team. The prompt log and pattern notes must use actual AI interactions and actual pre-refactoring code. Do not invent these records.
