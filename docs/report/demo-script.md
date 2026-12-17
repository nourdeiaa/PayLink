# Demo video script (8 minutes)

Prepare: `docker compose up --build` is running; two terminals; Swagger open at <http://localhost:8000/docs>.

| Time | Show | Say / do |
|---|---|---|
| 0:00 | Repository, README, Compose services | One command starts database, 3 mock billers, API and worker |
| 0:45 | `python tools/smoke.py` | Registers a customer, pays ElectroCo (JSON, signed v2), AquaCo (XML) and TopUpNet (asynchronous callback) |
| 2:00 | Swagger: customer wallet and transactions | Available and held balance computed from the ledger |
| 2:45 | **Pay a bill through a mock biller**: inquiry (amount, fee, total) then `POST /payments` with an `Idempotency-Key`; repeat the same request | One charge, the second request returns the first result |
| 4:00 | **A failed payment being refunded**: `curl -X POST localhost:9002/admin/behavior -d '{"fail_code":"103"}'`, pay AquaCo | Status Refunded, hold released, balance unchanged, SMS text with the reason in `docker compose logs worker` |
| 5:15 | Slow biller: `localhost:9001/admin/behavior -d '{"delay": 12}'` and pay | Unknown, money stays held, "being processed" |
| 5:45 | Support endpoint `GET /support/payments/{reference}` | Full history, notifications, callbacks |
| 6:15 | **The pipeline deploying**: push to `main`, GitHub Actions, self-hosted runner runs `deploy.sh`, health check | Show the green run; mention automatic rollback |
| 7:15 | Rollback: break the app, run `./scripts/deploy.sh`, show automatic rollback | |
| 7:45 | Close: 188 tests, 95 % coverage, 7 patterns, ElectroCo v2 absorbed by one adapter | |

Reset the mocks between takes: `curl -X POST localhost:9001/admin/reset` (also `:9002`, `:9003`).
