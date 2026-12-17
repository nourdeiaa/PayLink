# Pattern: Factory

**Module:** Biller Integration · **Owner:** Mariam

## 1. Problem
Someone has to create the right adapter (and the right ElectroCo version) for a biller code. Without a factory, that choice leaks into every caller.

## 2. Code before (illustrative first version)
> This is the naive shape the pattern replaces. **Replace it with your own first version** (the commit before the refactoring) when you finalise this note.

```python
adapter = ElectroCoAdapter(url) if code == "ELECTROCO" else AquaCoAdapter(url) if code == "AQUACO" else ...
```

## 3. AI-assisted code review prompt and answer

<text></text>

**Review record:** Newly generated during the package remediation on 2026-12-16.  
**AI tool/model:** ChatGPT (GPT-6).  
**Module owner for team validation:** Mariam.  
**Important:** This is a new review record, not a claim that this prompt was sent in an earlier historical session.

**Prompt used for this review:**

```text
ROLE: Act as a Python architecture reviewer.
CONTEXT: PayLink selects ElectroCo, AquaCo or TopUpNet adapters through app/modules/billers/factory.py. ElectroCo can select a version-specific adapter through its builder.
TASK: Review the factory registry and explain whether adding a biller is isolated from payment orchestration. Identify any concrete safety or maintainability issue in the current registry.
CONSTRAINTS: Preserve the current Builder callable contract and unknown-biller ValidationFailed behavior. Do not introduce a dependency-injection framework.
OUTPUT: Short review, recommended tests and minimal improvements.
```

**AI answer produced in this review:**

The registry maps normalized biller codes to builder callables and `create()` centralizes adapter selection. This keeps payment orchestration independent of concrete adapters. Retain the one-line registration extension model. Add tests for case-insensitive lookup, unknown codes, builder invocation with the configured timeout, and ElectroCo version selection. Consider rejecting duplicate registrations unless an explicit override is intended, so an accidental registration cannot silently replace an existing integration.

## 4. Critique of the AI answer

Accepted the recommendation to test normalization, unknown codes and version selection. The duplicate-registration concern is a reasonable hardening suggestion, but it is not itself a demonstrated defect: `register()` may intentionally support overrides in tests or configuration. Do not change that behavior without deciding the intended extension contract. The important requirement is that callers outside the biller module do not select concrete adapters.

**Team validation still required:** The module owner must compare this review with the official brief, inspect the relevant tests, and add any correction discovered during execution. The illustrative pre-pattern code in section 2 is not a substitute for the team's actual pre-refactoring source/commit. Retrieve that version from Git history if the brief requires it.

## 5. Final code
* Files: app/modules/billers/factory.py (REGISTRY, create, register), app/modules/billers/electroco.py (version selection)
* Verified by: tests/test_billers.py::test_factory_*, hard case #8 (a new biller registered without touching other modules)

## 6. Why this pattern fits
See the problem above; the pattern keeps the change points small: Someone has to create the right adapter (and the right ElectroCo version) for a biller code.
