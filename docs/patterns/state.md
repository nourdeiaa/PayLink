# Pattern: State

**Module:** Payment Processing · **Owner:** Mariam

## 1. Problem
A payment may only move through the life cycle of brief section 2.5. With `if status == ...` chains spread over the code, illegal moves (for example refunding an Unknown payment) are easy to write by accident.

## 2. Code before (illustrative first version)
> This is the naive shape the pattern replaces. **Replace it with your own first version** (the commit before the refactoring) when you finalise this note.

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

**Team validation still required:** The module owner must compare this review with the official brief, inspect the relevant tests, and add any correction discovered during execution. The illustrative pre-pattern code in section 2 is not a substitute for the team's actual pre-refactoring source/commit. Retrieve that version from Git history if the brief requires it.

## 5. Final code
* Files: app/modules/payments/states.py (classes), app/modules/payments/service.py::transition (the only place status changes)
* Verified by: tests/test_states.py (61 cases: every state x event pair; exactly 9 legal transitions; final states accept nothing; Unknown has no `released` event)

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: A payment may only move through the life cycle of brief section 2.5.
