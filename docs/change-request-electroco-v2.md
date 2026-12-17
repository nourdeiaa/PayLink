# Change request: ElectroCo API v2

ElectroCo announced a new API version: field names change, amounts move from pounds to piasters, and every request
must be signed. The architecture must absorb this by changing **only the ElectroCo integration**.

## What v2 changes (implemented)

| Aspect | v1 | v2 |
|---|---|---|
| Endpoints | `/v1/inquiry`, `/v1/pay` | `/v2/bills/lookup`, `/v2/payments` |
| Fields | `meter_number`, `reference`, `amount` ("350.00") | `meterNo`, `paymentRef`, `amountPiasters` (35000) |
| Result | `status: paid/refused` | `result: PAID/REFUSED`, `errorCode`, `errorMessage` |
| Security | none | `X-Signature` = HMAC-SHA256 of the raw body with a shared secret |

## Files changed

| File | Change | Why it is allowed to change |
|---|---|---|
| `app/modules/billers/electroco_v2.py` | **new**: the v2 adapter (piasters conversion, signing) | the ElectroCo integration |
| `app/modules/billers/electroco.py` | **new**: picks the v1 or v2 adapter from `ELECTROCO_API_VERSION` | the ElectroCo integration |
| `app/modules/billers/factory.py` | one line: `"ELECTROCO": electroco.build` (was the v1 adapter) | the integration registry |
| `app/config.py` | two settings: `electroco_api_version`, `electroco_secret` | configuration |
| `docker-compose.yml` | environment variables for version and secret | configuration |
| `mock_billers/electroco/main.py` | `/v2` routes with signature check | the mock of the biller |
| `tests/test_billers.py` | v1/v2 tests | tests |

## Proof 1: the measured size of the change

There is no commit in this repository that contains the v1-only integration, so no commit range can isolate the v2
change. `git log --oneline -- app/modules/billers/electroco_v2.py` returns a single commit, `dc7f3b3`, which restored
the complete Phase 2 code; the v2 work was not committed separately. We do not claim a history that does not exist.

What we did instead: the v1-only state is kept on the branch `evidence/electroco-v1-only` (an evidence branch, **not**
part of `main` and not in the submitted history chain). It is the submission code with the ElectroCo v2 pieces removed.
The diff between it and the submission commit `7058ff9` is therefore the exact size of the v2 change, and anyone can
reproduce it:

```bash
git diff --stat evidence/electroco-v1-only..7058ff9
```

In a fresh clone, fetch the branch first: `git fetch origin evidence/electroco-v1-only:evidence/electroco-v1-only`. It is on
the remote, not in `main`'s history.

The comparison commit is `7058ff9`, not the tip of `main`: its code is identical to the audited `5ddf0a5`, and the commits
after it change documentation only, so `..main` would list the documentation files as well (12 files instead of 7).

Real output:

```
 app/config.py                       |  8 +++++
 app/modules/billers/electroco.py    | 11 +++++++
 app/modules/billers/electroco_v2.py | 65 +++++++++++++++++++++++++++++++++++++
 app/modules/billers/factory.py      |  4 +--
 docker-compose.yml                  |  3 ++
 mock_billers/electroco/main.py      | 48 ++++++++++++++++++++++++++-
 tests/test_billers.py               | 29 ++++++++++++++++-
 7 files changed, 164 insertions(+), 4 deletions(-)
```

Seven files: the v2 adapter, the version selector, one line of the registry, two settings, the compose environment,
the mock server and the tests. `factory.py` shows `4 +--`: one import line and the registry line.

## Proof 2: the rest of the system does not depend on v2

The same branch was run against the full test suite on 17 December 2026, with PostgreSQL and Python 3.12:

```
$ cd <v1-only worktree> && pytest -q
........................................................................ [ 38%]
........................................................................ [ 77%]
.........................................                                [100%]
```

185 test cases ran (72 + 72 + 41) and none failed, against 190 on `main`, because the five v2-only test cases (piasters conversion, HMAC signature, the wrong-secret
refusal, the factory version selection, and the second parameter of the v1/v2 payment test) do not exist there. Every
other test passes with v2 removed, so no module outside the integration depends on it.

Two automated tests in `main` state the same rule directly:

* `test_electroco_payments_work_with_either_api_version` runs the same inquiry and payment through v1 and v2 against the
  same unchanged modules.
* `test_only_the_billers_module_knows_biller_specific_code` fails if any module outside `billers/` mentions an adapter.

## Proof 3: what did not change

`wallet`, `catalog`, `payments`, `fees`, `fraud`, `notifications`, `reconciliation`, `support`, `reports`, `audit`,
`events`, `retry`, `app/api`, the migrations and the database schema contain no v2 code: the seven files listed above are
the whole diff, and the suite is green without them.

## Switching back

Set `ELECTROCO_API_VERSION=v1` and restart; nothing else changes. The default in `app/config.py` is `v2`, and
`docker-compose.yml` sets `v2` for the deployed stack.
