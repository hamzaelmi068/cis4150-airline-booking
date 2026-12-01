# Defect injection results

Baseline: 76 tests, all passing. Caught 11 of 12 defects.

| ID | Defect | Result | Failing tests | Caught by |
| --- | --- | --- | --- | --- |
| D1 | A declined payment does not release the seat | caught | 7 | API, Graph, ISP |
| D2 | Cancelling does not release the seat | caught | 9 | API, Graph, ISP, Logic |
| D3 | Expiry boundary off by one: a hold is still active at its deadline | caught | 11 | API, Graph, ISP, Logic |
| D4 | hold_seat no longer expires elapsed holds before checking the seat | caught | 2 | Graph |
| D5 | Releasing a seat does not check that the booking still owns it | caught | 2 | ISP, Logic |
| D6 | The service no longer checks for an existing active reservation | caught | 1 | ISP |
| D7 | Seat availability only checks the status, not the attached booking | caught | 1 | Logic |
| D8 | confirm_booking only rejects cancelled bookings, not every non-held status | missed | 0 | - |
| D9 | A booking whose payment failed can be cancelled | caught | 2 | Graph, ISP |
| D10 | confirm_booking no longer reports an expired hold as HoldExpired | caught | 4 | Graph, ISP |
| D11 | Decline tokens are compared case-sensitively, so FAIL is accepted | caught | 2 | ISP |
| D12 | Passenger name limit off by one: 80 characters is rejected | caught | 1 | ISP |

## Failing tests per defect

**D1** (caught)
- `test_api::test_http_booking_flow`
- `test_booking_service::test_decline_tokens_release_the_seat`
- `test_booking_service::test_non_positive_amount_is_a_payment_failure`
- `test_graph_coverage::test_E3_payment_declined_frees_seat`
- `test_graph_coverage::test_illegal_confirm_payment_failed_booking`
- `test_graph_coverage::test_illegal_cancel_payment_failed_booking`
- `test_graph_coverage::test_S4_S1_failed_payment_then_another_passenger_holds`

**D2** (caught)
- `test_api::test_http_booking_flow`
- `test_booking_service::test_cancel_hold_and_confirmed_booking`
- `test_graph_coverage::test_E4_cancel_held_booking_frees_seat`
- `test_graph_coverage::test_E5_cancel_confirmed_booking_frees_seat`
- `test_graph_coverage::test_illegal_confirm_cancelled_booking`
- `test_graph_coverage::test_illegal_cancel_cancelled_booking`
- `test_graph_coverage::test_S3_S1_cancelled_hold_then_another_passenger_holds`
- `test_graph_coverage::test_S6_S1_cancelled_after_paying_then_another_passenger_holds`
- `test_logic_coverage::test_P4_T1_cancel_frees_seat_owned_by_this_booking`

**D3** (caught)
- `test_api::test_get_booking_reports_expiry`
- `test_booking_service::test_expired_hold_is_not_charged`
- `test_booking_service::test_cancel_expired_or_failed_booking_is_rejected`
- `test_booking_service::test_get_booking_expires_lazily`
- `test_graph_coverage::test_E6_hold_expires_after_15_minutes`
- `test_graph_coverage::test_illegal_confirm_expired_booking`
- `test_graph_coverage::test_illegal_cancel_expired_booking`
- `test_graph_coverage::test_S5_S1_expired_hold_then_another_passenger_holds`
- `test_graph_coverage::test_old_expired_booking_cannot_take_seat_back`
- `test_logic_coverage::test_P1_d_false_hold_at_deadline_is_not_active`
- `test_rules::test_hold_is_inactive_at_expiry_boundary`

**D4** (caught)
- `test_graph_coverage::test_S5_S1_expired_hold_then_another_passenger_holds`
- `test_graph_coverage::test_old_expired_booking_cannot_take_seat_back`

**D5** (caught)
- `test_booking_service::test_expiry_does_not_release_a_seat_owned_by_another_booking`
- `test_logic_coverage::test_P4_T2_cancel_leaves_seat_owned_by_another_booking`

**D6** (caught)
- `test_booking_service::test_duplicate_passenger_wins_over_unavailable_seat`

**D7** (caught)
- `test_logic_coverage::test_P2_T3_available_seat_with_booking_attached_is_refused`

**D8** (missed)
- none

**D9** (caught)
- `test_booking_service::test_cancel_expired_or_failed_booking_is_rejected`
- `test_graph_coverage::test_illegal_cancel_payment_failed_booking`

**D10** (caught)
- `test_booking_service::test_expired_hold_is_not_charged`
- `test_booking_service::test_missing_expiry_is_treated_as_expired`
- `test_graph_coverage::test_illegal_confirm_expired_booking`
- `test_graph_coverage::test_old_expired_booking_cannot_take_seat_back`

**D11** (caught)
- `test_booking_service::test_decline_tokens_release_the_seat`
- `test_payment::test_decline_tokens_and_amount`

**D12** (caught)
- `test_isp_boundaries::test_passenger_name_accepts_80_and_rejects_81`
