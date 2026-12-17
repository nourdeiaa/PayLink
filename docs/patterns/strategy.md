# Pattern: Strategy

**Module:** Fees and Commissions · **Owner:** Nour

## 1. Problem
Four fee rules (fixed, percentage with minimum, tiered, promotion) must be configurable and extensible without editing the payment flow.

## 2. Code before (illustrative first version)
> This is the naive shape the pattern replaces. **Replace it with your own first version** (the commit before the refactoring) when you finalise this note.

```python
def fee(service, amount):
    if service.category in ("ELECTRICITY", "WATER"): return Decimal("2.50")
    if service.category == "MOBILE": return max(amount * Decimal("0.015"), Decimal("1"))
    if service.category == "INTERNET": return Decimal("2") if amount <= 200 else Decimal("4")
    # numbers hard-coded, promotion not possible, every new rule edits this function
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Nour.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a financial-software code reviewer.
CONTEXT: PayLink calculates fixed, percentage-with-minimum and tiered fees using app/modules/fees/strategies.py; promotions are also part of the fee requirements.
TASK: Review the strategy classes for exact monetary arithmetic, rounding, threshold boundaries and separation from payment orchestration. Check how promotion rules are selected by the surrounding fee service.
CONSTRAINTS: Use Decimal and the project's money() helper. Never use float for currency. Do not assume promotion behavior without inspecting the service.
OUTPUT: Findings and a focused boundary-test plan.
```

**AI answer produced in this review:**

The strategy classes use Decimal and normalize monetary values through `money()`. `TieredFee` applies the low fee at the threshold and the high fee only above it. `PercentFee` applies the configured minimum after percentage calculation. `NoFee` represents a zero-fee promotion, but `strategy_for()` currently selects FIXED, PERCENT and TIERED; therefore promotion selection must be verified in the surrounding fee service rather than assumed to be handled by this factory. Add tests immediately below, at and above tier thresholds, for percentage minimums and promotion start/end boundaries.

## 4. Critique of the AI answer

Accepted the Decimal and boundary-test recommendations. The answer correctly avoided claiming that `NoFee` is selected by `strategy_for()`; that selection must be checked in the fee service. Do not add a PROMOTION branch to `strategy_for()` until the actual rule model and service contract are confirmed. The main risk is a mismatch between promotion configuration and the strategy-selection path.

**Team validation still required:** The module owner must compare this review with the official brief, inspect the relevant tests, and add any correction discovered during execution. The illustrative pre-pattern code in section 2 is not a substitute for the team's actual pre-refactoring source/commit. Retrieve that version from Git history if the brief requires it.

## 5. Final code
* Files: app/modules/fees/strategies.py (FixedFee, PercentFee, TieredFee, NoFee, strategy_for), app/modules/fees/service.py::calculate
* Verified by: tests/test_money_and_fees.py (boundary tests: 200 vs 200.01, minimum fee, rounding half up, promotion window)

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: Four fee rules (fixed, percentage with minimum, tiered, promotion) must be configurable and extensible without editing the payment flow..
