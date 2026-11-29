# Logic coverage (CACC)

This note records the logic coverage tests in `tests/test_logic_coverage.py`.
We applied Correlated Active Clause Coverage (CACC) to four predicates that
decide whether the booking system is allowed to change state.

## Approach

A predicate is a condition made of several clauses joined with `and` / `or`.
For each clause, CACC needs a pair of tests where that clause is true in one
test and false in the other, and the result of the whole predicate is
different. The clause then "determines" the result, which shows it actually
matters. If the clause were deleted or written wrongly, one test in its pair
would fail.

To make one clause determine the result:

- in an `or`, the other clauses are set to false
- in an `and`, the other clauses are set to true

We kept the other clauses the same within each pair. Tests are shared between
pairs where possible, so a predicate with n clauses needs about n + 1 tests.

Some clauses only decide the result in states that normal use never creates,
such as a seat marked available that is still attached to a booking. These
clauses are safety nets. To test them, the test edits the seat directly
through the store before calling the service.

## P1: is a reservation still active?

`app/domain/rules.py`, `is_active_reservation`

```python
status == CONFIRMED or (status == HELD and expires_at is not None and expires_at > now)
```

Clauses: **a** = confirmed, **b** = held, **c** = has a deadline,
**d** = deadline not passed. Predicate: `a or (b and c and d)`.

Used by the expiry sweep and by the duplicate-reservation check in `hold_seat`.
Tested by calling the function directly (deadline 12:15).

| Test | Status | Deadline | Now | Result |
| --- | --- | --- | --- | --- |
| T1 | HELD | 12:15 | 12:00 | True |
| T2 | HELD | 12:15 | 12:15 | False |
| T3 | HELD | none | 12:00 | False |
| T4 | CANCELLED | 12:15 | 12:00 | False |
| T5 | CONFIRMED | 12:15 | 12:00 | True |

| Clause | Pair | Other clauses |
| --- | --- | --- |
| a (confirmed) | T5, T4 | b and c and d false (not held) |
| b (held) | T1, T4 | a false; c, d true |
| c (has deadline) | T1, T3 | a false; b, d true |
| d (deadline not passed) | T1, T2 | a false; b, c true |

Infeasible: a and b cannot both be true, since a booking has one status.

## P2: is the seat taken? (`hold_seat`)

`app/services/booking_service.py`, `hold_seat`

```python
if seat.status != SeatStatus.AVAILABLE or seat.booking_id is not None:
    raise SeatUnavailable(seat_id)
```

Clauses: **x** = seat not available, **y** = seat has a booking attached.

| Test | Seat marked | Booking attached | Result |
| --- | --- | --- | --- |
| T1 | AVAILABLE | no | hold succeeds |
| T2 | HELD | no | `SeatUnavailable` |
| T3 | AVAILABLE | yes (`other`) | `SeatUnavailable` |

| Clause | Pair |
| --- | --- |
| x (not available) | T1, T2 |
| y (booking attached) | T1, T3 |

T2 and T3 are states normal use does not create. Clause y is a safety net:
it stops a seat that is marked available but still owned by a booking from
being taken by someone else.

## P3: is the seat still this booking's? (`confirm_booking`)

`app/services/booking_service.py`, `confirm_booking`

```python
if seat is None or seat.booking_id != booking.id or seat.status != SeatStatus.HELD:
    raise InvalidTransition(...)
```

Clauses: **p** = seat missing, **q** = seat belongs to another booking,
**r** = seat not held. The passenger holds the seat first, then the seat is
changed, then the passenger tries to pay.

| Test | Seat belongs to | Seat marked | Result |
| --- | --- | --- | --- |
| T1 | this booking | HELD | payment succeeds |
| T3 | another booking (`other`) | HELD | `InvalidTransition` |
| T4 | this booking | AVAILABLE | `InvalidTransition` |

| Clause | Pair |
| --- | --- |
| p (seat missing) | infeasible |
| q (another booking) | T1, T3 |
| r (not held) | T1, T4 |

Infeasible: `bookings.seat_id` must reference an existing seat, so a booking
whose seat does not exist cannot be created, and p cannot be made true.

## P4: should the seat be freed? (`_release_seat`)

`app/services/booking_service.py`, `_release_seat`

```python
if seat is None or seat.booking_id != booking.id:
    return
```

Clauses: **p** = seat missing, **q** = seat belongs to another booking.
`_release_seat` is internal, so it is tested through `cancel_booking`.

| Test | Seat belongs to | After cancel |
| --- | --- | --- |
| T1 | this booking | seat AVAILABLE, no booking |
| T2 | another booking (`other`) | seat unchanged, still `other` |

| Clause | Pair |
| --- | --- |
| p (seat missing) | infeasible (same reason as P3) |
| q (another booking) | T1, T2 |

Clause q stops a passenger's old booking from freeing a seat that now belongs
to someone else.

## Summary

| Predicate | Clauses | Pairs tested | Infeasible | Tests |
| --- | --- | --- | --- | --- |
| P1 active reservation | 4 | 4 | a and b both true | 5 |
| P2 seat taken (hold) | 2 | 2 | none | 3 |
| P3 seat still this booking's (pay) | 3 | 2 | p | 3 |
| P4 free the seat (release) | 2 | 1 | p | 2 |
| **Total** | **11** | **9** | | **13** |

All 13 tests are in `tests/test_logic_coverage.py`. Every feasible clause has a
CACC pair.