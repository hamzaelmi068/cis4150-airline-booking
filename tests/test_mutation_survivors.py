"""Tests added after mutation testing (see docs/mutation-testing.md).

Each test kills mutants that survived the first mutmut run. The comment above
each test names the mutation it targets.
"""

import json
import re
import threading
from dataclasses import replace
from datetime import timedelta

import pytest

from app.api.errors import booking_error_handler
from app.domain.enums import BookingStatus, SeatStatus
from app.domain.errors import (
    BookingError,
    BookingNotFound,
    DuplicateReservation,
    FlightNotFound,
    HoldExpired,
    InvalidRequest,
    InvalidTransition,
    PaymentFailedError,
    SeatNotFound,
    SeatUnavailable,
)
from app.domain.models import Booking, Flight, Seat
from app.repositories.base import BookingStore
from app.services.booking_service import BookingService
from app.services.payment import PaymentResult, SimulatedPaymentGateway
from tests.conftest import START


def _service(store: BookingStore, clock, **kwargs) -> BookingService:
    return BookingService(store=store, clock=clock, payment_gateway=SimulatedPaymentGateway(), **kwargs)


# --- Constructor boundary: `<= 0` -> `< 0` / `<= 1`, default 15 -> 16 --------


def test_hold_minutes_boundary_and_default(store: BookingStore, clock) -> None:
    with pytest.raises(ValueError, match="^hold_minutes must be positive$"):
        _service(store, clock, hold_minutes=0)

    one_minute = _service(store, clock, hold_minutes=1)
    held = one_minute.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")
    assert held.expires_at == START + timedelta(minutes=1)

    default = _service(store, clock)
    held = default.hold_seat("flt-100", "flt-100-1B", "Alan Turing", "alan@example.com")
    assert held.expires_at == START + timedelta(minutes=15)


# --- get_flight never called on a real flight: `flight = None` -----------------


def test_get_flight_returns_the_seeded_flight(service: BookingService) -> None:
    flight = service.get_flight("flt-100")
    assert flight.id == "flt-100"


# --- list_seats must expire elapsed holds first: `now = None` ------------------


def test_list_seats_releases_an_elapsed_hold(service: BookingService, store: BookingStore, clock) -> None:
    held = service.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")
    clock.advance(minutes=15)

    available = [seat.id for seat in service.list_seats("flt-100", SeatStatus.AVAILABLE)]

    assert "flt-100-1A" in available
    assert store.get_booking(held.id).status == BookingStatus.EXPIRED


# --- Error details name the right ids (they are the API "detail" field) -------


def _detail(call) -> BookingError:
    with pytest.raises(BookingError) as caught:
        call()
    return caught.value


def test_error_details_name_the_flight_seat_and_booking(service: BookingService, clock) -> None:
    hold = service.hold_seat

    assert _detail(lambda: service.get_flight("nope")).message == "Flight 'nope' was not found."
    assert _detail(lambda: service.list_seats("nope")).message == "Flight 'nope' was not found."
    err = _detail(lambda: hold("nope", "flt-100-1A", "Ada Lovelace", "ada@example.com"))
    assert isinstance(err, FlightNotFound) and err.message == "Flight 'nope' was not found."

    err = _detail(lambda: hold("flt-100", "missing", "Ada Lovelace", "ada@example.com"))
    assert isinstance(err, SeatNotFound) and err.message == "Seat 'missing' was not found."
    err = _detail(lambda: hold("flt-100", "flt-200-1A", "Ada Lovelace", "ada@example.com"))
    assert err.message == "Seat 'flt-200-1A' is not on flight 'flt-100'."

    err = _detail(lambda: hold(" ", "flt-100-1A", "Ada Lovelace", "ada@example.com"))
    assert isinstance(err, InvalidRequest) and err.message == "flight_id and seat_id are required"
    err = _detail(lambda: hold("flt-100", "flt-100-1A", "   ", "ada@example.com"))
    assert err.message == "passenger_name is required"
    err = _detail(lambda: hold("flt-100", "flt-100-1A", "Ada Lovelace", "not-an-email"))
    assert err.message == "passenger_email is invalid"

    first = hold("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")
    err = _detail(lambda: hold("flt-100", "flt-100-1B", "Ada Lovelace", "ada@example.com"))
    assert isinstance(err, DuplicateReservation)
    assert err.message == "Passenger 'ada@example.com' already has an active reservation on flight 'flt-100'."
    err = _detail(lambda: hold("flt-100", "flt-100-1A", "Alan Turing", "alan@example.com"))
    assert isinstance(err, SeatUnavailable) and err.message == "Seat 'flt-100-1A' is not available."

    err = _detail(lambda: service.confirm_booking(first.id, "  "))
    assert err.message == "payment_token is required"
    err = _detail(lambda: service.get_booking("ghost"))
    assert isinstance(err, BookingNotFound) and err.message == "Booking 'ghost' was not found."

    service.cancel_booking(first.id)
    err = _detail(lambda: service.confirm_booking(first.id, "ok"))
    assert isinstance(err, InvalidTransition)
    assert err.message == f"Cannot confirm booking '{first.id}' while it is 'cancelled'."
    err = _detail(lambda: service.cancel_booking(first.id))
    assert err.message == f"Cannot cancel booking '{first.id}' while it is 'cancelled'."

    second = hold("flt-100", "flt-100-1B", "Alan Turing", "alan@example.com")
    clock.advance(minutes=15)
    for call in (lambda: service.confirm_booking(second.id, "ok"), lambda: service.cancel_booking(second.id)):
        err = _detail(call)
        assert isinstance(err, HoldExpired) and err.booking_id == second.id
        assert err.message == f"Hold for booking '{second.id}' has expired."


def test_confirm_rejects_a_seat_mismatch_with_a_named_error(
    service: BookingService, store: BookingStore
) -> None:
    held = service.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")
    seat = store.get_seat("flt-100-1A")
    store.save_seat(replace(seat, booking_id=None, status=SeatStatus.AVAILABLE))

    err = _detail(lambda: service.confirm_booking(held.id, "ok"))
    assert isinstance(err, InvalidTransition)
    assert err.message == f"Cannot confirm booking '{held.id}' while it is 'held'."


# --- Confirmation fields: `confirmed_at=None`, `.upper()` -> `.lower()` --------
# --- and the store reading confirmed_at / cancelled_at / payment_reference ----


def test_confirmed_and_cancelled_fields_survive_a_database_round_trip(
    service: BookingService, store: BookingStore, clock
) -> None:
    held = service.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")
    clock.advance(minutes=2)
    confirmed = service.confirm_booking(held.id, "ok")

    assert confirmed.confirmed_at == START + timedelta(minutes=2)
    assert re.fullmatch(r"[0-9A-F]{6}", confirmed.confirmation_code)
    stored = store.get_booking(held.id)
    assert stored.confirmed_at == confirmed.confirmed_at
    assert stored.payment_reference == confirmed.payment_reference == f"sim_{held.id[:8]}"
    assert store.get_seat("flt-100-1A").booking_id == held.id

    clock.advance(minutes=3)
    service.cancel_booking(held.id)
    assert store.get_booking(held.id).cancelled_at == START + timedelta(minutes=5)


# --- Decline with no reason: `or "declined"` -> `or "XXdeclinedXX"` ------------


def test_decline_without_a_reason_is_recorded_as_declined(store: BookingStore, clock) -> None:
    class SilentDecline(SimulatedPaymentGateway):
        def charge(self, **kwargs) -> PaymentResult:
            return PaymentResult(False, None, None)

    service = BookingService(store=store, clock=clock, payment_gateway=SilentDecline())
    held = service.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")

    with pytest.raises(PaymentFailedError) as caught:
        service.confirm_booking(held.id, "ok")

    assert caught.value.reason == "declined"
    assert store.get_booking(held.id).failure_reason == "declined"


# --- Expiry sweep: `continue` -> `break` (twice), `expired += 1` -> `= 1` ------


class _EmailOrderedStore:
    """The real store, but list_bookings returns a fixed order (by email).

    Postgres gives no order without ORDER BY, so the test fixes one to make
    sure a non-held booking and an active hold come before the elapsed holds.
    """

    def __init__(self, store: BookingStore) -> None:
        self._store = store

    def __getattr__(self, name):
        return getattr(self._store, name)

    def list_bookings(self):
        return sorted(self._store.list_bookings(), key=lambda b: b.passenger_email)


def test_expiry_sweep_skips_other_bookings_and_counts_every_expiry(store: BookingStore, clock) -> None:
    service = _service(_EmailOrderedStore(store), clock)
    confirmed = service.hold_seat("flt-100", "flt-100-1A", "A Confirmed", "a@example.com")
    service.confirm_booking(confirmed.id, "ok")
    first = service.hold_seat("flt-100", "flt-100-1B", "C Elapsed", "c@example.com")
    second = service.hold_seat("flt-100", "flt-100-1C", "D Elapsed", "d@example.com")
    clock.advance(minutes=10)
    active = service.hold_seat("flt-200", "flt-200-1A", "B Active", "b@example.com")
    clock.advance(minutes=5)

    assert service.expire_elapsed_holds() == 2

    assert store.get_booking(first.id).status == BookingStatus.EXPIRED
    assert store.get_booking(second.id).status == BookingStatus.EXPIRED
    assert store.get_booking(active.id).status == BookingStatus.HELD
    assert store.get_booking(confirmed.id).status == BookingStatus.CONFIRMED


# --- Payment gateway: `<= 0` -> `<= 1`, `False` -> `None` ----------------------


def test_payment_amount_boundary_and_failure_flag() -> None:
    gateway = SimulatedPaymentGateway()
    assert gateway.charge(amount_cents=1, payment_token="ok", booking_id="b-1").success is True
    assert gateway.charge(amount_cents=0, payment_token="ok", booking_id="b-1").success is False
    assert gateway.charge(amount_cents=1, payment_token="fail", booking_id="b-1").success is False


# --- Found by tools/manual_mutants.py (operators mutmut does not generate) -----


# ABS (A1, A2): `abs(amount_cents)` and `abs(booking.price_cents)` survived
# because no seat ever had a negative price.
def test_negative_price_is_an_invalid_amount(clock, catalog_store) -> None:
    flight = Flight("flt-neg", "T900", "YYZ", "YOW", START)
    seat = Seat("neg-1A", "flt-neg", "1A", "economy", -100, SeatStatus.AVAILABLE)
    store = catalog_store([flight], [seat])
    service = BookingService(store, clock, SimulatedPaymentGateway(), hold_minutes=15)
    held = service.hold_seat("flt-neg", "neg-1A", "Ada Lovelace", "ada@example.com")

    with pytest.raises(PaymentFailedError) as caught:
        service.confirm_booking(held.id, "ok")

    assert caught.value.reason == "invalid_amount"
    assert store.get_seat("neg-1A").status == SeatStatus.AVAILABLE


# SVR (V3): validating the raw `email` instead of `cleaned` survived because no
# test sent an email with surrounding spaces.
def test_email_is_trimmed_before_it_is_validated(service: BookingService) -> None:
    held = service.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "  Ada@Example.com  ")
    assert held.passenger_email == "ada@example.com"


# Constant (K4): an EMAIL_RE without the dot in the domain survived because no
# test used a domain with no dot. mutmut never mutates module-level constants.
def test_email_domain_needs_a_dot(service: BookingService) -> None:
    with pytest.raises(InvalidRequest) as caught:
        service.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example")
    assert caught.value.message == "passenger_email is invalid"


# --- Store guards on a thread that never opened a transaction ------------------
# mutmut: `getattr(self._local, "state", None)` -> `getattr(self._local, "state")`
# in lock_seat and save_booking. The main test thread already has `state` set
# (to None) by earlier transactions, so only a fresh thread can tell the two
# apart: the mutant raises AttributeError instead of the intended error.


def _on_fresh_thread(fn) -> BaseException | None:
    caught: list[BaseException] = []

    def body() -> None:
        try:
            fn()
        except BaseException as exc:  # noqa: BLE001 - the test inspects it
            caught.append(exc)

    thread = threading.Thread(target=body)
    thread.start()
    thread.join()
    return caught[0] if caught else None


def test_lock_seat_outside_a_transaction_on_a_fresh_thread(store: BookingStore) -> None:
    error = _on_fresh_thread(lambda: store.lock_seat("flt-100-1A"))
    assert type(error) is RuntimeError


def test_store_duplicate_on_a_fresh_thread_is_a_domain_error(store: BookingStore) -> None:
    store.save_booking(_held_booking("fresh-1", "flt-100-1A"))
    error = _on_fresh_thread(lambda: store.save_booking(_held_booking("fresh-2", "flt-100-1B")))
    assert isinstance(error, DuplicateReservation)


# --- Pin the assumption behind the `aborted`-flag equivalent mutants -----------
# The mutants `state.aborted = True` -> `False` / `None` survive because
# PostgreSQL (through psycopg 3) turns COMMIT on an aborted transaction into a
# ROLLBACK without raising. This test fails if that ever stops being true, which
# would make those mutants killable again.


def test_commit_after_a_unique_violation_keeps_nothing(store: BookingStore) -> None:
    with pytest.raises(DuplicateReservation):
        with store.transaction():
            store.save_booking(_held_booking("abort-1", "flt-100-1A"))
            try:
                store.save_booking(_held_booking("abort-2", "flt-100-1B"))
            except DuplicateReservation:
                store._local.state.aborted = False  # what the mutant leaves behind
                raise
    assert store.get_booking("abort-1") is None
    assert store.get_booking("abort-2") is None


def _held_booking(booking_id: str, seat_id: str) -> Booking:
    return Booking(
        id=booking_id,
        flight_id="flt-100",
        seat_id=seat_id,
        passenger_name="Ada Lovelace",
        passenger_email="ada@example.com",
        status=BookingStatus.HELD,
        price_cents=25000,
        created_at=START,
        expires_at=START + timedelta(minutes=15),
    )


# --- Deterministic race on one seat (kills I1 / V2) ----------------------------
# Deleting `lock_seat(seat_id)` in hold_seat, or locking the wrong row, survived
# every run of test_only_one_concurrent_hold_wins: the race window is rarely hit.
# This test forces the interleaving. Both threads read the seat, then meet at a
# barrier before either writes. With the row lock, the second thread blocks in
# lock_seat, so the first one's barrier times out and the holds run one after
# the other. Without the lock, both pass the barrier, both see the seat free,
# and both "win".


class _PauseAfterSeatRead:
    def __init__(self, store: BookingStore, barrier: threading.Barrier) -> None:
        self._store = store
        self._barrier = barrier

    def __getattr__(self, name):
        return getattr(self._store, name)

    def get_seat(self, seat_id: str):
        seat = self._store.get_seat(seat_id)
        try:
            self._barrier.wait(timeout=2)
        except threading.BrokenBarrierError:
            pass
        return seat


def test_seat_lock_serialises_two_holds_on_one_seat(store: BookingStore, clock) -> None:
    service = _service(_PauseAfterSeatRead(store, threading.Barrier(2)), clock)
    results: list[str] = []
    lock = threading.Lock()

    def attempt(index: int) -> None:
        try:
            service.hold_seat("flt-100", "flt-100-1A", f"Passenger {index}", f"p{index}@example.com")
            outcome = "ok"
        except SeatUnavailable:
            outcome = "unavailable"
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=attempt, args=(i,)) for i in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["ok", "unavailable"]


# --- API seam: domain error -> HTTP response (app/api/errors.py) ---------------
# A separate mutmut run on app/domain/errors.py and app/api/errors.py left 19
# survivors: error codes, HTTP statuses, the "detail" key and str(exc) were never
# checked for several errors. Pydantic answers bad input with 422 before the
# service runs, so InvalidRequest's 400 cannot be reached over HTTP; this test
# drives the handler directly.
#
# The errors are built inside the test, not in the parametrize list: mutmut
# forks after collection, so objects built at collection time come from the
# original code and would hide every mutant in the error constructors.


@pytest.mark.parametrize(
    ("make_error", "status", "body"),
    [
        (lambda: InvalidRequest("payment_token is required"), 400,
         {"error": "invalid_request", "detail": "payment_token is required"}),
        (lambda: SeatNotFound("flt-100-9Z"), 404,
         {"error": "seat_not_found", "detail": "Seat 'flt-100-9Z' was not found."}),
        (lambda: HoldExpired("bk-1"), 409,
         {"error": "hold_expired", "detail": "Hold for booking 'bk-1' has expired.", "booking_id": "bk-1"}),
        (lambda: PaymentFailedError("bk-2", "fail"), 402,
         {"error": "payment_failed", "detail": "Payment was declined (fail).", "booking_id": "bk-2"}),
    ],
    ids=["invalid_request", "seat_not_found", "hold_expired", "payment_failed"],
)
def test_error_handler_maps_each_domain_error(make_error, status: int, body: dict) -> None:
    error: BookingError = make_error()
    response = booking_error_handler(None, error)
    assert response.status_code == status
    assert json.loads(response.body) == body
    assert str(error) == body["detail"]
