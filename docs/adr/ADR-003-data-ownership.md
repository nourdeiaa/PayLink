# ADR-003: Who owns which data

Status: accepted

## Context
One PostgreSQL database holds all state. Without rules, every module would read and write every table and the
module boundaries of ADR-001 would be fiction.

## Options considered
| | Shared tables, free access | One schema, **single owner per table** (chosen) | Database per module |
|---|---|---|---|
| Transactions across modules | Easy | **Easy** (same database) | Needs sagas |
| Coupling | Very high | **Controlled: other modules use the owner's service functions** | Lowest |
| Operational cost | Low | **Low** | High |
| Reporting queries | Easy | Easy (read-only joins are allowed in `reports`) | Hard |

## Decision
Every table has exactly one owning module. Only the owner inserts, updates or deletes rows; other modules call the
owner's service functions. Read-only reporting joins are allowed only in `reports` and `support`.

| Module | Tables owned |
|---|---|
| wallet | `customers`, `agents`, `wallets`, `ledger_entries`, `topups`, `holds` |
| catalog | `billers`, `services`, `service_fields` |
| payments | `payments`, `payment_events`, `biller_callbacks` |
| fees | `fee_rules`, `commissions` |
| notifications | `notifications` |
| reconciliation | `settlement_files`, `settlement_records`, `reconciliation_differences` |
| support | `refund_requests` |
| audit | `audit_logs` |
| config | `system_config` |
| events | `event_outbox` |
| retry | `retry_jobs` |

Design rules that follow from the brief and are enforced in code:
* **Ledger:** a balance is `SUM(ledger_entries.amount)` per bucket (`AVAILABLE`, `HELD`); there is no balance column
  to overwrite. A hold moves money from one bucket to the other; capture and release close it.
* **Money** is `NUMERIC(14,2)` in the database and `Decimal` in code; `money()` rejects floats.
* **Idempotency:** `UNIQUE (customer_id, idempotency_key)` on `payments` makes a duplicate request return the first result,
  even when two identical requests arrive at the same instant.
* **Snapshot:** `payments` stores `biller_code`, `fee` and the request fields as they were at payment time.
* **Audit:** every ledger entry writes an `audit_logs` row in the same transaction (NFR-5), checked by a test.
* **Migrations:** only Alembic changes the schema; a test builds the schema from the migrations and compares it with the models.

## Consequences
* (+) A module's data can move to its own database later by replacing its service-function calls.
* (−) The `ledger_entries.payment_id` and `holds.payment_id` foreign keys point at a table owned by `payments`;
  this is a deliberate, documented coupling to keep referential integrity.
