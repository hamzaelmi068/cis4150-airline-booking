"""Logic coverage (CACC) for the booking rules.

P1: is_active_reservation in app/domain/rules.py
    a = confirmed, b = held, c = has deadline, d = deadline not passed
    rule: a or (b and c and d)
"""

from datetime import datetime, timezone
from app.domain.rules import is_active_reservation
from app.domain.enums import BookingStatus, SeatStatus
from app.domain.errors import InvalidTransition, SeatUnavailable
from dataclasses import replace
import pytest


NOON = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)
DEADLINE = datetime(2026, 11, 8, 12, 15, tzinfo=timezone.utc)


#The rule has a check: "has the deadline passed yet?" We want to prove that check does its job. 
# So we need two situations where everything is the same except the time,
def test_P1_d_true_hold_before_deadline_is_active():
    assert is_active_reservation(BookingStatus.HELD, DEADLINE, now=NOON) is True


def test_P1_d_false_hold_at_deadline_is_not_active():
    assert is_active_reservation(BookingStatus.HELD, DEADLINE, now=DEADLINE) is False


# a hold with a deadline and without. without one is considered not active

def test_hold_with_deadline_counts():
    assert is_active_reservation(BookingStatus.HELD, DEADLINE, now=NOON) is True


def test_hold_without_deadline_does_not_count():
    assert is_active_reservation(BookingStatus.HELD, None, now=NOON) is False


# tests confirmed vs not confirmed
def test_P1_T4_cancelled_does_not_count():
    assert is_active_reservation(BookingStatus.CANCELLED, DEADLINE, now=NOON) is False


def test_P1_T5_confirmed_counts():
    assert is_active_reservation(BookingStatus.CONFIRMED, DEADLINE, now=NOON) is True


# P2: hold_seat refuses the seat if
#     x = seat not available  or  y = seat has a booking attached

def test_P2_T1_available_seat_with_no_booking_can_be_held(service):
    bob = service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")
    assert bob.status == BookingStatus.HELD


def test_P2_T2_seat_marked_held_is_refused(service, store):
    seat = store.get_seat("flt-100-1A") #read seat 1A from the database, at the start of every test it's normal: AVAILABLE, no booking attached
    store.save_seat(replace(seat, status=SeatStatus.HELD, booking_id=None)) 

    with pytest.raises(SeatUnavailable):
        service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")


def test_P2_T3_available_seat_with_booking_attached_is_refused(service, store):
    seat = store.get_seat("flt-100-1A")
    store.save_seat(replace(seat, status=SeatStatus.AVAILABLE, booking_id="other")) ##replace() makes a copy of the seat, with those fields changed. Everything else stays same. so the copy is: marked AVAILABLE, but attached to a booking called "other".

    with pytest.raises(SeatUnavailable):
        service.hold_seat("flt-100", "flt-100-1A", "Bob", "bob@example.com")



# P3: confirm_booking refuses payment if
#     p = seat missing  or  q = seat belongs to another booking  or  r = seat not held
#     p is infeasible: bookings.seat_id must reference an existing seat.

def test_P3_T1_seat_still_held_by_this_booking_can_be_paid(service):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    paid = service.confirm_booking(ada.id, "ok")
    assert paid.status == BookingStatus.CONFIRMED

#here we are checking what happens if the seat id doesnt equal to ada in that case invalid transition and payment doesnt go  through
def test_P3_T3_seat_owned_by_another_booking_is_refused(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    seat = store.get_seat("flt-100-1A")
    store.save_seat(replace(seat, booking_id="other"))          # seat now someone else's

    with pytest.raises(InvalidTransition):
        service.confirm_booking(ada.id, "ok")

#here we are checking if the seat status isnt held but is avalaible that means payment doesnt go through too.
def test_P3_T4_seat_no_longer_held_is_refused(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    seat = store.get_seat("flt-100-1A")
    store.save_seat(replace(seat, status=SeatStatus.AVAILABLE))  # still Ada's, but marked free

    with pytest.raises(InvalidTransition):
        service.confirm_booking(ada.id, "ok")



# P4: _release_seat leaves the seat alone if
#     p = seat missing  or  q = seat belongs to another booking
#     p is infeasible for the same reason as in P3. Tested through cancel_booking.

def test_P4_T1_cancel_frees_seat_owned_by_this_booking(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    service.cancel_booking(ada.id)

    seat = store.get_seat("flt-100-1A")
    assert seat.status == SeatStatus.AVAILABLE
    assert seat.booking_id is None


def test_P4_T2_cancel_leaves_seat_owned_by_another_booking(service, store):
    ada = service.hold_seat("flt-100", "flt-100-1A", "Ada", "ada@example.com")
    seat = store.get_seat("flt-100-1A")
    store.save_seat(replace(seat, booking_id="other"))     # seat now someone else's

    service.cancel_booking(ada.id)

    seat = store.get_seat("flt-100-1A")
    assert seat.status == SeatStatus.HELD                  # not freed
    assert seat.booking_id == "other"                      # still theirs