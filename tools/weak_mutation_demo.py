"""Weak vs strong mutation, on two mutants from this project.

Ammann & Offutt, Chapter 9:
  * strong killing: the mutant's final output differs (a test assertion fails).
    mutmut and tools/manual_mutants.py measure this.
  * weak killing: the program state differs right after the mutated statement
    (reachability + infection), whether or not it reaches the output.

Example 1, rules.py ROR `expires_at > now` -> `expires_at >= now`:
  weakly killed AND strongly killed. At now == expires_at the expression
  value differs, and test_hold_is_inactive_at_expiry_boundary sees it.

Example 2, postgres.py `state.aborted = True` -> `state.aborted = False`:
  weakly killed, but NOT strongly killed. The flag differs right after the
  statement, but PostgreSQL has already aborted the transaction and turns the
  later COMMIT into a ROLLBACK, so the database ends up the same. This is why
  the mutant is classed as equivalent for strong mutation.

Run inside WSL/Linux with Postgres up:  python tools/weak_mutation_demo.py
It uses the booking_test database and resets it to the seed afterwards.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.domain.enums import BookingStatus  # noqa: E402
from app.domain.errors import DuplicateReservation  # noqa: E402
from app.domain.models import Booking  # noqa: E402
from app.domain.rules import is_active_reservation  # noqa: E402
from app.repositories.postgres import PostgresBookingStore  # noqa: E402

TEST_DB = os.environ.get(
    "TEST_DATABASE_URL", "postgresql://booking:booking@localhost:5433/booking_test"
)


def mutant_is_active_reservation(status, expires_at, now) -> bool:
    """rules.py with `expires_at > now` mutated to `expires_at >= now`."""
    if status == BookingStatus.CONFIRMED:
        return True
    if status == BookingStatus.HELD:
        return expires_at is not None and expires_at >= now
    return False


def example_1() -> None:
    now = datetime(2026, 11, 8, 12, 15, tzinfo=timezone.utc)
    print("Example 1: ROR `expires_at > now` -> `expires_at >= now`")
    for label, expires_at in (("1 s before deadline", now + timedelta(seconds=1)), ("at deadline", now)):
        original = is_active_reservation(BookingStatus.HELD, expires_at, now)
        mutant = mutant_is_active_reservation(BookingStatus.HELD, expires_at, now)
        print(f"  {label:20} original={original!s:5} mutant={mutant!s:5} infected={original != mutant}")
    print("  -> weakly killed at the deadline; strongly killed by test_hold_is_inactive_at_expiry_boundary\n")


def _booking(booking_id: str, seat_id: str) -> Booking:
    start = datetime(2026, 11, 8, 12, 0, tzinfo=timezone.utc)
    return Booking(
        id=booking_id, flight_id="flt-100", seat_id=seat_id,
        passenger_name="Ada Lovelace", passenger_email="ada@example.com",
        status=BookingStatus.HELD, price_cents=25000, created_at=start,
        expires_at=start + timedelta(minutes=15),
    )


def run(store: PostgresBookingStore, *, mutate: bool) -> tuple[bool, str, int]:
    """Two active bookings for one passenger in one transaction.

    Returns (aborted flag right after the statement, exception, rows kept).
    """
    store.reset_to_seed()
    flag = None
    raised = "none"
    try:
        with store.transaction():
            store.save_booking(_booking("weak-1", "flt-100-1A"))
            try:
                store.save_booking(_booking("weak-2", "flt-100-1B"))
            except DuplicateReservation:
                state = store._local.state
                if mutate:
                    state.aborted = False  # the mutated statement's effect
                flag = state.aborted
                raise
    except Exception as exc:  # noqa: BLE001 - we report whatever comes out
        raised = type(exc).__name__
    rows = sum(store.get_booking(i) is not None for i in ("weak-1", "weak-2"))
    return flag, raised, rows


def example_2() -> None:
    print("Example 2: `state.aborted = True` -> `state.aborted = False` in save_booking")
    store = PostgresBookingStore.connect(TEST_DB)
    try:
        original = run(store, mutate=False)
        mutant = run(store, mutate=True)
        store.reset_to_seed()
    finally:
        store.close()
    print(f"  state right after statement: original aborted={original[0]}  mutant aborted={mutant[0]}"
          f"  -> infected={original[0] != mutant[0]} (weak kill)")
    print(f"  final output: original raised={original[1]}, rows kept={original[2]};"
          f" mutant raised={mutant[1]}, rows kept={mutant[2]}"
          f"  -> output differs={original[1:] != mutant[1:]} (strong kill)")
    print("  -> weakly killed, strongly equivalent: PostgreSQL rolls back the aborted transaction anyway")


if __name__ == "__main__":
    example_1()
    example_2()
