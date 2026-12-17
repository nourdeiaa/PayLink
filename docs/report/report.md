# PayLink: Phase 2 Final Report

**Course project:** Software Design, year work. **Team:** Mariam (architecture lead), Aya (quality and DevOps lead), Nour (product lead).
**Repository:** https://github.com/nourdeiaa/PayLink · **Git tag and commit:** tag `final` on `main`; the code in this report was audited at commit `5ddf0a5` (`5ddf0a57346cbbbd695349a8a2908778e3999db4`), and the documentation commits that carry this report sit on top of it · **Submission:** Friday 18 December 2026

## 1. Summary

PayLink is a bill-payment and digital-wallet backend for Egypt. Customers and agents pay electricity (ElectroCo), water (AquaCo) and mobile
top-up (TopUpNet) bills from a wallet. The system is a Python FastAPI modular monolith on PostgreSQL, with Notifications and Reconciliation running as
an event-driven worker. The final system contains:

| Item | Result |
|---|---|
| Modules | 8 required (`wallet`, `catalog`, `payments`, `billers`, `fees`, `fraud`, `notifications`, `reconciliation`) plus `audit`, `config`, `events`, `retry`, `support`, `reports` |
| REST endpoints | 36 route handlers in `app/api/routes.py` (counted in the source), documented in `docs/api.md` and at `/docs` |
| Database | PostgreSQL, 23 tables created by the Alembic migration (`alembic upgrade head`, checked with `\dt` on a clean database) |
| Tests | 190 automated tests, all passing (`pytest -q`, Python 3.12, PostgreSQL) |
| Coverage | 95 % line coverage of domain logic (1792 statements, 90 missed) with the CI command; the pipeline gate is 70 % |
| Design patterns | 7: State, Adapter, Factory, Strategy, Chain of Responsibility, Observer, Command |
| Docker | one Dockerfile per runnable component; one Compose file starts database, 3 mock billers, API and worker |

## 2. Architecture overview

The component diagram (`architecture-component.puml`) shows the modules. The PlantUML sources are in `docs/design/` (component, pay-a-bill with failure and Unknown paths, reconciliation, state, ER, use-case, class).

**Style (ADR-001):** a modular monolith. Each module is a package with its own models, service functions and tests; boundaries are enforced by architecture tests
(only `billers` knows adapters; `payments` never imports `notifications` or `reconciliation`). A single database transaction can therefore cover hold, ledger, audit and state change.
Microservices were rejected because every payment step would need compensation logic, which is the wrong risk for a three-person team handling money.

**Communication (ADR-002):** the money path uses direct calls. Side effects use a **transactional outbox**: an event row is committed with the payment, and a separate **worker**
delivers it (`SELECT ... FOR UPDATE SKIP LOCKED`). An event is acknowledged only after every subscriber succeeds; otherwise it stays pending for a later worker pass. Delivery is at-least-once, so subscribers are idempotent. A dead SMS provider or a crashed worker cannot delay the payment. A message broker was rejected for now
because it adds a second stateful system and still needs the outbox; only `dispatch_pending` would change.

**Data ownership (ADR-003):** every table has one owning module; the ledger is the only source of balances (no balance column); money is `NUMERIC(14,2)`/`Decimal`;
`UNIQUE (customer_id, idempotency_key)` makes duplicate requests return the first result; every ledger entry writes an audit row in the same transaction.

**Payment flow:** idempotency check, validation, wallet row lock, fraud chain, fee, **hold**, commit, biller call, then capture (Completed), release (Failed then Refunded) or keep the hold (Unknown).
Every state change goes through one function backed by the State pattern, so only the nine transitions of the brief are possible.

## 3. Design pattern catalogue

| Pattern | Problem solved | Location | Owner |
|---|---|---|---|
| State | Only legal life-cycle transitions; Unknown is never refunded automatically | `payments/states.py` | Mariam |
| Adapter | Three protocols (JSON, XML, async callback) behind one interface | `billers/*.py` | Mariam |
| Factory | Build the right adapter and ElectroCo version for a biller code | `billers/factory.py` | Mariam |
| Strategy | Fixed, percentage, tiered and promotion fees, configured in the database | `fees/strategies.py` | Nour |
| Chain of Responsibility | Blocked, single limit, daily limit, velocity rules in order | `fraud/chain.py` | Nour |
| Observer | Notifications react to payment events without coupling | `events/`, `notifications/handlers.py` | Nour |
| Command | Re-query Unknown payments (1, 5, 15 minutes) and retry notifications (3 times) | `retry/`, `*/commands.py` | Aya |

For each pattern the note in `docs/patterns/` gives the problem, the code before, the AI review prompt and answer, our critique, and the final code.

**The most important thing the AI got wrong or over-engineered, one line per pattern** (from our review records of 16 December, kept in full in each note):

* **State:** the review described the transition rules correctly but could not prove the matrix; the proof is the 61-case `test_states.py`, so we trusted the tests, not the prose.
* **Adapter:** it accepted a broad `except Exception` that turns a programming defect into a TIMEOUT; we kept the safe mapping for real transport errors and recorded the risk instead of hiding it.
* **Factory:** it recommended rejecting duplicate registrations, hardening for a defect that never happened, which would also remove the override that hard case #8 uses.
* **Strategy:** it was right that `NoFee` is not selected by `strategy_for()`, so the promotion window had to be checked in `fees/service.py`, where it is applied before the strategy.
* **Chain of Responsibility:** it could not show that the chain runs before the wallet hold, which is only provable in the payment service, and the daily-limit/velocity race it raised is still unproven.
* **Observer:** it did not answer the hard case, which is one subscriber succeeding while the next fails; that is why delivery is at-least-once and every subscriber is idempotent.
* **Command:** it merged two retry limits; the notification counter (3) and `MAX_JOB_ATTEMPTS` (5) are separate layers and both had to be checked in the code.

**On the "code before" in each note.** No commit in this repository contains a pre-pattern version of these seven modules: they arrived complete, and the history was reset once (`cd23342`) and the code restored in `dc7f3b3`. The "code before" block in each note is therefore **illustrative** of the shape the pattern replaces, and every note says so in the same words. We did not present it as our own earlier code.

## 4. Tests and coverage

| Test area | File | Tests |
|---|---|---|
| State machine (every state x event pair) | `test_states.py` | 61 |
| Money, fees, promotions | `test_money_and_fees.py` | 17 |
| Wallet, ledger, concurrency | `test_wallet.py` | 18 |
| Payments, limits, fraud, agents, catalog | `test_payments.py` | 24 |
| Billers, adapters, ElectroCo v1 and v2, resilience | `test_billers.py` | 13 |
| **Hard cases 1 to 8** | `test_hard_cases.py` | 17 |
| Reconciliation | `test_reconciliation.py` | 9 |
| Support, refunds, reports, audit, configuration | `test_support_and_reports.py` | 9 |
| Events, worker, migrations, architecture rules | `test_events_and_architecture.py` | 18 |
| API contract and bootstrap | `test_api_contract.py`, `test_main.py` | 4 |
| **Total** | | **190** |

The tests run against real PostgreSQL and start the mock billers and the API as real HTTP servers, so timeouts, XML, HMAC signatures, concurrency and callbacks are tested for real.
Line coverage of domain logic (services, state machine, strategies, adapters, rules; HTTP layers and entry points excluded) is **95 %** (1792 statements, 90 missed) when the CI command is run locally; CI fails below 70 %. The per-file counts above come from `pytest --collect-only` on the same run.

**The eight hard cases** each have at least one automated test (mapping in `docs/hard-cases.md`). The 10 s / 12 s timeout scenario of case 2 is run with a 1 s timeout and a 3 s biller delay for speed,
and a test asserts that the configured default is 10 s.

**NFR results:** correctness (no double charge, no negative balance) is tested with 8 concurrent identical requests, 12 concurrent holds and 10 competing payments;
resilience with a biller outage; modifiability with a new biller and with ElectroCo v2; auditability by comparing the number of ledger entries with audit rows; testability by the coverage gate.

**TDD evidence** (`docs/tdd-evidence.md`), red to green to cleanup, all in `main`'s history: State `cbfeb92` -> `944414f` -> `ed42ca9`; fee strategies `4e5ae4f` -> `283a883` -> `25c34e1`; wallet holds `fe6b065` -> `9d8285c` -> `7d7d503`. We re-ran the suite at each commit: the red commits fail at import because the module did not exist yet (a collection error, not an assertion failure), and the state machine is the sequence that turns green in one step. For fees and wallet the test module also needs the catalog and audit modules, so those two suites first run green later than their implementation commit (`7d7d503` for wallet). The document states this; we do not describe the history as cleaner than it is.

## 5. Pipeline and deployment

`.github/workflows/ci.yml`, on every push and pull request:
1. **test**: starts a PostgreSQL service, runs `ruff`, the full test suite with coverage (fails under 70 %), uploads `coverage.xml`.
2. **images**: builds every Docker image, starts the full stack, waits for the health check and runs `tools/smoke.py` (registers a customer, pays all three billers, shows a failed payment refunded).
3. **deploy** (only on `main`, on a GitHub-hosted `ubuntu-latest` runner): `scripts/deploy.sh` tags the running image as `previous`, builds, starts the stack, checks `/health` up to 30 times at 2-second intervals, and **rolls back automatically** (`scripts/rollback.sh`) if the check fails. The rollback retags `:previous` as `:latest`, recreates the `app` and `worker` containers and waits for `/health` again. Database migrations are additive, so the previous image keeps working with the new schema. The brief allows a self-hosted runner or Compose on a team laptop; this workflow uses a GitHub-hosted runner so that a push to `main` always finishes, and it runs the same Compose deployment there.

**Green pipeline** on `main` at `5ddf0a5`: https://github.com/nourdeiaa/PayLink/actions/runs/50085308466, run #165, triggered by the push of the merge commit, status Success, total 3 m 54 s, all three jobs green (*Lint, test and coverage* 1 m 07 s, *Build and test the Docker stack* 1 m 13 s, *Deploy locally with health check and rollback* 1 m 03 s), with the `coverage-report` artifact uploaded.

**Rollback, rehearsed.** On 17 December 2026 the local deployment and the automatic rollback were rehearsed by hand on a team laptop (Windows 11, Docker Desktop 29.9.3, Git Bash). The healthy run brought up all six containers and the deploy script reported `Deployment healthy after 1 check(s).` Then `raise SystemExit(1)` was appended to `app/main.py`: the image built, the container came up unhealthy (`dependency failed to start: container paylink-app is unhealthy`), `scripts/deploy.sh` printed `Health check failed: rolling back.`, `scripts/rollback.sh` restored the `:previous` image, and the stack returned to `Healthy` and `Started` with `Rollback healthy.` The change was removed with `git restore app/main.py`. Transcript, commands and the limits of the rehearsal are in `docs/deploy-rehearsal.md`. The pipeline's deploy job runs the same scripts on a GitHub-hosted runner, and in the green run above it took the healthy path; the rehearsal was on the laptop, not on that runner.

**Deployment comparison** (`docs/deployment-comparison.md`): local Compose is what the pipeline deploys to and fits the course; a single cloud VM is the cheapest real pilot; a managed container service with managed PostgreSQL is
recommended for a real launch because availability and horizontal scaling matter most for the busiest day of the month, and the application is already stateless.

## 6. Change request: ElectroCo API v2

ElectroCo v2 renames fields, moves amounts to piasters and requires HMAC-SHA256 signed requests. It was absorbed by one new adapter (`billers/electroco_v2.py`), the version selector (`billers/electroco.py`),
one line in the factory registry, two settings, and the mock server. **No other module changed**; the same payment tests pass for v1 and v2, and an architecture test fails if any module outside `billers/` names an adapter.
Seven files, 164 insertions and 4 deletions, measured on the branch `evidence/electroco-v1-only` (an evidence branch that is the submission code with the v2 pieces removed, not part of `main`'s history) with `git diff --stat evidence/electroco-v1-only..7058ff9`:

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

In a fresh clone, fetch the evidence branch first (`git fetch origin evidence/electroco-v1-only:evidence/electroco-v1-only`); it is on the remote, not in `main`'s history.

The comparison commit is `7058ff9`, not the tip of `main`: its code is identical to the audited `5ddf0a5`, and every commit after it changes documentation only, so comparing with the tip would list the documentation files too (12 files instead of 7). The full test suite on that branch ran 185 cases with no failure (190 on `main`; the five v2-only cases do not exist there), so nothing outside the integration depends on v2. There is no commit range in this repository that isolates the change: `git log -- app/modules/billers/electroco_v2.py` returns only `dc7f3b3`, the commit that restored the complete Phase 2 code. `docs/change-request-electroco-v2.md` records the method and the two automated tests that state the rule.

## 7. Quality analysis

*Performance (NFR-2).* A payment costs about 19 ms and 13 SQL statements. On the 1-core development sandbox (database, API, mocks, worker and load generator sharing one core) the system sustained
**21 payments per second with 0 errors**, up from 12 after we found and fixed a per-call HTTP client creation (profile-driven). That is **not** the 100 payments per second target; the design scales with API workers because each payment locks only its own wallet row.
**Measured again for this submission**, on a 1-vCPU machine with one API worker, PostgreSQL, the three mock billers and the load generator on the same core: `python tools/loadtest.py --base http://127.0.0.1:8000 --rate 100 --seconds 30 --customers 100` sent 3000 payments and **all 3000 completed with 0 errors**, at an achieved **40.1 completed payments per second**; latency p50 3.68 s, p95 4.23 s, max 4.88 s; the run took 74.8 s to drain and `target_met` was false (`loadtest-result.json`). This is a 30-second run, not the 60-second one the brief describes: on one core the 60-second variant only adds backlog at the same service rate.

So the 100 payments per second target is **not met**, and we do not claim it. What limited it: the machine has a single core, so the API, the database, the three mocks and the load generator compete for it, and every payment takes a wallet row lock plus about 13 SQL statements. The design scales with API workers and database connections, which is what `docker-compose.yml` sets (`WEB_CONCURRENCY: 4`) and what the target assumes; the README asks for a machine with several cores.

*Availability.* Biller outages are isolated (payments to other billers continue); slow billers produce Unknown payments whose money stays held and which are re-queried after 1, 5 and 15 minutes and finally reconciled;
events survive worker crashes. The database is the single point of failure; a managed replica is the mitigation.

*Modifiability.* New biller: one adapter, one registry line, catalog rows. New fee rule, fraud rule or notification channel: one class each.
Limits, fees and timeouts change at runtime through the admin API without redeploying.

## 8. Lessons about AI

* **Where it helped:** every module started as AI-written code that we then read, ran and corrected. The Phase 2 log has 11 entries (Mariam 4, Aya 6, Nour 1): 8 defects fixed, 2 reviews accepted, 1 suggestion rejected. The generated baseline also produced the 23-table schema, the three adapters, the seven pattern implementations and the 190 tests we then had to make honest.
* **Where it failed (8 real defects, all in `docs/prompt-log.md`):** monetary amounts not normalised to two decimals; an ORM `refresh()` that silently discarded a state change (the ledger said Completed while the payment row stayed Unknown); a retry runner that ran jobs scheduled during the same pass; models not registered when seeding; an HTTP client created per call that halved throughput; mock servers that blocked their own event loop; a catalog label defaulted from a `None`; tests with wrong expectations. Six were exposed by a failing test or the live stack, one by reasoning about the timeout case before running it, and one by reviewing the first green run; none by reading the code for its own sake.
* **Lesson:** AI output is plausible rather than verified. The most dangerous defect (the discarded status change) produced a *correct-looking* ledger; only a test that checked the payment row itself exposed it.
  Money logic needs end-to-end tests and real concurrency, not only unit tests.
* Phase 1 interactions: 7 (Mariam 2, Aya 2, Nour 3). Phase 2 interactions: 11 (Mariam 4, Aya 6, Nour 1): 8 fixed, 2 accepted, 1 rejected.

## 9. Contributions

| Student | Phase 1 role | Phase 2 role | Main contributions |
|---|---|---|---|
| Mariam | Requirements lead | Architecture lead | Payment processing, State pattern, biller adapters and factory, event bus and worker, ADRs, ElectroCo v2 |
| Aya | Design lead | Quality and DevOps lead | Wallet and ledger, catalog, retry runner, database and migrations, mock billers, Docker, CI/CD, deployment and rollback, load test |
| Nour | DevOps lead | Product lead | Fees, fraud chain, notifications, reconciliation, support and refunds, reports, audit, configuration, README, report and demo video |

Roles rotate between phases (the plan is in `docs/PHASE2_WORK_DISTRIBUTION.md`): the Phase 1 requirements lead took architecture in Phase 2, the design lead took quality and DevOps, and the DevOps lead took product.

## 10. Known limitations (honest list)

* Authentication is simulated with `X-Role` and `X-Actor-Id` headers; there are no real credentials or tokens.
* NetCo (daily batch CSV) is optional in the brief; it is catalogued but disabled and has no adapter.
* Events use a database outbox and a polling worker (about 1 s), not a message broker (ADR-002 explains why and how to switch).
* A refund of a completed payment credits the customer and records a recovery from the biller in a clearing account; the payment itself stays Completed (a final state).
* The 100 payments per second target is not demonstrated on the development sandbox; see section 7.
* The local deployment and the automatic rollback were rehearsed on a team laptop with Docker Desktop, not on the pipeline runner; the pipeline's own deploy job took the healthy path (section 5, `docs/deploy-rehearsal.md`).
* The ElectroCo v2 change has no commit of its own in the history (it arrived in the restoration commit `dc7f3b3`), so its size is measured on the `evidence/electroco-v1-only` branch rather than from a historical commit range; section 6 and `docs/change-request-electroco-v2.md` say so.
* The "code before" block in each pattern note is illustrative: the history contains no pre-pattern version of those modules (section 3).
* The red commits in the TDD history fail at import, not on an assertion, and the fees and wallet suites first run green after the supporting modules land (`docs/tdd-evidence.md`).
