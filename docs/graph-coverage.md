# Graph coverage

This note models the booking lifecycle as a state graph and maps each edge to a
pytest test in `tests/test_graph_coverage.py`. The interface under test is
`BookingService` (`app/services/booking_service.py`).

## Booking lifecycle graph

```mermaid
stateDiagram-v2
    [*] --> HELD: E1 hold_seat
    HELD --> CONFIRMED: E2 confirm, payment ok
    HELD --> PAYMENT_FAILED: E3 confirm, payment declined
    HELD --> CANCELLED: E4 cancel
    CONFIRMED --> CANCELLED: E5 cancel
    HELD --> EXPIRED: E6 15 minutes pass
```

- Nodes: START, HELD, CONFIRMED, PAYMENT_FAILED, CANCELLED, EXPIRED
- Initial node: START
- Final nodes: CONFIRMED, PAYMENT_FAILED, CANCELLED, EXPIRED

## Edges

| Edge | From → To | What causes it | Code (`booking_service.py`) |
| --- | --- | --- | --- |
| E1 | START → HELD | `hold_seat` on a free seat | `hold_seat`, `status=BookingStatus.HELD` |
| E2 | HELD → CONFIRMED | `confirm_booking` with a working token (`ok`) | `confirm_booking`, `status=BookingStatus.CONFIRMED` |
| E3 | HELD → PAYMENT_FAILED | `confirm_booking` with a decline token (`fail`) | `confirm_booking`, `status=BookingStatus.PAYMENT_FAILED` |
| E4 | HELD → CANCELLED | `cancel_booking` before paying | `cancel_booking`, `status=BookingStatus.CANCELLED` |
| E5 | CONFIRMED → CANCELLED | `cancel_booking` after paying | `cancel_booking`, `status=BookingStatus.CANCELLED` |
| E6 | HELD → EXPIRED | any service call once the 15-minute deadline is reached | `_expire_elapsed`, `status=BookingStatus.EXPIRED` |

## Edge coverage

Every edge is travelled by at least one test. Each test checks both the
booking status and the seat status after the transition.

| Edge | Test | Booking after | Seat after |
| --- | --- | --- | --- |
| E1 | `test_E1_hold_creates_held_booking` | HELD | HELD |
| E2 | `test_E2_payment_ok_confirms_booking` | CONFIRMED | BOOKED |
| E3 | `test_E3_payment_declined_frees_seat` | PAYMENT_FAILED | AVAILABLE |
| E4 | `test_E4_cancel_held_booking_frees_seat` | CANCELLED | AVAILABLE |
| E5 | `test_E5_cancel_confirmed_booking_frees_seat` | CANCELLED | AVAILABLE |
| E6 | `test_E6_hold_expires_after_15_minutes` | EXPIRED | AVAILABLE |

## Notes

- Nothing expires on a timer; a held booking becomes EXPIRED
  the next time any service method runs after `expires_at`. E6 therefore
  advances the fake clock and then calls `get_booking` to trigger it.
- A hold is expired when `now == expires_at` (the rule is `expires_at > now`),
  so E6 advances exactly 15 minutes.
- Payment is simulated. The tokens `fail`, `declined` and `insufficient_funds`
  are declined; any other non-empty token succeeds.

## Illegal transitions

Edges that must not exist. For every state, both actions that move a booking
(`confirm_booking` and `cancel_booking`) were tried. Seven combinations must be
rejected. Each test reaches the state, attempts the action, expects the error,
and then checks that neither the booking nor the seat changed.

| From state | `confirm_booking` | `cancel_booking` |
| --- | --- | --- |
| CONFIRMED | `InvalidTransition`: `test_illegal_confirm_confirmed_booking` | allowed (E5) |
| CANCELLED | `InvalidTransition`: `test_illegal_confirm_cancelled_booking` | `InvalidTransition`: `test_illegal_cancel_cancelled_booking` |
| PAYMENT_FAILED | `InvalidTransition`: `test_illegal_confirm_payment_failed_booking` | `InvalidTransition`: `test_illegal_cancel_payment_failed_booking` |
| EXPIRED | `HoldExpired`: `test_illegal_confirm_expired_booking` | `HoldExpired`: `test_illegal_cancel_expired_booking` |


## Seat lifecycle graph

A booking is used once and then ends, but a seat is reused by many passengers.
Its graph loops back to AVAILABLE, so a seat can pass from one passenger to the
next. The booking tests above all use one passenger on a fresh seat, so they
never test this handover. The seat graph is used to test it.

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE
    AVAILABLE --> HELD: S1 hold
    HELD --> BOOKED: S2 payment ok
    HELD --> AVAILABLE: S3 cancel
    HELD --> AVAILABLE: S4 payment declined
    HELD --> AVAILABLE: S5 hold expires
    BOOKED --> AVAILABLE: S6 cancel after paying
```

| Edge | From → To | What causes it |
| --- | --- | --- |
| S1 | AVAILABLE → HELD | `hold_seat` |
| S2 | HELD → BOOKED | `confirm_booking`, payment ok |
| S3 | HELD → AVAILABLE | `cancel_booking` on a held booking |
| S4 | HELD → AVAILABLE | `confirm_booking`, payment declined |
| S5 | HELD → AVAILABLE | hold reaches its deadline |
| S6 | BOOKED → AVAILABLE | `cancel_booking` on a confirmed booking |

S3, S4 and S5 all go from HELD to AVAILABLE, but they are kept as separate
edges because each one frees the seat through a different code path.

## Edge-pair coverage

An edge pair is two edges where the first ends at the state the second starts
from. The seat graph has nine edge pairs.

| Pair | Path | Passengers | Covered by |
| --- | --- | --- | --- |
| S1, S2 | hold, then pay | one | `test_E2_payment_ok_confirms_booking` |
| S1, S3 | hold, then cancel | one | `test_E4_cancel_held_booking_frees_seat` |
| S1, S4 | hold, then payment declined | one | `test_E3_payment_declined_frees_seat` |
| S1, S5 | hold, then expire | one | `test_E6_hold_expires_after_15_minutes` |
| S2, S6 | pay, then cancel | one | `test_E5_cancel_confirmed_booking_frees_seat` |
| S3, S1 | Ada cancels, Bob holds | two | `test_S3_S1_cancelled_hold_then_another_passenger_holds` |
| S4, S1 | Ada's payment declined, Bob holds | two | `test_S4_S1_failed_payment_then_another_passenger_holds` |
| S5, S1 | Ada's hold expires, Bob holds | two | `test_S5_S1_expired_hold_then_another_passenger_holds` |
| S6, S1 | Ada cancels after paying, Bob holds | two | `test_S6_S1_cancelled_after_paying_then_another_passenger_holds` |

The first five pairs involve one passenger and were already travelled by the
booking edge tests. The last four are the handover pairs, where the seat passes
from Ada to Bob. Each handover test checks that Bob's booking is held, that the
seat is held, and that the seat's `booking_id` points to Bob's booking.

## Beyond edge pairs

Edge-pair coverage only requires the seat to reach Bob. It does not require Bob
to finish booking it. A fault could let Bob hold the seat but fail when he pays,
for example if the handover left the seat still linked to Ada's booking. To
cover this, each handover test was extended by one step: Bob also pays, and the
test checks that his booking is confirmed and the seat still belongs to him.
These are three-edge paths (for example S4, S1, S2). They are not prime paths,
since they visit HELD twice, so we do not claim prime path coverage.

One more test checks that a passenger's old booking cannot take a seat back.
In `test_old_expired_booking_cannot_take_seat_back`, Ada's hold expires, Bob
holds the seat, and Ada then tries to pay for her old booking. The payment is
rejected with `HoldExpired`, and the seat still belongs to Bob.

## Summary

| Criterion | Test requirements | Covered |
| --- | --- | --- |
| Booking graph: node coverage | 5 states | 5 |
| Booking graph: edge coverage | 6 edges | 6 |
| Booking graph: illegal transitions | 7 | 7 |
| Seat graph: edge coverage | 6 edges | 6 |
| Seat graph: edge-pair coverage | 9 pairs | 9 |

All 18 tests are in `tests/test_graph_coverage.py`.