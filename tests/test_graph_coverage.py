"""Graph coverage: booking lifecycle state graph.

Each test travels one edge (E1-E6) of the booking state graph
documented in docs/graph-coverage.md, and checks both the booking
status and the seat status after the transition.
"""

import pytest

from app.domain.enums import BookingStatus, SeatStatus
from app.domain.errors import PaymentFailedError, HoldExpired, InvalidTransition


def test_E1_hold_creates_held_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")

    assert booking.status == BookingStatus.HELD
    assert store.get_seat("flt-100-1A").status == SeatStatus.HELD


def test_E2_payment_ok_confirms_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")

    confirmed = service.confirm_booking(booking.id, "ok")

    assert confirmed.status == BookingStatus.CONFIRMED
    assert store.get_seat("flt-100-1A").status == SeatStatus.BOOKED


def test_E3_payment_declined_frees_seat(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")

    with pytest.raises(PaymentFailedError):
        service.confirm_booking(booking.id, "fail")

    assert store.get_booking(booking.id).status == BookingStatus.PAYMENT_FAILED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE


def test_E4_cancel_held_booking_frees_seat(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")

    cancelled = service.cancel_booking(booking.id)

    assert cancelled.status == BookingStatus.CANCELLED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE


def test_E5_cancel_confirmed_booking_frees_seat(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    confirmed = service.confirm_booking(booking.id, "ok")
    assert confirmed.status == BookingStatus.CONFIRMED

    cancelled = service.cancel_booking(booking.id)

    assert cancelled.status == BookingStatus.CANCELLED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE


def test_E6_hold_expires_after_15_minutes(service, store, clock):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")

    clock.advance(minutes=15)
    expired = service.get_booking(booking.id)

    assert expired.status == BookingStatus.EXPIRED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE



    

# Illegal transitions: confirm or cancel from a state that does not allow it.
# Each test reaches the state, tries the action, and checks nothing changed
 
 
def test_illegal_confirm_confirmed_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    confirmed = service.confirm_booking(booking.id, "ok")
    assert confirmed.status == BookingStatus.CONFIRMED
 
    with pytest.raises(InvalidTransition):
        service.confirm_booking(booking.id, "ok")
 
    assert store.get_booking(booking.id).status == BookingStatus.CONFIRMED
    assert store.get_seat("flt-100-1A").status == SeatStatus.BOOKED
 
 
def test_illegal_confirm_cancelled_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    service.cancel_booking(booking.id)
 
    with pytest.raises(InvalidTransition):
        service.confirm_booking(booking.id, "ok")
 
    assert store.get_booking(booking.id).status == BookingStatus.CANCELLED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE
 
 
def test_illegal_cancel_cancelled_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    cancelled = service.cancel_booking(booking.id)
    assert cancelled.status == BookingStatus.CANCELLED
 
    with pytest.raises(InvalidTransition):
        service.cancel_booking(booking.id)
 
    assert store.get_booking(booking.id).status == BookingStatus.CANCELLED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE
 
 
def test_illegal_confirm_payment_failed_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    with pytest.raises(PaymentFailedError):
        service.confirm_booking(booking.id, "fail")
 
    with pytest.raises(InvalidTransition):
        service.confirm_booking(booking.id, "ok")
 
    assert store.get_booking(booking.id).status == BookingStatus.PAYMENT_FAILED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE
 
 
def test_illegal_cancel_payment_failed_booking(service, store):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    with pytest.raises(PaymentFailedError):
        service.confirm_booking(booking.id, "fail")
 
    with pytest.raises(InvalidTransition):
        service.cancel_booking(booking.id)
 
    assert store.get_booking(booking.id).status == BookingStatus.PAYMENT_FAILED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE
 
 
def test_illegal_confirm_expired_booking(service, store, clock):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    clock.advance(minutes=15)
 
    with pytest.raises(HoldExpired):
        service.confirm_booking(booking.id, "ok")
 
    assert store.get_booking(booking.id).status == BookingStatus.EXPIRED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE
 
 
def test_illegal_cancel_expired_booking(service, store, clock):
    booking = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    clock.advance(minutes=15)
 
    with pytest.raises(HoldExpired):
        service.cancel_booking(booking.id)
 
    assert store.get_booking(booking.id).status == BookingStatus.EXPIRED
    assert store.get_seat("flt-100-1A").status == SeatStatus.AVAILABLE


# ---------------------------------------------------------------------------
# Seat lifecycle graph: edge-pair coverage.
# Each test hands the same seat from one passenger to another.
# ---------------------------------------------------------------------------

#held -> available(payment failed) -> available -> head
def test_S4_S1_failed_payment_then_another_passenger_holds(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com") #both booking id and status stored in ada
    with pytest.raises(PaymentFailedError):
        service.confirm_booking(ada.id, "fail")            # S4: seat freed

    bob = service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")  # S1

    seat = store.get_seat("flt-100-1A") #If seat wasn't freed properly, this line would raise SeatUnavailable
    assert bob.status == BookingStatus.HELD
    assert seat.status == SeatStatus.HELD
    assert seat.booking_id == bob.id                       # the seat belongs to Bob now

    paid = service.confirm_booking(bob.id, "ok")            # S2: Bob pays
    assert paid.status == BookingStatus.CONFIRMED
    assert store.get_seat("flt-100-1A").booking_id == bob.id



# HELD -> available (cancelled) -> available -> held
def test_S3_S1_cancelled_hold_then_another_passenger_holds(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    service.cancel_booking(ada.id)                          # S3: cancelled seat freed

    bob = service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")  # S1

    seat = store.get_seat("flt-100-1A")
    assert bob.status == BookingStatus.HELD
    assert seat.status == SeatStatus.HELD
    assert seat.booking_id == bob.id

    paid = service.confirm_booking(bob.id, "ok")            # S2: Bob pays
    assert paid.status == BookingStatus.CONFIRMED
    assert store.get_seat("flt-100-1A").booking_id == bob.id


#HELD -> available(expired) ->available -> HELD
def test_S5_S1_expired_hold_then_another_passenger_holds(service, store, clock):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    clock.advance(minutes=15)                               # S5: Ada's hold runs out

    bob = service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")  # S1, also triggers the expiry

    seat = store.get_seat("flt-100-1A")
    assert bob.status == BookingStatus.HELD
    assert seat.status == SeatStatus.HELD
    assert seat.booking_id == bob.id
    assert store.get_booking(ada.id).status == BookingStatus.EXPIRED   # Ada's booking really expired

    paid = service.confirm_booking(bob.id, "ok")            # S2: Bob pays
    assert paid.status == BookingStatus.CONFIRMED
    assert store.get_seat("flt-100-1A").booking_id == bob.id


#booked -> avaialble (cancel after paying) -> available -> held
def test_S6_S1_cancelled_after_paying_then_another_passenger_holds(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com") #S6
    service.confirm_booking(ada.id, "ok")                   # S2: seat booked
    service.cancel_booking(ada.id)                          # S6: seat freed

    bob = service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")

    seat = store.get_seat("flt-100-1A")
    assert bob.status == BookingStatus.HELD
    assert seat.status == SeatStatus.HELD
    assert seat.booking_id == bob.id

    paid = service.confirm_booking(bob.id, "ok")            # S2: Bob pays
    assert paid.status == BookingStatus.CONFIRMED
    assert store.get_seat("flt-100-1A").booking_id == bob.id

#extra test to test a different edge scenario
def test_old_expired_booking_cannot_take_seat_back(service, store, clock):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    clock.advance(minutes=15)                               # Ada's hold runs out
    bob = service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")

    with pytest.raises(HoldExpired):                        # Ada comes back and tries to pay
        service.confirm_booking(ada.id, "ok")

    seat = store.get_seat("flt-100-1A")
    assert seat.status == SeatStatus.HELD
    assert seat.booking_id == bob.id                        # still Bob's seat
    assert store.get_booking(ada.id).status == BookingStatus.EXPIRED