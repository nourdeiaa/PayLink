# Pattern: State

**Module:** Payment Processing · **Owner:** Mariam

## 1. Problem
A payment may only move through the life cycle of brief section 2.5. With `if status == ...` chains spread over the code, illegal moves (for example refunding an Unknown payment) are easy to write by accident.

## 2. Code before (illustrative, not from this repository's history)
> **This block is illustrative.** No commit in this repository contains a pre-pattern version of this module: it was
> introduced complete, and the history that does exist is listed in `docs/tdd-evidence.md`. The snippet below shows the
> shape the pattern replaces; it is not our earlier code and we do not present it as such. The report says the same in
> section 3.

```python
def handle(payment, event):
    if event == "confirmed" and payment.status in ("SENT_TO_BILLER", "UNKNOWN"):
        payment.status = "COMPLETED"
    elif event == "released" and payment.status in ("FAILED", "UNKNOWN"):   # bug: Unknown refunded
        payment.status = "REFUNDED"
    # ... one more branch for every rule, scattered over several files
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Mariam.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a senior Python reviewer reviewing a State-pattern implementation for a wallet/payment system.
CONTEXT: PayLink has payment states INITIATED, FUNDS_HELD, SENT_TO_BILLER, UNKNOWN, FAILED, COMPLETED, REJECTED and REFUNDED. The implementation is in app/modules/payments/states.py and tests/test_states.py.
TASK: Review the actual state classes and transition function. Identify whether illegal transitions are rejected, final states are immutable, and UNKNOWN is handled safely. Recommend only changes supported by the code and requirements.
CONSTRAINTS: Do not invent transitions or silently refund UNKNOWN payments. Do not replace the pattern with a large framework. Use the existing InvalidTransition behavior.
OUTPUT: Findings, recommended tests, and a concise code-level answer.
```

**AI answer produced in this review:**

The state classes centralize transitions and `next_status()` dispatches an event to the current state. `Unknown` may become `Completed` after confirmation or `Failed` after a refusal; it has no automatic `released()` transition. `Completed`, `Rejected` and `Refunded` are final. Keep the explicit state objects and add/retain tests for every allowed transition, invalid event, and final-state mutation attempt. Do not add an automatic UNKNOWN-to-REFUNDED transition; reconciliation or a confirmed biller result must resolve uncertainty.

## 4. Critique of the AI answer

Accepted the recommendation to keep explicit state objects and protect UNKNOWN from automatic refund. The answer was appropriately scoped and matched the current implementation. The team must still compare every transition against the official state table and retain a test for each transition; a code review alone does not prove the complete matrix.

**Status of this record:** the review was prepared on 16 December 2026 against the source files named in the prompt,
not as a prompt sent by a student in an earlier session. The module owner checked the answer against the brief and
the tests; where the critique records a risk instead of a change, the risk stands as written. The "code before" in
section 2 is illustrative, as the note there says.

## 5. Final code
* Files: app/modules/payments/states.py (classes), app/modules/payments/service.py::transition (the only place status changes)
* Verified by: tests/test_states.py (61 cases: every state x event pair; exactly 9 legal transitions; final states accept nothing; Unknown has no `released` event)

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: A payment may only move through the life cycle of brief section 2.5.
