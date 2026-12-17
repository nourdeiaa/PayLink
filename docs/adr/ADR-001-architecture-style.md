# ADR-001: Architecture style

Status: accepted · Deciders: Mariam (architecture lead), Aya, Nour

## Context
PayLink must be correct with money, easy to extend with new billers, and ready for the busiest day of the month.
The team has three people and three weeks. The brief asks for a layered or hexagonal modular monolith that is
later evolved (Notifications and Reconciliation) to an event-driven style.

## Options considered
| | A. Plain layered monolith | B. Modular monolith (chosen) | C. Microservices |
|---|---|---|---|
| Money consistency (hold + ledger + state in one DB transaction) | Easy | **Easy**: modules share one transaction | Hard: needs sagas, 2-phase commit or compensation for every payment step |
| Boundaries between modules | None; drift into a big ball of mud | **Packages with a public service interface, enforced by tests** | Network boundaries |
| Operational cost for 3 people | Low | **Low**: one image, one database, one extra worker process | High: 8 services, service discovery, distributed tracing |
| Adding a biller | Touches many files | **One adapter + one registry line + configuration** | One new service, still needs registration |
| Scaling | Whole app | Whole app (stateless API, scale workers); modules can be split later | Per service |
| Failure isolation | Poor | Biller outages isolated by adapters/timeouts; DB is a shared dependency | Best |

## Decision
**B: modular monolith.** Each module is a package (`wallet`, `catalog`, `payments`, `billers`, `fees`, `fraud`,
`notifications`, `reconciliation`, ...) with its own models, service functions and tests. The HTTP layer
(`app/api`) is thin and holds no business rules. The API is stateless, so several uvicorn workers can run in parallel.
Notifications and Reconciliation run in a separate **worker process built from the same image** (see ADR-002).

Rules enforced by `tests/test_events_and_architecture.py`:
* only `billers/` may know biller-specific code;
* `payments` never imports `notifications` or `reconciliation`;
* low-level modules (`wallet`, `catalog`, `audit`, `config`, `events`) never import business modules.

## Consequences
* (+) A payment is atomic where it must be: hold, ledger entries, audit rows and state change commit together.
* (+) A module can be extracted into a service later: its only coupling is a function interface or an event.
* (−) One database is a single point of failure and a shared scaling limit (see quality analysis).
* (−) Discipline is needed to keep boundaries; the architecture tests are the safeguard.
