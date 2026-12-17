# PayLink REST API

36 endpoints, documented with OpenAPI. Interactive documentation: `http://localhost:8000/docs`.

Customer registration (`POST /customers`) accepts an optional `email` field. If present, the customer receives email notifications in addition to SMS and push. Authentication is simulated with two headers: `X-Role` (customer, agent, admin, support) and `X-Actor-Id`. Payments require an `Idempotency-Key` header.

| Module | Method | Path | Notes |
|---|---|---|---|
| Accounts and Wallet | GET | `/agents/{agent_id}/wallet` | Agent Wallet |
| Accounts and Wallet | GET | `/customers/{customer_id}` | Get Customer |
| Accounts and Wallet | GET | `/customers/{customer_id}/transactions` | Customer Transactions |
| Accounts and Wallet | GET | `/customers/{customer_id}/wallet` | FR-3: available and held balance, computed from the ledger. |
| Accounts and Wallet | POST | `/admin/agents` | Create Agent |
| Accounts and Wallet | POST | `/admin/customers/{customer_id}/verification` | FR-2: an administrator upgrades a customer to VERIFIED (daily limit 30,000 EGP). |
| Accounts and Wallet | POST | `/customers` | FR-1: register with BASIC verification; optional `email` enables email notifications. |
| Accounts and Wallet | POST | `/customers/{customer_id}/topups` | FR-4: simulated card top-up, or cash handed to an agent. |
| Biller Catalog | GET | `/billers` | FR-7: active billers with the input fields each service needs. |
| Biller Catalog | GET | `/billers/{biller_id}/services` | Biller Services |
| Biller Catalog | PATCH | `/admin/billers/{biller_id}` | FR-6: edit or disable a biller. |
| Biller Catalog | PATCH | `/admin/services/{service_id}` | Update Service |
| Biller Catalog | POST | `/admin/billers` | FR-6: add a biller. |
| Biller Catalog | POST | `/admin/billers/{biller_id}/services` | Create Service |
| Biller Integration | POST | `/callbacks/topupnet` | FR-14: asynchronous result from TopUpNet. A repeated callback is ignored and logged. |
| Fees and Commissions | GET | `/admin/fee-rules` | List Fee Rules |
| Fees and Commissions | POST | `/admin/fee-rules` | Configure the fee of a new service (needed when a biller is added). |
| Fees and Commissions | POST | `/admin/promotions` | Fee 0 for one biller between two dates. |
| Fees and Commissions | PUT | `/admin/fee-rules/{rule_id}` | FR-24: change a fee without redeploying. |
| Notifications | GET | `/notifications` | List Notifications |
| Operations | GET | `/` | Home |
| Operations | GET | `/admin/config` | Get Config |
| Operations | GET | `/health` | Health |
| Operations | POST | `/admin/jobs/run` | Deliver pending events and run due retry jobs now (the worker does this every second). |
| Operations | PUT | `/admin/config/{key}` | FR-24: change limits, timeouts, retry delays ... effective on the next request. |
| Payment Processing | GET | `/payments/{reference}` | Get Payment |
| Payment Processing | POST | `/agents/{agent_id}/payments` | FR-17: an agent pays on behalf of a customer and earns a commission on completion. |
| Payment Processing | POST | `/payments` | FR-9/FR-10: pay from the wallet. The same Idempotency-Key always returns the first result. |
| Payment Processing | POST | `/payments/inquiry` | FR-8: ask the biller what is owed; returns amount, fee and total before paying. |
| Reconciliation | GET | `/reconciliation/reports` | Reconciliation Report |
| Reconciliation | POST | `/reconciliation/settlements` | FR-26: upload a biller's settlement file (CSV: reference,amount). Processing is event-driven. |
| Reports | GET | `/admin/reports/daily` | FR-28: totals, fees earned, commissions paid and failures per biller. |
| Support | GET | `/support/payments/{reference}` | FR-20: a payment with its complete history, notifications, callbacks and refunds. |
| Support | POST | `/refunds` | FR-27: a customer asks for a refund of a completed payment. |
| Support | POST | `/support/accounts/{customer_id}/block` | FR-21 |
| Support | POST | `/support/accounts/{customer_id}/unblock` | Unblock Account |
| Support | POST | `/support/refunds/{refund_id}/approve` | Approve Refund |
| Support | POST | `/support/refunds/{refund_id}/reject` | Reject Refund |
