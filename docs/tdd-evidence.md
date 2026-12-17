# TDD evidence (required for at least 3 features)

The brief grades **commit history**: for each feature, a commit with a *failing test*, then a commit with the code that
makes it pass, then a commit with the cleanup. The tests in this repository were written with the code, so you must
reproduce the red/green/refactor sequence in **your own repository history**. Do not describe a sequence that did not happen.

## Suggested features (small and quick)
| Feature | Test file | Red commit | Green commit | Refactor commit |
|---|---|---|---|---|
| Payment state machine | `tests/test_states.py` | `test(payments): state transition matrix (red)` | `feat(payments): State pattern` | `refactor(payments): ...` |
| Fee strategies | `tests/test_money_and_fees.py` | `test(fees): boundaries (red)` | `feat(fees): four strategies` | `refactor(fees): rules from config` |
| Wallet holds and concurrency | `tests/test_wallet.py` | `test(wallet): concurrent holds (red)` | `feat(wallet): hold with row lock` | `refactor(wallet): ...` |

## How to produce honest evidence
1. Start from a branch without the feature's source file (stub the function so the test fails for the right reason).
2. Commit only the test and show it failing: `pytest tests/test_states.py -x` (keep the output).
3. Write the minimum code, commit, show it passing.
4. Clean up (names, duplication), commit again with the tests still green.
5. In the report list the three commit hashes per feature (`git log --oneline -- tests/test_states.py app/modules/payments/states.py`).
