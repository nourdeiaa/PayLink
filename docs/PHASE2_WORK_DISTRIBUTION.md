# Phase 2: work distribution, files and step-by-step plan

Deadline: **Friday 18 December** (each day late costs 10 %). Roles rotate between phases, so:

| Student | Phase 1 role | **Phase 2 role** |
|---|---|---|
| **Mariam** | Requirements lead | **Architecture lead**: payment core, billers, events, ADRs, ElectroCo v2 |
| **Aya** | Design lead | **Quality and DevOps lead**: wallet, catalog, mocks, database, pipeline, deployment |
| **Nour** | DevOps lead | **Product lead**: fees, fraud, notifications, reconciliation, support, reports, final report and demo |

> **About the code in this repository.** It is a complete, tested baseline (188 tests, 95 % coverage, verified end to end
> against a live stack in the sandbox). The brief grades your **commit history, prompt log and live discussion**, and says
> "you must understand every line you commit". So the plan below has each of you (1) read and run your own modules,
> (2) commit them in reviewed slices through pull requests, (3) write the parts only you can write: real prompts,
> critiques, TDD commit history, measured numbers. Never claim an AI interaction or a red/green sequence that did not happen.

## 1. Ownership table

| | Mariam | Aya | Nour |
|---|---|---|---|
| **Modules** | `payments`, `billers`, `events` | `wallet`, `catalog`, `retry` | `fees`, `fraud`, `notifications`, `reconciliation`, `support`, `reports`, `audit`, `config` |
| **Patterns** | State, Adapter, Factory | Command | Strategy, Chain of Responsibility, Observer |
| **Source files** | `app/modules/payments/*`, `app/modules/billers/*`, `app/modules/events/*`, `app/bootstrap.py`, `app/worker.py` | `app/modules/wallet/*`, `app/modules/catalog/*`, `app/modules/retry/*`, `app/db.py`, `app/models.py`, `app/core/*`, `migrations/*` | `app/modules/fees/*`, `fraud/*`, `notifications/*`, `reconciliation/*`, `support/*`, `reports/*`, `audit/*`, `config/*`, `app/seed.py` |
| **API (`app/api/routes.py` sections)** | Payment Processing, Callbacks (5) | Accounts and Wallet, Biller Catalog (14) | Fees, Config, Support, Refunds, Notifications, Reconciliation, Reports, Jobs (17; plus `/` and `/health`) |
| **Infrastructure** | | `mock_billers/*`, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `scripts/*`, `tools/loadtest.py`, `tools/smoke.py`, `.dockerignore`, `pyproject.toml` | `README.md`, `docs/report/*`, `tools/generate_*.py` |
| **Tests** | `test_states.py`, `test_billers.py`, hard cases 1, 2, 3, 6, event tests in `test_events_and_architecture.py` | `conftest.py`, `helpers.py`, `test_wallet.py`, hard cases 4, 8, migration test | `test_money_and_fees.py`, `test_payments.py` (fraud and fees), `test_reconciliation.py`, `test_support_and_reports.py`, hard cases 5, 7, `test_api_contract.py` |
| **Docs** | `docs/adr/*`, `docs/quality-analysis.md`, `docs/change-request-electroco-v2.md`, `docs/design/architecture-component.puml`, `pay-bill-sequence-v2.puml`, patterns State/Adapter/Factory | `docs/deployment-comparison.md`, `docs/tdd-evidence.md` (wallet), `docs/design/database-er-phase2.puml`, pattern Command | `docs/report/*`, `docs/hard-cases.md`, `docs/api.md`, `docs/design/reconciliation-sequence.puml`, patterns Strategy/Chain/Observer, `docs/prompt-log.md` coordination |
| **Brief items** | 3 (patterns), 4 (ADRs, quality analysis, event evolution), 5 (change request) | 1 (system infra), 2 (coverage, hard cases), 6 (pipeline, deployment, rollback), 7 (deployment comparison) | 1 (modules), 3 (patterns), 8 (report), 9 (demo video), 10 (README, prompt log) |

Everyone also: reviews another student's pull requests (**Mariam reviews Aya, Aya reviews Nour, Nour reviews Mariam**),
adds at least 2 real prompt-log entries, and prepares to explain **all** modules at the individual discussion.

## 2. Step by step: Mariam (Architecture lead)

1. **Read and run** `app/modules/payments/service.py` top to bottom. Explain to yourself: why the wallet is locked first, why
   every step commits before the biller call, what `apply_result_no_commit` guarantees (row lock on the payment).
2. **State pattern:** `states.py`, `tests/test_states.py`. Do the red/green/refactor commits for TDD evidence #1.
3. **Adapters and factory:** `billers/base.py` (error translation: unreachable means *not sent*, timeout means *unknown*),
   `electroco_v1.py`, `aquaco.py` (XML via `defusedxml`), `topupnet.py`, `factory.py`.
4. **Hard cases 1, 2, 3, 6:** run `pytest tests/test_hard_cases.py -k "case1 or case2 or case3 or case6"` and read each test.
5. **Event bus (ADR-002):** `events/service.py` (outbox, `SKIP LOCKED`, per-subscriber savepoints), `app/worker.py`.
6. **ADRs and quality analysis:** review `docs/adr/*` and `docs/quality-analysis.md`; change the text where you disagree; run the load
   test with Aya and replace the sandbox numbers with the team's real numbers.
7. **ElectroCo v2 change request:** make two commits in your repository: first the v1-only adapter (tag `before-electroco-v2`), then v2.
   Paste `git diff --stat before-electroco-v2..HEAD` into the report (see `docs/change-request-electroco-v2.md`).
8. **Pattern notes** State, Adapter, Factory: fill sections 2, 3, 4 with your real first version, real prompt, real critique.
9. **Commit slices** (one PR each, reviewed by Aya): see section 6.

## 3. Step by step: Aya (Quality and DevOps lead)

1. **Foundation first (everyone waits for this):** `app/core/*`, `app/config.py`, `app/db.py`, `app/models.py`, `migrations/`
   (`alembic upgrade head` must create the 23 tables). Merge as G0.
2. **Wallet and ledger:** `wallet/service.py`. Key ideas to be able to explain: balance = SUM of ledger entries per bucket;
   `hold` moves AVAILABLE to HELD; `lock_wallet` takes a row lock so concurrent payments queue; every entry writes an audit row.
   Do the TDD sequence for holds (`test_concurrent_holds_never_make_the_balance_negative`).
3. **Catalog:** `catalog/service.py` (add, edit, disable, required fields).
4. **Mock billers:** `mock_billers/*` each with a `/admin/behavior` endpoint. Start them: `docker compose up electroco aquaco topupnet`.
5. **Retry runner (Command pattern):** `retry/service.py`. Note the design decision: `run_due` selects due jobs once, so a job scheduled during a run waits for the next run.
6. **Test infrastructure:** `tests/conftest.py` (real Postgres, mocks and the API as real servers), `helpers.py`.
7. **Pipeline:** `.github/workflows/ci.yml` (lint, tests with Postgres service, coverage gate 70 %, image build, smoke test, deploy on `main`).
   Set up the **self-hosted runner** (GitHub: Settings, Actions, Runners) on the machine that will deploy.
8. **Deployment and rollback:** `scripts/deploy.sh`, `scripts/rollback.sh`. Rehearse a failed deploy: break the app, run the script, confirm the automatic rollback.
9. **Load test (NFR-2):** `python tools/loadtest.py --rate 100 --seconds 60` on a machine with 4 or more cores, ideally with the load generator
   on a different machine. Keep `loadtest-result.json`. Record the **real** number even if it misses the target, and state what limited it.
10. **Docs:** `docs/deployment-comparison.md` (check prices), pattern Command note, TDD evidence for the wallet.

## 4. Step by step: Nour (Product lead)

1. **Fees (Strategy):** `fees/strategies.py`, `fees/service.py`. TDD evidence #2 with `tests/test_money_and_fees.py`.
2. **Fraud chain:** `fraud/chain.py` (order: blocked, single limit, daily limit, velocity).
3. **Audit and config:** `audit/service.py`, `config/service.py` (limits and rules in the database, changed without redeploying).
4. **Notifications (Observer):** `notifications/*` (3 retries then UNDELIVERED through the Command runner).
5. **Reconciliation:** `reconciliation/service.py` (resolves Unknown payments, flags differences). Read the table of cases in its docstring.
6. **Support, refunds, reports:** `support/service.py`, `reports/service.py`.
7. **Hard cases 5 and 7**, and review `tests/test_payments.py` for the fraud and fee tests.
8. **Prompt log coordination:** collect everyone's real entries in `docs/prompt-log.md` (a table with the real defects found while building is at the bottom of that file as a starting point).
9. **README and report:** `README.md` must let a stranger run the system with two commands. `docs/report/report.md` (max 15 pages): replace every
   `[TEAM TO FILL]` with real data, then run `python tools/build_report.py`.
10. **Demo video (8 minutes):** pay a bill through a mock biller, show a failed payment being refunded, then show the pipeline deploying.
    Script: `docs/report/demo-script.md`. `python tools/smoke.py` shows the first two steps in the terminal.

## 5. Schedule (Tuesday 15 to Friday 18 December)

| Day | Mariam | Aya | Nour |
|---|---|---|---|
| **Tue 15** | Read payments and billers; state tests red/green commits; open PRs for G0 review | G0 PR (foundation, migrations, CI); wallet TDD commits; mocks | Fees TDD commits; fraud, audit, config PRs |
| **Wed 16** | Billers, payments, hard cases 1-3, 6; ElectroCo v1 then v2 commits; pattern notes | Retry runner, catalog, compose, pipeline green on GitHub; self-hosted runner | Notifications, reconciliation, support, reports; hard cases 5, 7; pattern notes |
| **Thu 17** | ADRs reviewed, event bus verified in compose; change-request diff | Load test on a strong machine; deploy and rollback rehearsal; deployment comparison | Report with real numbers; README; record demo video; prompt log complete |
| **Fri 18** | Freeze: only fixes. Final review of every PR | Clean-clone check: `git clone`, `docker compose up`, `python tools/smoke.py`; green pipeline on the tag | Build the PDF; upload; confirm the tag `final` contains everything |

## 6. Commit slices (one pull request each; review order Mariam to Aya to Nour to Mariam)

Gates: **G0** foundation (Aya) must merge before anything else is committed. **G1** wallet service (Aya) before payments is wired.
**G2** fees, fraud, audit, config (Nour) before payments is wired. **G3** payments + billers (Mariam). Everything after G3 can merge in any order.
Until a gate merges, code against the module interface with a temporary fake on your own branch.

| # | Owner | Commit message | Files | Needs |
|---|---|---|---|---|
| 1 | Aya | `chore(foundation): config, db, models, core, Alembic migration` | `app/core`, `app/config.py`, `app/db.py`, `app/models.py`, `app/modules/*/models.py`, `migrations/`, `alembic.ini`, `pyproject.toml`, `requirements*.txt` | none (**G0**) |
| 2 | Aya | `ci: Postgres service, lint, coverage gate` | `.github/workflows/ci.yml`, `tests/conftest.py`, `tests/helpers.py`, `tests/test_main.py` | 1 |
| 3 | Aya | `test(wallet): ... (red)` then `feat(wallet): ledger, holds, top-up` then `refactor` | `wallet/service.py`, `tests/test_wallet.py` | 1 (**G1**) |
| 4 | Nour | `test(fees): ... (red)` then `feat(fees): strategies` then `refactor` | `fees/strategies.py`, `fees/service.py`, `tests/test_money_and_fees.py` | 1 |
| 5 | Nour | `feat(audit,config): audit log and runtime configuration` | `audit/`, `config/` | 1 (**G2**) |
| 6 | Nour | `feat(fraud): chain of responsibility` | `fraud/chain.py` | 1, 5 |
| 7 | Aya | `feat(catalog): billers, services, fields` | `catalog/service.py` | 1 |
| 8 | Aya | `feat(mocks): ElectroCo, AquaCo, TopUpNet` + `chore(compose)` | `mock_billers/`, `Dockerfile`, `docker-compose.yml`, `scripts/start.sh` | none |
| 9 | Mariam | `test(payments): state matrix (red)` then `feat(payments): State pattern` then `refactor` | `payments/states.py`, `tests/test_states.py` | 1 |
| 10 | Mariam | `feat(billers): adapter interface, factory, ElectroCo v1, AquaCo, TopUpNet` | `billers/*` (v1 only), `tests/test_billers.py` | 1 |
| 11 | Aya | `feat(retry): command runner` | `retry/service.py` | 1 |
| 12 | Mariam | `feat(events): transactional outbox and subscribers` | `events/`, `app/bootstrap.py`, `app/worker.py` | 1 |
| 13 | Mariam | `feat(payments): orchestrator, idempotency, callbacks, re-query` | `payments/service.py`, `payments/commands.py` | **G0, G1, G2**, 7, 10, 11, 12 (**G3**) |
| 14 | Nour | `feat(notifications): observer + retry commands` | `notifications/` | 11, 12 |
| 15 | Nour | `feat(reconciliation,support,reports)` | `reconciliation/`, `support/`, `reports/` | 13 |
| 16 | Aya, Mariam, Nour | `feat(api): endpoints of each module` (each owner adds their routes) | `app/api/*`, `app/main.py`, `app/seed.py` | 13 |
| 17 | Mariam, Aya, Nour | hard-case tests (cases 1-3, 6 / 4, 8 / 5, 7) | `tests/test_hard_cases.py`, `tests/test_payments.py`, `tests/test_reconciliation.py`, `tests/test_support_and_reports.py` | 16 |
| 18 | Mariam | `feat(billers): ElectroCo API v2` (after tagging `before-electroco-v2`) | `billers/electroco_v2.py`, `electroco.py`, `factory.py`, mock v2 routes | 16 |
| 19 | Aya | `ci: images, smoke test, deploy with rollback` + `perf: load test` | `scripts/deploy.sh`, `rollback.sh`, `tools/` | 16 |
| 20 | Everyone | `docs: ADRs, patterns, report, README` | `docs/`, `README.md` | all |
| 21 | Aya | tag `final` after the clean-clone check and a green pipeline | | all |

## 7. Definition of done (brief section 4)
* A stranger runs `docker compose up --build` and `python tools/smoke.py` successfully.
* A push to `main` runs lint, 188+ tests, coverage above 70 %, builds the images, deploys locally, runs the health check; the rollback step is documented and rehearsed.
* The eight hard cases pass; the ElectroCo v2 change touches only the integration (diff in the report).
* Prompt log: at least 5 new entries, at least 5 suggestions rejected or fixed, with reasons, all real.
* One PDF report (max 15 pages) uploaded; repository tagged `final`.
