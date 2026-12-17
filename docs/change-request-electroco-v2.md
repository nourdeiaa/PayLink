# Change request: ElectroCo API v2

ElectroCo announced a new API version: field names change, amounts move from pounds to piasters, and every request
must be signed. The architecture must absorb this by changing **only the ElectroCo integration**.

## What v2 changes (implemented)
| Aspect | v1 | v2 |
|---|---|---|
| Endpoints | `/v1/inquiry`, `/v1/pay` | `/v2/bills/lookup`, `/v2/payments` |
| Fields | `meter_number`, `reference`, `amount` ("350.00") | `meterNo`, `paymentRef`, `amountPiasters` (35000) |
| Result | `status: paid/refused` | `result: PAID/REFUSED`, `errorCode`, `errorMessage` |
| Security | none | `X-Signature` = HMAC-SHA256 of the raw body with a shared secret |

## Files changed
| File | Change | Why it is allowed to change |
|---|---|---|
| `app/modules/billers/electroco_v2.py` | **new**: the v2 adapter (piasters conversion, signing) | the ElectroCo integration |
| `app/modules/billers/electroco.py` | **new**: picks the v1 or v2 adapter from `ELECTROCO_API_VERSION` | the ElectroCo integration |
| `app/modules/billers/factory.py` | one line: `"ELECTROCO": electroco.build` (was the v1 adapter) | the integration registry |
| `app/config.py` | two settings: `electroco_api_version`, `electroco_secret` | configuration |
| `docker-compose.yml` | environment variables for version and secret | configuration |
| `mock_billers/electroco/main.py` | `/v2` routes with signature check | the mock of the biller |
| `tests/test_billers.py` | v1/v2 tests | tests |

## Files that did **not** change
`wallet`, `catalog`, `payments`, `fees`, `fraud`, `notifications`, `reconciliation`, `support`, `reports`, `audit`,
`config`, `events`, `retry`, `app/api`, the migrations and the database schema.

## Proof
1. **Automated:** `test_electroco_payments_work_with_either_api_version` runs the same inquiry and payment through v1 and v2
   against the same unchanged modules; `test_only_the_billers_module_knows_biller_specific_code` fails if any module outside
   `billers/` mentions an adapter.
2. **Git (do this in your repository, it is the evidence the brief asks for):**
   ```bash
   git tag before-electroco-v2 <commit that contains only the v1 adapter>
   git diff --stat before-electroco-v2..HEAD -- app/ mock_billers/ docker-compose.yml
   ```
   The output must list only the files in the table above. Paste it into the final report.
3. **Switching back:** set `ELECTROCO_API_VERSION=v1` and restart; nothing else changes.
