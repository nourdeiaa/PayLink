# ADR-002: How modules communicate

Status: accepted

## Context
Two kinds of interaction exist. The **money path** (fraud, fee, hold, biller call, capture) must be consistent and
immediate. The **side effects** (SMS and push, reconciliation) must never delay or break a payment, must not be
lost if the process dies, and must tolerate a failing provider.

## Options considered
| | Direct calls | In-process observer | Message broker (RabbitMQ) | Transactional outbox + worker (chosen for side effects) |
|---|---|---|---|---|
| Consistent with the DB change | Yes | No: event lost if the process crashes after commit | No without an outbox: dual write problem | **Yes: event row commits with the payment** |
| Payment latency affected by the subscriber | Yes | Yes | No | **No** (worker process, `EVENT_DISPATCH=worker`) |
| Survives crash / restart | n/a | No | Yes | **Yes: unprocessed rows stay in `event_outbox`** |
| New infrastructure | None | None | Broker container, client library, ops | **None** (PostgreSQL only) |
| Multiple consumers | n/a | Yes | Yes | Yes (`SKIP LOCKED` lets several workers run) |
| Ordering and delivery | n/a | n/a | Per queue | In id order, at-least-once |

## Decision
* **Money path: direct function calls in one process**, one database transaction per step. Fee, fraud, wallet and
  biller integration are called synchronously by Payment Processing.
* **Notifications and Reconciliation: events.** Payment Processing publishes `PaymentCompleted` and `PaymentFailed`;
  Reconciliation is triggered by `SettlementUploaded`. `publish()` writes an `event_outbox` row in the *same
  transaction* as the business change. `dispatch_pending()` delivers rows to subscribers using
  `SELECT ... FOR UPDATE SKIP LOCKED`, one transaction per event, failing subscribers are recorded and never block others.
* In production (compose) `EVENT_DISPATCH=worker`: the API only writes the outbox row and the **`worker` container**
  delivers events and runs retry jobs. Tests use `inline` so results are visible immediately.
* Delivery is at-least-once: if any subscriber fails, successful subscribers may receive the event again on the next pass. Subscribers must be idempotent; the notification handler checks for existing notifications and reconciliation ignores files already processed.

## Why not RabbitMQ now
It adds a second stateful system and still needs the outbox to avoid losing events between commit and publish.
The outbox already gives durability, decoupling and a separate consumer process. Only the *delivery mechanism*
(`dispatch_pending`) would change to feed a broker, which is a localised change: publishers and subscribers do not
know how events travel.

## Consequences
* (+) Hard case #5: a dead SMS provider cannot affect a payment.
* (+) Hard case #6: duplicate biller callbacks are absorbed by the callback log and the locked state machine.
* (−) Notifications are eventually consistent (about one second with the worker loop).
* (−) The worker polls; a broker would push. Acceptable at this scale.
