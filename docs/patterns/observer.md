# Pattern: Observer

**Module:** Notifications · **Owner:** Nour

## 1. Problem
A customer must be told when a payment completes or fails, but a dead SMS provider must never fail or slow a payment, and Payment Processing must not depend on Notifications.

## 2. Code before (illustrative first version)
> This is the naive shape the pattern replaces. **Replace it with your own first version** (the commit before the refactoring) when you finalise this note.

```python
def complete(payment):
    ...
    sms_provider.send(customer.phone, "paid")     # payment fails if the SMS gateway is down
    push_provider.send(customer.phone, "paid")
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Nour.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a distributed-systems reviewer.
CONTEXT: PayLink publishes events through app/modules/events/service.py. Notifications and reconciliation subscribe to events. The outbox is stored in the database and can be dispatched inline or by a worker.
TASK: Review transactionality, subscriber failure behavior, retry semantics and duplicate delivery. Explain what must be true of subscribers.
CONSTRAINTS: Assume delivery is at-least-once, not exactly-once. A notification provider failure must not reverse a completed payment. Do not claim exactly-once delivery.
OUTPUT: Findings, failure scenarios and tests.
```

**AI answer produced in this review:**

`publish()` adds an outbox row to the caller's transaction. `dispatch_pending()` locks a bounded batch, invokes subscribers inside nested transactions, and marks an event processed only when every subscriber succeeds. Failed events remain pending for a later pass, so delivery is at-least-once. Every subscriber must therefore be idempotent. Test a handler failure, a successful later retry, worker restart with pending events, and duplicate event delivery. Keep payment completion independent of notification gateway availability.

## 4. Critique of the AI answer

Accepted the at-least-once description and idempotent-subscriber requirement. The answer correctly avoids claiming exactly-once processing. A key review point is transaction/session behavior when one subscriber succeeds and a later subscriber fails: nested savepoints and subscriber idempotency must be tested together so successful side effects are not duplicated or lost on retry.

**Team validation still required:** The module owner must compare this review with the official brief, inspect the relevant tests, and add any correction discovered during execution. The illustrative pre-pattern code in section 2 is not a substitute for the team's actual pre-refactoring source/commit. Retrieve that version from Git history if the brief requires it.

## 5. Final code
* Files: app/modules/events/service.py (subscribe, publish, dispatch_pending), app/modules/notifications/handlers.py (observers), app/bootstrap.py (wiring)
* Delivery guarantee: at-least-once. An event is acknowledged only after all subscribers succeed; on a failure it remains pending for a later worker pass. Subscribers must be idempotent because already-successful handlers can run again.

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: A customer must be told when a payment completes or fails, but a dead SMS provider must never fail or slow a payment, and Payment Processing must not depend on Notifications..
