# Phase 2 AI prompt templates (not historical prompt-log entries)

These are reusable prompts to help the team review and improve the supplied Phase 2 baseline.
They are **templates only**. Do not copy them into `docs/prompt-log.md` as completed interactions.
After using one, record the exact prompt actually sent, the model/tool, date, real answer summary,
your critique, the code/test change, and whether you accepted, fixed, or rejected the answer.

## 1. Event outbox reliability and retry

**ROLE:** Act as a senior Python engineer reviewing a transactional outbox.

**CONTEXT:** PayLink stores domain events in PostgreSQL and dispatches them to subscribers from a worker.
The implementation is in `app/modules/events/service.py`; event records are in
`app/modules/events/models.py`; tests are in `tests/test_events_and_architecture.py`.

**TASK:** Review failure handling, locking, transaction boundaries, retry behavior, and delivery guarantees.
Propose the smallest safe change that ensures an event is not acknowledged when any subscriber fails.

**CONSTRAINTS:**
- Keep payment processing independent of notification/reconciliation availability.
- Preserve `SELECT ... FOR UPDATE SKIP LOCKED`.
- Do not retry a failed row repeatedly in a tight loop during one worker pass.
- Explain at-least-once delivery and the idempotency requirement for subscribers.
- Do not claim exactly-once delivery.
- Do not add a broker or unrelated infrastructure.

**OUTPUT:** A concise defect analysis, a minimal patch, and tests for failure followed by recovery,
including proof that successful subscribers do not create duplicate effects.

## 2. Payment lifecycle and illegal transitions

**ROLE:** Act as a test-driven-development reviewer for a payment state machine.

**CONTEXT:** PayLink uses `app/modules/payments/states.py` and `tests/test_states.py`.
Payment states and allowed transitions are defined by the project requirements.

**TASK:** Derive a complete state/event transition matrix from the existing requirements and compare it
with the implementation and tests.

**CONSTRAINTS:**
- Use only states and transitions supported by the requirements and repository.
- Do not invent a transition to make a test pass.
- Unknown payments must not be refunded until a biller/reconciliation result confirms failure.
- Separate the failing test, minimal implementation, and refactor steps; do not fabricate Git history.

**OUTPUT:** Missing/illegal transition list, parameterized tests, and a red/green/refactor checklist.

## 3. Wallet ledger and concurrency

**ROLE:** Act as a database correctness reviewer.

**CONTEXT:** PayLink derives wallet balances from ledger entries and uses row locks for holds.
Relevant files: `app/modules/wallet/service.py`, `app/modules/wallet/models.py`,
`tests/test_wallet.py`, and the initial migration.

**TASK:** Review hold, capture, release, and concurrent-payment behavior for double spending.

**CONSTRAINTS:**
- Use `Decimal` and database NUMERIC types; never float for money.
- Keep the ledger as the source of truth.
- Explain transaction and row-lock boundaries.
- Include tests with independent database sessions, not only sequential mocks.
- Do not claim concurrency is proven unless the tests actually run against PostgreSQL.

**OUTPUT:** Risks, targeted tests, minimal code changes, and the exact commands/evidence the team should capture.

## 4. ElectroCo v2 adapter isolation

**ROLE:** Act as a senior integration engineer.

**CONTEXT:** ElectroCo v1 and v2 are implemented under `app/modules/billers/`.
The v2 protocol changes field names, amount units, and request signing.

**TASK:** Verify that the v2 changes remain isolated to the biller adapter, version selector,
configuration, and mock server.

**CONSTRAINTS:**
- Normalize external amounts to `Decimal` EGP at the adapter boundary.
- Verify HMAC signatures using the configured secret and compare digests safely.
- Preserve the common biller interface and existing payment lifecycle.
- Do not modify payment, wallet, fee, or API business logic to accommodate a provider protocol.
- Do not invent a successful diff; report the actual `git diff --stat` output only.

**OUTPUT:** Boundary review, protocol test cases, and a change-isolation checklist.

## 5. Deployment, rollback, and load evidence

**ROLE:** Act as a DevOps and performance test reviewer.

**CONTEXT:** PayLink uses Docker Compose, GitHub Actions, `scripts/deploy.sh`,
`scripts/rollback.sh`, and `tools/loadtest.py`.

**TASK:** Review whether CI, deployment, rollback, smoke testing, and the 100 payments/second
target are actually demonstrated.

**CONSTRAINTS:**
- Distinguish configured workflow steps from successfully executed pipeline evidence.
- Do not invent runner URLs, screenshots, test counts, coverage, throughput, or rollback results.
- Record machine CPU/RAM, command, duration, throughput, error count, and output artifact.
- A rollback claim requires a rehearsed failure and observed restoration of the previous version.

**OUTPUT:** Gaps, reproducible commands, evidence checklist, and report wording that clearly labels
unmeasured or unverified items.

## Recording an actual interaction

Use this structure in `docs/prompt-log.md` only after a real interaction:

| Date | Author | Stage | Tool/model | Exact prompt sent | Answer summary | Critique and resulting change | Verdict |
|---|---|---|---|---|---|---|---|
| YYYY-MM-DD | Student | Code/Test/DevOps | Actual tool and model | Paste exact prompt | Summarize actual answer | State what was verified and changed | Accepted / Fixed / Rejected |
