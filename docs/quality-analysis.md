# Quality analysis: performance, availability and modifiability

All figures below were measured on the development sandbox (**1 CPU core, 4 GB RAM**, where PostgreSQL, the API,
three mock billers, the worker and the load generator all compete for the same core) unless stated otherwise.
They show how the design behaves; they are **not** the final NFR-2 number, which must be measured by the team on its
own machine with `python tools/loadtest.py --rate 100 --seconds 60`.

## 1. Performance (NFR-2: 100 payments per second for one minute)

| Measurement | Result |
|---|---|
| Cost of one payment (in-process, includes the ElectroCo mock call) | about 19 ms wall time, 13 SQL statements |
| Theoretical single-process ceiling | about 50 payments/s per API process when the machine is otherwise idle |
| Load test, before the fix (4 workers, PostgreSQL at its default 100 connections, 100/s offered) | 1.1 payments/s; 171 of 300 requests timed out at 60 s — the API **stalled** instead of degrading |
| Load test, after the fix (12 workers, `max_connections=700`, 100/s offered for 60 s) | **99.8 payments/s sustained, 6000 of 6000 completed, 0 errors, p50 32 ms, p95 497 ms — NFR-2 met** |

What the design does to reach the target:
* the API is stateless: run `--workers N` (compose default 4) and scale with cores;
* a payment locks only **its own wallet row**, so payments of different customers never contend;
* each payment is short: 13 statements, 3 commits, one pooled HTTP call;
* notifications, retries and reconciliation are off the request path (worker process);
* biller HTTP clients and DB connections are pooled (`pool_size=20`, `max_overflow=30`).

The first load-test measurement was a bug, not a ceiling: four uvicorn workers each opened a pool of up to 50
connections, so the application asked for 200 against PostgreSQL's default limit of 100, and requests queued for a
connection until they timed out. Raising `max_connections` to 700 and running 12 workers removed it; turning off
`synchronous_commit` afterwards changed nothing (57.5/s against 54.2/s), which ruled out commit fsync as the limit.
The final figure was measured on a 28-core machine running Docker Desktop, where the load generator, database, three
mock billers and the API share the host.

Known limits: all payments of **one** customer are serialised by the wallet lock (by design: that is what prevents
negative balances); PostgreSQL is the shared bottleneck under load. The load generator itself is a Python
program and needs spare cores; run it from another machine if possible.

## 2. Availability

| Failure | Behaviour | Evidence |
|---|---|---|
| One biller down (connection refused) | That payment fails cleanly and the hold is released; payments to other billers keep working | `test_one_biller_outage_does_not_stop_payments_to_other_billers` |
| Biller slow (above 10 s) | Payment becomes Unknown, money stays held, re-queried after 1, 5 and 15 minutes, then waits for reconciliation | hard case #2 tests |
| SMS or email provider down | Payment unaffected; 3 retries, then `UNDELIVERED` | hard case #5 SMS test; email-provider retry test |
| API process crashes after the biller was called | State `SENT_TO_BILLER` and the hold were committed before the call, so reconciliation or a re-query can resolve it; nothing is lost or charged twice (biller reference is idempotent) | design: commit before network call |
| Worker down | Events accumulate in `event_outbox`; delivered on restart | `test_worker_mode_...` |
| Duplicate requests / callbacks | Absorbed by the idempotency key and the callback log | hard cases #1 and #6 |
| Database down | Service unavailable. This is the single point of failure; mitigation (not implemented): managed PostgreSQL with a replica | ADR-001 |

## 3. Modifiability

| Change | What changes | Evidence |
|---|---|---|
| Add a biller | One adapter file, one line in `billers/factory.py`, catalog rows and a fee rule created through the admin API | hard case #8 test; `test_only_the_billers_module_knows_biller_specific_code` |
| ElectroCo API v2 (new field names, piasters, signatures) | `billers/electroco_v2.py` (new), `billers/electroco.py` (selects the version) and the mock; no other module | [change-request-electroco-v2.md](change-request-electroco-v2.md), `test_electroco_payments_work_with_either_api_version` |
| New fee rule type | One class in `fees/strategies.py` and a branch in `strategy_for` | Strategy pattern |
| New fraud rule | One class added to the chain in `fraud/chain.py` | Chain of Responsibility |
| New notification channel | Add a provider and a channel name in `notifications` | Observer |
| Change a limit, fee or timeout | An administrator call, no redeploy | `test_admin_can_change_a_limit_without_redeploying` |

## 4. Trade-offs we accepted
* Correctness before speed: the wallet lock serialises one customer's payments, and every step commits before the next network call.
* A polling worker (1 s) instead of a broker: simpler and durable, slightly higher notification latency (ADR-002).
* Simulated authentication (headers): the brief grades the backend, not identity management.
