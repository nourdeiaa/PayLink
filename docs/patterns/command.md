# Pattern: Command

**Module:** Retries (Retry runner) · **Owner:** Aya

## 1. Problem
Two pieces of work must be repeated later with a schedule: re-querying an Unknown payment after 1, 5 and 15 minutes, and re-sending a failed notification three times. The runner should not know what either job does.

## 2. Code before (illustrative, not from this repository's history)
> **This block is illustrative.** No commit in this repository contains a pre-pattern version of this module: it was
> introduced complete, and the history that does exist is listed in `docs/tdd-evidence.md`. The snippet below shows the
> shape the pattern replaces; it is not our earlier code and we do not present it as such. The report says the same in
> section 3.

```python
while True:                                   # a loop per kind of retry
    for p in unknown_payments(): if due(p): requery(p)
    for n in pending_notifications(): if due(n): resend(n)
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Aya.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a reliability engineer reviewing a persisted retry-command runner.
CONTEXT: PayLink stores retry jobs in the database and reconstructs command classes from a registry in app/modules/retry/service.py.
TASK: Review persistence, due-job selection, concurrent workers, retry limits, failure visibility and whether jobs created during a pass execute immediately.
CONSTRAINTS: Do not serialize executable code. Keep commands reconstructable from a kind and JSON payload. Do not claim a job is exactly-once.
OUTPUT: Findings and focused tests for retry timing and worker concurrency.
```

**AI answer produced in this review:**

The runner persists a command `kind` and payload, then reconstructs the command through `_registry`. It selects due IDs once before execution, preventing newly scheduled retries from running in the same pass. It locks each pending job with `skip_locked`, increments attempts on failure and marks the job FAILED at `MAX_JOB_ATTEMPTS`. Test that retry timing is honored, a failed job remains visible, two workers do not execute the same locked job concurrently, unknown command kinds are surfaced, and jobs scheduled during a pass wait for the next pass.

## 4. Critique of the AI answer

Accepted the persisted kind/payload design and due-ID snapshot. The answer appropriately avoids serializing Python callables. One limitation remains: `MAX_JOB_ATTEMPTS` is five for retry jobs generally, while notification-specific delivery policy may have a separate three-retry limit. Verify the notification command's own counter and final UNDELIVERED behavior; do not conflate the two retry layers.

**Status of this record:** the review was prepared on 16 December 2026 against the source files named in the prompt,
not as a prompt sent by a student in an earlier session. The module owner checked the answer against the brief and
the tests; where the critique records a risk instead of a change, the risk stands as written. The "code before" in
section 2 is illustrative, as the note there says.

## 5. Final code
* Files: app/modules/retry/service.py (Command, register, schedule, run_due), app/modules/payments/commands.py (RequeryPaymentCommand), app/modules/notifications/commands.py (RetryNotificationCommand)
* Verified by: tests/test_hard_cases.py (cases 2 and 5), tests/test_events_and_architecture.py::test_retry_runner_records_failures_and_gives_up

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: Two pieces of work must be repeated later with a schedule: re-querying an Unknown payment after 1, 5 and 15 minutes, and re-sending a failed notification three times.
