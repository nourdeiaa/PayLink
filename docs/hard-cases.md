# The eight hard cases and the tests that prove them

| # | Situation (brief section 2.7) | Required outcome | Test (`tests/test_hard_cases.py`) |
|---|---|---|---|
| 1 | The app sends the same payment twice | One payment, one charge; the second request returns the first result | `test_case1_same_payment_sent_twice_is_charged_once`, `..._concurrent_duplicates_create_one_payment`, `..._same_key_with_a_different_request_is_refused` |
| 2 | ElectroCo takes 12 s | Unknown, customer told it is being processed, money stays held | `test_case2_slow_electroco_makes_the_payment_unknown_and_keeps_the_money_held`, `..._resolved_by_the_retry_schedule`, `..._retries_run_after_1_5_and_15_minutes_then_wait_for_reconciliation` (timeout scaled 10 s/12 s to 1 s/3 s; the default of 10 s is asserted) |
| 3 | AquaCo refuses with an error code | Failed, hold released, SMS with a clear reason | `test_case3_aquaco_refusal_fails_the_payment_releases_the_hold_and_sends_a_clear_sms` |
| 4 | Two payments at the same moment, balance covers one | One succeeds, the other Rejected, balance never negative | `test_case4_two_simultaneous_payments_when_the_balance_covers_one`, `..._stress_ten_payments_one_winner_balance_never_negative` |
| 5 | SMS provider down at completion | Payment completes; SMS retried then undelivered | `test_case5_sms_provider_down_payment_still_completes_sms_retried_then_undelivered`, `..._sms_recovers_during_the_retries` |
| 6 | TopUpNet calls back twice with success | Completes once; second ignored and logged | `test_case6_topupnet_callback_twice_completes_once_second_is_ignored_and_logged` (real HTTP callbacks from the mock), `..._failed_callback_refunds_and_unknown_reference_is_404` |
| 7 | Settlement lists a payment PayLink has as Failed | Difference flagged for support | `test_case7_settlement_lists_a_payment_paylink_has_as_failed` |
| 8 | A new biller must be added | Only an integration and configuration | `test_case8_a_new_biller_needs_only_an_adapter_and_configuration` |

Run only these: `pytest tests/test_hard_cases.py`.
