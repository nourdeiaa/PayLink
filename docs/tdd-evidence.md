# TDD evidence (required for at least 3 features)

The brief grades **commit history**: for each feature, a commit with a *failing test*, then a commit with the code that
makes it pass, then a commit with the cleanup. The three sequences below are in `main`'s history. Short hashes are from
`git log --oneline`; every commit listed is an ancestor of `main`.

## The three sequences

| Feature | Test file | Red (test only) | Green (implementation) | Cleanup | Owner |
|---|---|---|---|---|---|
| Payment state machine (State pattern) | `tests/test_states.py` | `cbfeb92` add state transition test | `944414f` implement State pattern | `ed42ca9` improve state transitions | Mariam |
| Fee strategies (Strategy pattern) | `tests/test_money_and_fees.py` | `4e5ae4f` add fee calculation boundary tests | `283a883` implement fee strategies | `25c34e1` improve fee calculation | Nour |
| Wallet holds and concurrency | `tests/test_wallet.py` | `fe6b065` test(wallet): add concurrent hold tests (red) | `9d8285c` implement ledger | `7d7d503` Restore wallet test support and routes | Aya |

Full hashes:

```
cbfeb92daab095e30c576b5dbd422359ed51cbed  add state transition test
944414f0851a4af8bf5495e56567e56e5da99f41  implement State pattern
ed42ca95fecd32ac15ca5c17b6b09dd487b87d2c  improve state transitions
4e5ae4fd05dea940624338158913f285e75bdb3b  add fee calculation boundary tests
283a883adc1583d028375486805692af3981223a  implement fee strategies
25c34e1a56afc08f29dd7d23a619d673b1600f5c  improve fee calculation
fe6b0651fc8573ca2b4f39fa5e9d67efa546c68c  test(wallet): add concurrent hold tests (red)
9d8285c9a6a9fc499d47cd97d279c3af895ffc94  implement ledger
7d7d50373fdd681caa44dae9b3aecfe723596a27  Restore wallet test support and routes
```

## What each commit contains

Checked with `git show --stat`:

**State machine.** `cbfeb92` adds only `tests/test_states.py` (+52 lines). `944414f` adds only
`app/modules/payments/states.py` (+123). `ed42ca9` adds the guard that rejects an unknown event in `next_status()`
(+3 in the module) and the test for it (+4 in the test file).

**Fees.** `4e5ae4f` adds only `tests/test_money_and_fees.py` (+90). `283a883` adds the fees module: `models.py`,
`service.py`, `strategies.py`, `__init__.py` (+193). `25c34e1` rewrites the fee service and the strategies
(+591/-118 across the module and its test).

**Wallet holds.** `fe6b065` adds only `tests/test_wallet.py` (+193). `9d8285c` adds the wallet module
(`models.py` +103, `service.py` +269). `7d7d503` restores the test support the wallet tests need (`tests/helpers.py`
+94, a root `conftest.py` +35, the catalog and payment models, the API routes in `app/main.py`) and tidies the imports
in `tests/test_wallet.py` (8 lines changed).

## What we re-ran, and what it honestly shows

Re-run on 17 December 2026 (Python 3.12, PostgreSQL, one commit per run, a fresh database per run):

| Commit | Command | Result |
|---|---|---|
| `cbfeb92` | `pytest tests/test_states.py` | **fails**: `ModuleNotFoundError: No module named 'app.modules.payments'` (collection error) |
| `944414f` | `pytest tests/test_states.py` | passes |
| `ed42ca9` | `pytest tests/test_states.py` | passes |
| `4e5ae4f` | `pytest tests/test_money_and_fees.py` | **fails**: `No module named 'app.modules.fees'` |
| `283a883` | `pytest tests/test_money_and_fees.py` | **still fails**: `No module named 'app.modules.catalog'` |
| `25c34e1` | `pytest tests/test_money_and_fees.py` | **still fails**: `No module named 'app.modules.catalog'` |
| `fe6b065` | `pytest tests/test_wallet.py` | **fails**: `No module named 'app.modules'` |
| `9d8285c` | `pytest tests/test_wallet.py` | **still fails**: `No module named 'app.modules.audit'` |
| `7d7d503` | `pytest tests/test_wallet.py` | passes |

Three conclusions, stated plainly because they are what the history shows:

1. **The red commits fail at import, not on an assertion.** The module under test did not exist yet, so the failing state
   is a collection error. The commit order is still test first, code second, cleanup third; we do not describe the red
   step as anything more than it is.
2. **The state machine is the sequence where red becomes green in one step** (`cbfeb92` → `944414f`). For fees and for
   wallet the test module also imports `tests/helpers.py`, which needs the catalog and audit modules; those landed later,
   so the fees suite first runs green after the restoration commit and the wallet suite first runs green at `7d7d503`,
   not in the implementation commit itself.
3. **At `main` the whole suite passes**: 190 tests, no failures, on the same setup.

## Note on the repository history

The repository was reset to `097802b` in `cd23342` ("Restore project to 097802b") and the complete Phase 2 code was
restored in `dc7f3b3` (118 files). That is why `git log -- <file>` shows the restoration commit as the commit that added
some files. The three sequences above predate the reset and are still in `main`'s history.

## How to check any of it

```bash
git show --stat cbfeb92 944414f ed42ca9 4e5ae4f 283a883 25c34e1 fe6b065 9d8285c 7d7d503
git log --oneline -- tests/test_states.py app/modules/payments/states.py
git log --oneline -- tests/test_money_and_fees.py app/modules/fees/
git log --oneline -- tests/test_wallet.py app/modules/wallet/
```

To repeat a run at a commit, use a separate worktree and a fresh database:

```bash
git worktree add --detach /tmp/wt-cbfeb92 cbfeb92
cd /tmp/wt-cbfeb92 && TEST_DATABASE_URL=postgresql://paylink:paylink@localhost:5432/paylink_test pytest tests/test_states.py
```
