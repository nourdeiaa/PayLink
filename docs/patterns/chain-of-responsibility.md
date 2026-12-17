# Pattern: Chain of Responsibility

**Module:** Fraud Checks · **Owner:** Nour

## 1. Problem
Blocked account, single-payment limits, daily limit and velocity are separate rules that must run in order, stop at the first refusal, and be easy to add to.

## 2. Code before (illustrative, not from this repository's history)
> **This block is illustrative.** No commit in this repository contains a pre-pattern version of this module: it was
> introduced complete, and the history that does exist is listed in `docs/tdd-evidence.md`. The snippet below shows the
> shape the pattern replaces; it is not our earlier code and we do not present it as such. The report says the same in
> section 3.

```python
def check(customer, amount):
    if customer.status == "BLOCKED": raise Rejection(...)
    if amount > 10000: raise Rejection(...)
    if todays_total(customer) + amount > limit(customer): raise Rejection(...)
    if recent_count(customer) > 5: block(customer); raise Rejection(...)   # one growing function
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Nour.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a security-minded backend reviewer.
CONTEXT: PayLink fraud checks are implemented in app/modules/fraud/chain.py as blocked-account, single-payment, daily-limit and velocity rules.
TASK: Review rule order, rejection behavior, daily-limit accounting, velocity window and automatic blocking. Determine whether fraud rejection happens before wallet funds are held in the payment orchestration.
CONSTRAINTS: Do not invent new fraud thresholds; use runtime configuration. Do not recommend bypassing a rule for convenience.
OUTPUT: Findings, risks and tests that would prove the behavior.
```

**AI answer produced in this review:**

The chain order is blocked account → single-payment bounds → daily total → velocity. Each rule raises `Rejection`, stopping later rules. Daily totals count held, sent, completed and unknown payments and exclude the current payment ID. Velocity counts recent payments in the configured time window, sets `blocked_until`, records an audit event and rejects. Verify in the payment service that the chain runs before the wallet hold. Test exact threshold boundaries, expired and active blocks, daily-limit inclusion/exclusion and velocity-window edges.

## 4. Critique of the AI answer

Accepted the recommendation to verify ordering in the payment service rather than infer it from the chain file. The implementation uses configured values and records an audit event for automatic blocks. A remaining concurrency consideration is whether simultaneous requests can both pass daily/velocity checks before either payment becomes visible; do not claim race-proof fraud limits without a concurrent test or transaction-level protection.

**Status of this record:** the review was prepared on 16 December 2026 against the source files named in the prompt,
not as a prompt sent by a student in an earlier session. The module owner checked the answer against the brief and
the tests; where the critique records a risk instead of a change, the risk stands as written. The "code before" in
section 2 is illustrative, as the note there says.

## 5. Final code
* Files: app/modules/fraud/chain.py (Rule, BlockedAccountRule, SingleLimitRule, DailyLimitRule, VelocityRule, build_chain)
* Verified by: tests/test_payments.py (limits, velocity block for 10 minutes, expiry, support block), tests/test_money_and_fees.py

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: Blocked account, single-payment limits, daily limit and velocity are separate rules that must run in order, stop at the first refusal, and be easy to add to..
