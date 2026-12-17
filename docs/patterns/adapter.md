# Pattern: Adapter

**Module:** Biller Integration · **Owner:** Mariam

## 1. Problem
ElectroCo speaks REST/JSON (and later a signed v2 in piasters), AquaCo speaks XML with its own error codes, TopUpNet answers asynchronously. Payment Processing must not know any of that.

## 2. Code before (illustrative first version)
> This is the naive shape the pattern replaces. **Replace it with your own first version** (the commit before the refactoring) when you finalise this note.

```python
# inside the payment service
if biller.code == "ELECTROCO":
    r = httpx.post(ELECTRO_URL + "/v1/pay", json={...})
elif biller.code == "AQUACO":
    r = httpx.post(AQUA_URL + "/pay", content=f"<PayRequest>...")
    ...  # every new biller or API version edits the payment service
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Mariam.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a senior integration engineer.
CONTEXT: PayLink integrates ElectroCo REST/JSON, AquaCo XML and TopUpNet asynchronous callbacks. Review app/modules/billers/base.py and the concrete adapters.
TASK: Check whether the common adapter interface isolates protocol details and, most importantly, distinguishes a request that definitely did not reach a biller from a request that may have been processed but timed out.
CONSTRAINTS: Money must remain Decimal. A timeout must not be treated as a confirmed failure. Do not rewrite working protocol adapters or invent biller behavior.
OUTPUT: Code-grounded findings, a recommended error mapping, and regression-test cases.
```

**AI answer produced in this review:**

Keep `BillerAdapter` as the boundary. Its common `inquire`, `pay` and `query_status` methods should expose normalized `BillInfo`/`BillerResult` values. A connection failure before sending can map to REFUSED; a read timeout, reset or unreadable response must map to TIMEOUT/UNKNOWN because the biller may have processed the request. Keep protocol parsing and v2 piaster/HMAC logic inside the relevant adapter. Test connect failure, read timeout, malformed response and successful protocol translation for each biller.

## 4. Critique of the AI answer

Accepted the central distinction between definitely-not-sent and possibly-processed requests; this protects wallet funds from being released prematurely. The current base adapter maps connect errors to REFUSED and transport/read errors to TIMEOUT. One caution: its broad `except Exception` conversion can hide programming defects as TIMEOUT. Keep the safety behavior for external responses, but ensure exceptions are logged and covered by monitoring/tests rather than silently ignored.

**Team validation still required:** The module owner must compare this review with the official brief, inspect the relevant tests, and add any correction discovered during execution. The illustrative pre-pattern code in section 2 is not a substitute for the team's actual pre-refactoring source/commit. Retrieve that version from Git history if the brief requires it.

## 5. Final code
* Files: app/modules/billers/base.py (interface), electroco_v1.py, electroco_v2.py, aquaco.py, topupnet.py
* Verified by: tests/test_billers.py (protocol details, error-code mapping, timeouts, unreachable biller, v1 and v2), hard cases #2, #3, #6

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: ElectroCo speaks REST/JSON (and later a signed v2 in piasters), AquaCo speaks XML with its own error codes, TopUpNet answers asynchronously.
