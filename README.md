# PayLink: digital wallet and bill-payment backend

Python 3.12 · FastAPI · PostgreSQL 16 · SQLAlchemy 2 + Alembic · Docker Compose · GitHub Actions

PayLink lets customers pay electricity, water and mobile top-up bills from a digital wallet, directly or
through agents. It is a **modular monolith** with an event-driven edge (notifications and reconciliation run
in a separate worker process). Money is always an exact `Decimal`, every balance is the sum of ledger
entries, and every money movement is audited.

## Run it (two commands)

```bash
docker compose up --build          # database, 3 mock billers, API, worker (migrations + seed run automatically)
python tools/smoke.py              # registers a customer, pays all 3 billers, shows a failed payment refunded
```

* API documentation (Swagger): <http://localhost:8000/docs>
* Mock billers: ElectroCo <http://localhost:9001/docs> · AquaCo `:9002` · TopUpNet `:9003`
* Demo data (created by `SEED_DEMO=1`): customer `Sara Demo` (phone `01000000001`, funded 5,000 EGP, id 1) and `Demo Agent`.
* Customer registration accepts an optional `email` field; customers with an email address receive SMS, email and push notifications. Without an email address, SMS and push remain enabled.
* Authentication is simulated with headers: `X-Role: customer|agent|admin|support` and `X-Actor-Id: <id>`.

```bash
# pay an electricity bill as customer 1
curl -X POST localhost:8000/payments -H 'X-Role: customer' -H 'X-Actor-Id: 1' \
  -H 'Idempotency-Key: demo-1' -H 'Content-Type: application/json' \
  -d '{"customer_id":1,"service_id":1,"fields":{"meter_number":"123456"},"amount":"350.00"}'
```

## UI and client

The brief accepts a simple web page or a command-line client; this project has both.

* **Web UI:** <http://localhost:8000/docs> -- the Swagger UI generated from the OpenAPI schema, where every endpoint can be
  tried from the browser with the `X-Role` and `X-Actor-Id` headers.
* **Command-line client:** `python tools/smoke.py --base http://localhost:8000` registers a customer, pays all three
  billers and shows a failed payment refunded.

## Run the tests

```bash
pip install -r requirements-dev.txt
docker compose up -d db            # PostgreSQL is required (row locks and concurrency are tested)
pytest --cov                       # creates the paylink_test database automatically
ruff check .
```

The suite starts the three mock billers and the API as real HTTP servers on random ports, so timeouts, XML,
HMAC signatures and callbacks are tested for real. The supplied project report records a historical baseline run of 188 tests and 95 % domain-logic coverage before the post-audit email-notification tests were added. These are not current verified results; rerun the suite in your environment (CI fails below 70 %).

## Repository map

| Path | What it is |
|---|---|
| `app/modules/<module>/` | One package per module: `wallet`, `catalog`, `payments`, `billers`, `fees`, `fraud`, `notifications`, `reconciliation` (+ `audit`, `config`, `events`, `retry`, `support`, `reports`) |
| `app/api/` | HTTP layer (routes, schemas, simulated auth). No business logic. |
| `app/worker.py` | Worker process: delivers events and runs retry jobs |
| `mock_billers/` | ElectroCo, AquaCo, TopUpNet mock servers (each has its own Dockerfile) |
| `migrations/` | Alembic migrations (23 tables; migration 0002 adds optional customer email) |
| `tests/` | Unit, integration, hard-case and architecture tests |
| `tools/` | `smoke.py` (demo), `loadtest.py` (NFR-2), `generate_er.py`, `generate_api_doc.py` |
| `scripts/` | `start.sh` (container entry), `deploy.sh`, `rollback.sh` |
| `docs/` | Requirements, design diagrams, ADRs, pattern notes, report, work distribution |

## Modules and design patterns

| Module | Pattern |
|---|---|
| Payment Processing | **State** (`payments/states.py`) |
| Biller Integration | **Adapter** (one per biller) and **Factory** (`billers/factory.py`) |
| Fees and Commissions | **Strategy** (`fees/strategies.py`) |
| Fraud Checks | **Chain of Responsibility** (`fraud/chain.py`) |
| Notifications | **Observer** (event subscribers) |
| Retries | **Command** (`retry/service.py`) |

Details: [docs/patterns/README.md](docs/patterns/README.md) · ADRs: [docs/adr/](docs/adr/) ·
REST API: [docs/api.md](docs/api.md) (36 endpoints) · Hard cases: [docs/hard-cases.md](docs/hard-cases.md).

## Business rules (all configurable, none hard-coded in logic)

Limits, fee rules, timeouts, retry delays and the commission rate live in the database
(`system_config`, `fee_rules`) and change without redeploying: `PUT /admin/config/{key}`,
`PUT /admin/fee-rules/{id}`. Defaults follow the brief: 5,000 / 30,000 EGP daily limit, 5 to 10,000 EGP per payment,
fixed 2.50 EGP (electricity, water), 1.5 % min 1 EGP (mobile), tiered 2/4 EGP (internet), 40 % agent commission,
more than 5 payments in 60 s blocks the account for 10 minutes, 10 s biller timeout, re-query after 1/5/15 minutes,
3 notification retries.

## Operations

```bash
docker compose logs -f worker      # event delivery and retries
./scripts/deploy.sh                # build, start, health check, automatic rollback on failure
./scripts/rollback.sh              # manual rollback to the previous image
python tools/loadtest.py --rate 100 --seconds 60     # NFR-2 (needs a machine with several cores)
```

To simulate failures live, control the mocks: `curl -X POST localhost:9001/admin/behavior -d '{"delay": 12}'`
(slow ElectroCo, payment becomes Unknown), `localhost:9002/admin/behavior -d '{"fail_code":"103"}'` (AquaCo refuses),
`localhost:9003/admin/behavior -d '{"callback_count":2}'` (duplicate callback).


## Phase 2 audit and submission evidence

See [post-audit changes](docs/PHASE2_POST_AUDIT_CHANGES.md) and
[final evidence checklist](docs/PHASE2_FINAL_EVIDENCE_CHECKLIST.md). These documents distinguish
implemented code from team-run evidence that must be captured in the actual GitHub repository and environment.
