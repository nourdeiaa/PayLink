# Design patterns

Seven patterns are applied, each for a concrete problem (the brief asks for at least five).

| Pattern | Module | Folder / files | Tests | Owner |
|---|---|---|---|---|
| [State](state.md) | Payment Processing | `app/modules/payments/states.py` | see note | Mariam |
| [Adapter](adapter.md) | Biller Integration | `app/modules/billers/base.py` | see note | Mariam |
| [Factory](factory.md) | Biller Integration | `app/modules/billers/factory.py` | see note | Mariam |
| [Strategy](strategy.md) | Fees and Commissions | `app/modules/fees/strategies.py` | see note | Nour |
| [Chain of Responsibility](chain-of-responsibility.md) | Fraud Checks | `app/modules/fraud/chain.py` | see note | Nour |
| [Observer](observer.md) | Notifications | `app/modules/events/service.py` | see note | Nour |
| [Command](command.md) | Retries (Retry runner) | `app/modules/retry/service.py` | see note | Aya |

## Mapping pattern to repository folders

| Pattern | Folders |
|---|---|
| State | app/modules/payments/states.py (classes), app/modules/payments/service.py::transition (the only place status changes) |
| Adapter | app/modules/billers/base.py (interface), electroco_v1.py, electroco_v2.py, aquaco.py, topupnet.py |
| Factory | app/modules/billers/factory.py (REGISTRY, create, register), app/modules/billers/electroco.py (version selection) |
| Strategy | app/modules/fees/strategies.py (FixedFee, PercentFee, TieredFee, NoFee, strategy_for), app/modules/fees/service.py::calculate |
| Chain of Responsibility | app/modules/fraud/chain.py (Rule, BlockedAccountRule, SingleLimitRule, DailyLimitRule, VelocityRule, build_chain) |
| Observer | app/modules/events/service.py (subscribe, publish, dispatch_pending), app/modules/notifications/handlers.py (observers), app/bootstrap.py (wiring) |
| Command | app/modules/retry/service.py (Command, register, schedule, run_due), app/modules/payments/commands.py (RequeryPaymentCommand), app/modules/notifications/commands.py (RetryNotificationCommand) |

The repository contains seven pattern implementations, and each note carries the problem, the code the pattern replaces, the AI review prompt and answer, our critique of the answer, the final code and the tests that verify it.

Two honest limits, stated here and in the report (section 3):

* **The "code before" in each note is illustrative.** No commit in this repository contains a pre-pattern version of these
  modules: they were introduced complete, and the repository was reset once (`cd23342`) and the code restored in `dc7f3b3`.
  The snippet shows the shape the pattern replaces; it is not presented as our earlier code.
* **The review records are dated 16 December 2026** and were prepared against the source files named in each prompt, not
  as prompts a student sent in November. Each note says so, and `docs/prompt-log.md` marks them as contemporaneous with
  that review session.
