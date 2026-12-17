# PayLink: Phase 2 Final Report

**Course project:** Software Design, year work. **Team:** Mariam (architecture lead), Aya (quality and DevOps lead), Nour (product lead).
**Repository:** [TEAM TO FILL: GitHub URL] · **Git tag and commit:** [TEAM TO FILL: actual tag and commit hash] · **Submission:** Friday 18 December 2026

## 1. Summary

PayLink is a bill-payment and digital-wallet backend for Egypt. Customers and agents pay electricity (ElectroCo), water (AquaCo) and mobile
top-up (TopUpNet) bills from a wallet. The system is a Python FastAPI modular monolith on PostgreSQL, with Notifications and Reconciliation running as
an event-driven worker. The final system contains:

| Item | Result |
|---|---|
| Modules | 8 required (`wallet`, `catalog`, `payments`, `billers`, `fees`, `fraud`, `notifications`, `reconciliation`) plus `audit`, `config`, `events`, `retry`, `support`, `reports` |
| REST endpoints | 38 reported in the supplied API documentation (`/docs`, `docs/api.md`) |
| Database | PostgreSQL, 23 tables declared by the migration and schema tests (rerun migration tests before submission) |
| Tests | Historical baseline: 188 automated tests before post-audit additions; rerun the current suite and replace with the actual count |
| Coverage | 95 % domain-logic coverage reported by the supplied baseline (must be rerun; pipeline gate is 70 %) |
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

For each pattern the note in `docs/patterns/` gives the problem, the code before, the AI refactoring prompt and answer, our critique, and the final code.
[TEAM TO FILL: one sentence per pattern on the most important thing the AI got wrong or over-engineered, taken from your real notes.]

## 4. Tests and coverage

| Test area | File | Tests |
|---|---|---|
| State machine (every state x event pair) | `test_states.py` | 61 |
| Money, fees, promotions | `test_money_and_fees.py` | 17 |
| Wallet, ledger, concurrency | `test_wallet.py` | 18 |
| Payments, limits, fraud, agents, catalog | `test_payments.py` | 23 |
| Billers, adapters, ElectroCo v1 and v2, resilience | `test_billers.py` | 13 |
| **Hard cases 1 to 8** | `test_hard_cases.py` | 16 |
| Reconciliation | `test_reconciliation.py` | 9 |
| Support, refunds, reports, audit, configuration | `test_support_and_reports.py` | 9 |
| Events, worker, migrations, architecture rules | `test_events_and_architecture.py` | 18 |
| API contract and bootstrap | `test_api_contract.py`, `test_main.py` | 4 |
| **Total** | | **Update after rerunning the current suite** |

The tests run against real PostgreSQL and start the mock billers and the API as real HTTP servers, so timeouts, XML, HMAC signatures, concurrency and callbacks are tested for real.
Line coverage of domain logic (services, state machine, strategies, adapters, rules; HTTP layers and entry points excluded) was **95.4 %** in the last local run; CI fails below 70 %.

**The eight hard cases** each have at least one automated test (mapping in `docs/hard-cases.md`). The 10 s / 12 s timeout scenario of case 2 is run with a 1 s timeout and a 3 s biller delay for speed,
and a test asserts that the configured default is 10 s.

**NFR results:** correctness (no double charge, no negative balance) is tested with 8 concurrent identical requests, 12 concurrent holds and 10 competing payments;
resilience with a biller outage; modifiability with a new biller and with ElectroCo v2; auditability by comparing the number of ledger entries with audit rows; testability by the coverage gate.

**TDD evidence:** [TEAM TO FILL: for three features list the commit hashes of the failing test, the implementation and the cleanup, from `git log --oneline`.]

## 5. Pipeline and deployment

`.github/workflows/ci.yml`, on every push and pull request:
1. **test**: starts a PostgreSQL service, runs `ruff`, the full test suite with coverage (fails under 70 %), uploads `coverage.xml`.
2. **images**: builds every Docker image, starts the full stack, waits for the health check and runs `tools/smoke.py` (registers a customer, pays all three billers, shows a failed payment refunded).
3. **deploy** (only on `main`, on a self-hosted runner): `scripts/deploy.sh` tags the running image as `previous`, builds, starts the stack, checks `/health`, and **rolls back automatically** (`scripts/rollback.sh`)
   if the check fails. Database migrations are additive, so the previous image keeps working with the new schema.

[TEAM TO FILL: screenshot or run URL of a green pipeline on the `final` tag, and the output of a rehearsed rollback.]

**Deployment comparison** (`docs/deployment-comparison.md`): local Compose is what the pipeline deploys to and fits the course; a single cloud VM is the cheapest real pilot; a managed container service with managed PostgreSQL is
recommended for a real launch because availability and horizontal scaling matter most for the busiest day of the month, and the application is already stateless.

## 6. Change request: ElectroCo API v2

ElectroCo v2 renames fields, moves amounts to piasters and requires HMAC-SHA256 signed requests. It was absorbed by one new adapter (`billers/electroco_v2.py`), the version selector (`billers/electroco.py`),
one line in the factory registry, two settings, and the mock server. **No other module changed**; the same payment tests pass for v1 and v2, and an architecture test fails if any module outside `billers/` names an adapter.
[TEAM TO FILL: paste the output of `git diff --stat before-electroco-v2..HEAD -- app/` to show the exact files.]

## 7. Quality analysis

*Performance (NFR-2).* A payment costs about 19 ms and 13 SQL statements. On the 1-core development sandbox (database, API, mocks, worker and load generator sharing one core) the system sustained
**21 payments per second with 0 errors**, up from 12 after we found and fixed a per-call HTTP client creation (profile-driven). That is **not** the 100 payments per second target; the design scales with API workers because each payment locks only its own wallet row.
[TEAM TO FILL: result of `python tools/loadtest.py --rate 100 --seconds 60` on your machine (`loadtest-result.json`), the number of cores, and what limited it if the target was missed.]

*Availability.* Biller outages are isolated (payments to other billers continue); slow billers produce Unknown payments whose money stays held and which are re-queried after 1, 5 and 15 minutes and finally reconciled;
events survive worker crashes. The database is the single point of failure; a managed replica is the mitigation.

*Modifiability.* New biller: one adapter, one registry line, catalog rows. New fee rule, fraud rule or notification channel: one class each.
Limits, fees and timeouts change at runtime through the admin API without redeploying.

## 8. Lessons about AI

* **Where it helped:** [TEAM TO FILL: with numbers from your prompt log, for example how many diagrams, tests and boilerplate files were produced and accepted.]
* **Where it failed (real defects found in the generated Phase 2 baseline, all in `docs/prompt-log.md`):** monetary amounts not normalised to two decimals; an ORM `refresh()` that silently
  discarded a state change (the ledger said Completed while the payment row stayed Unknown); a retry runner that ran jobs scheduled during the same pass; models not registered when seeding;
  an HTTP client created per call that halved throughput; mock servers that blocked their own event loop; tests with wrong expectations. 8 defects, all found by running tests or the live stack, none by reading the code.
* **Lesson:** AI output is plausible rather than verified. The most dangerous defect (the discarded status change) produced a *correct-looking* ledger; only a test that checked the payment row itself exposed it.
  Money logic needs end-to-end tests and real concurrency, not only unit tests.
* Phase 1 interactions: 7 (Mariam 2, Aya 2, Nour 3). [TEAM TO FILL: Phase 2 totals and the accepted / fixed / rejected counts.]

## 9. Contributions

| Student | Role | Main contributions |
|---|---|---|
| Mariam | Architecture lead | Payment processing, State pattern, biller adapters and factory, event bus and worker, ADRs, ElectroCo v2 |
| Aya | Quality and DevOps lead | Wallet and ledger, catalog, retry runner, database and migrations, mock billers, Docker, CI/CD, deployment and rollback, load test |
| Nour | Product lead | Fees, fraud chain, notifications, reconciliation, support and refunds, reports, audit, configuration, README, report and demo video |

## 10. Known limitations (honest list)

* Authentication is simulated with `X-Role` and `X-Actor-Id` headers; there are no real credentials or tokens.
* NetCo (daily batch CSV) is optional in the brief; it is catalogued but disabled and has no adapter.
* Events use a database outbox and a polling worker (about 1 s), not a message broker (ADR-002 explains why and how to switch).
* A refund of a completed payment credits the customer and records a recovery from the biller in a clearing account; the payment itself stays Completed (a final state).
* The 100 payments per second target is not demonstrated on the development sandbox; see section 7.
