"""Hand-made mutants for the operators mutmut does not generate.

Ammann & Offutt, Chapter 9. mutmut 3.9 has no SDL (statement deletion), ABS,
UOI (insertion), SVR, BOMB/FAIL, trueOp/falseOp ROR, and no integration
operators (IMCD, IPEX, IPVR, IUOI, IREM). It also never mutates module-level
constants. This script covers those with a fixed list of mutants.

How it works:
  1. Copy app/, tests/, docs/ and pytest.ini into a temporary folder.
     The working tree is never edited; app/ is hashed before and after.
  2. Run the unmutated suite there once. It must pass.
  3. For each mutant: replace ONE exact piece of text (it must occur exactly
     once), run pytest, restore the file.
       exit 1 -> killed (strong kill: a test assertion failed)
       exit 0 -> survived
       other  -> error
  4. Mutants marked `repeat` are nondeterministic (thread races). Their target
     tests run N more times and the kill rate is reported.

Run it inside WSL/Linux with Postgres up (docker compose up -d db):

    python tools/manual_mutants.py                       # all mutants
    python tools/manual_mutants.py --repeat 20           # 20 runs for racy ones
    python tools/manual_mutants.py --only I1,V2
    python tools/manual_mutants.py --ignore tests/test_mutation_survivors.py
        # approximates the original suite, before the mutation-driven tests
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BS = "app/services/booking_service.py"
RULES = "app/domain/rules.py"
VAL = "app/domain/validation.py"
PAY = "app/services/payment.py"
API_ERR = "app/api/errors.py"
CONCURRENCY = "tests/test_concurrency.py"


@dataclass
class Mutant:
    id: str
    operator: str
    kind: str  # "unit" or "integration"
    path: str
    old: str
    new: str
    note: str
    repeat: list[str] = field(default_factory=list)  # tests to rerun N times


def m(id, operator, kind, path, old, new, note, repeat=None) -> Mutant:
    return Mutant(id, operator, kind, path, old, new, note, repeat or [])


MUTANTS: list[Mutant] = [
    # --- SDL: statement deletion ----------------------------------------------
    m("S1", "SDL", "unit", BS,
      "            self._release_seat(booking)\n            expired += 1",
      "            expired += 1",
      "_expire_elapsed: drop the seat release"),
    m("S2", "SDL", "unit", BS,
      "                self._store.save_booking(failed)\n", "",
      "confirm_booking: drop saving payment_failed"),
    m("S3", "SDL", "unit", BS,
      "            self._store.save_seat(\n"
      "                replace(seat, status=SeatStatus.BOOKED, booking_id=confirmed.id)\n"
      "            )\n", "",
      "confirm_booking: drop marking the seat booked"),
    m("S4", "SDL", "unit", BS,
      "            self._store.save_booking(cancelled)\n", "",
      "cancel_booking: drop saving the cancellation"),
    m("S5", "SDL", "unit", BS,
      "            self._store.save_booking(booking)\n", "",
      "hold_seat: drop saving the new hold"),
    m("S6", "SDL", "unit", VAL,
      "    if len(cleaned) > MAX_NAME_LENGTH:\n"
      '        raise ValueError(f"passenger_name must be at most {MAX_NAME_LENGTH} characters")\n',
      "",
      "normalize_name: drop the length check"),
    m("S7", "SDL", "unit", BS,
      "        if hold_minutes <= 0:\n"
      '            raise ValueError("hold_minutes must be positive")\n',
      "",
      "__init__: drop the hold_minutes guard"),
    # --- ROR trueOp / falseOp (mutmut only swaps to one neighbour) ------------
    m("R1", "ROR (trueOp)", "unit", RULES,
      "expires_at is not None and expires_at > now", "expires_at is not None and True",
      "is_active_reservation: expiry comparison always true"),
    m("R2", "ROR (falseOp)", "unit", RULES,
      "expires_at is not None and expires_at > now", "expires_at is not None and False",
      "is_active_reservation: expiry comparison always false"),
    m("R3", "ROR (falseOp)", "unit", BS,
      "            if seat.flight_id != flight_id:", "            if False:",
      "hold_seat: never reject a seat from another flight"),
    m("R4", "ROR (falseOp)", "unit", BS,
      "if seat is None or seat.booking_id != booking.id:", "if seat is None or False:",
      "_release_seat: release even a seat another booking owns"),
    # --- ABS --------------------------------------------------------------------
    m("A1", "ABS", "unit", PAY,
      "if amount_cents <= 0:", "if abs(amount_cents) <= 0:",
      "charge: negative amounts pass the amount check"),
    m("A2", "ABS", "unit", BS,
      "amount_cents=booking.price_cents,", "amount_cents=abs(booking.price_cents),",
      "confirm_booking: charge abs(price)"),
    m("A3", "ABS", "unit", BS,
      "amount_cents=booking.price_cents,", "amount_cents=-abs(booking.price_cents),",
      "confirm_booking: charge -abs(price)"),
    # --- UOI: unary operator insertion -----------------------------------------
    m("U1", "UOI", "unit", PAY,
      "if token in DECLINE_TOKENS:", "if not (token in DECLINE_TOKENS):",
      "charge: invert the decline test"),
    m("U2", "UOI", "unit", RULES,
      "if status == BookingStatus.CONFIRMED:", "if not (status == BookingStatus.CONFIRMED):",
      "is_active_reservation: invert the confirmed test"),
    m("U3", "UOI", "unit", BS,
      "expires_at=now + self._hold_duration,", "expires_at=now + -self._hold_duration,",
      "hold_seat: negate the hold duration"),
    # --- SVR: scalar variable replacement --------------------------------------
    m("V1", "SVR", "unit", RULES,
      "and expires_at > now", "and expires_at > expires_at",
      "is_active_reservation: now -> expires_at"),
    m("V2", "SVR", "unit", BS,
      "            self._store.lock_seat(seat_id)\n", "            self._store.lock_seat(flight_id)\n",
      "hold_seat: lock the wrong row (seat_id -> flight_id)",
      repeat=[f"{CONCURRENCY}::test_only_one_concurrent_hold_wins"]),
    m("V3", "SVR", "unit", VAL,
      "if not EMAIL_RE.fullmatch(cleaned):", "if not EMAIL_RE.fullmatch(email):",
      "normalize_email: validate the raw input (cleaned -> email)"),
    m("V4", "SVR", "unit", BS,
      "is_active_reservation(existing.status, existing.expires_at, now)",
      "is_active_reservation(existing.status, existing.created_at, now)",
      "duplicate check: expires_at -> created_at"),
    # --- BOMB / FAIL --------------------------------------------------------------
    m("B1", "BOMB", "unit", BS,
      "        if seat is None or seat.booking_id != booking.id:\n            return\n",
      '        if seat is None or seat.booking_id != booking.id:\n            raise RuntimeError("BOMB")\n',
      "_release_seat: early return replaced by a crash"),
    m("B2", "FAIL", "unit", BS,
      'raise InvalidRequest("flight_id and seat_id are required")', 'raise RuntimeError("FAIL")',
      "hold_seat: blank-id error replaced by a crash"),
    m("B3", "BOMB", "unit", BS,
      "            raise FlightNotFound(flight_id)\n        return flight\n",
      '            raise FlightNotFound(flight_id)\n        raise RuntimeError("BOMB")\n',
      "get_flight: success return replaced by a crash"),
    m("B4", "FAIL", "unit", VAL,
      'raise ValueError(f"passenger_name must be at most', 'raise RuntimeError(f"passenger_name must be at most',
      "normalize_name: length error replaced by a crash"),
    m("B5", "BOMB", "unit", PAY,
      'return PaymentResult(False, None, "invalid_amount")', 'raise RuntimeError("BOMB")',
      "charge: invalid-amount return replaced by a crash"),
    # --- Module-level constants (mutmut never mutates these) -------------------
    m("K1", "constant", "unit", VAL, "MAX_NAME_LENGTH = 80", "MAX_NAME_LENGTH = 81",
      "ISP boundary 80 -> 81"),
    m("K2", "constant", "unit", VAL, "MAX_NAME_LENGTH = 80", "MAX_NAME_LENGTH = 79",
      "ISP boundary 80 -> 79"),
    m("K3", "constant", "unit", PAY,
      'frozenset({"fail", "declined", "insufficient_funds"})', 'frozenset({"fail", "declined"})',
      "DECLINE_TOKENS: drop insufficient_funds"),
    m("K4", "constant", "unit", VAL,
      r'r"^[^@\s]+@[^@\s]+\.[^@\s]+$"', r'r"^[^@\s]+@[^@\s]+$"',
      "EMAIL_RE: no dot required in the domain"),
    # --- IMCD: integration method call deletion --------------------------------
    m("I1", "IMCD", "integration", BS,
      "            self._store.lock_seat(seat_id)\n", "",
      "hold_seat -> store.lock_seat deleted (only guard on one seat)",
      repeat=[f"{CONCURRENCY}::test_only_one_concurrent_hold_wins"]),
    m("I2", "IMCD", "integration", BS,
      "            self._store.lock_seat(booking.seat_id)\n            seat = self._store.get_seat(booking.seat_id)\n            if (",
      "            seat = self._store.get_seat(booking.seat_id)\n            if (",
      "confirm_booking -> store.lock_seat deleted",
      repeat=[f"{CONCURRENCY}::test_only_one_concurrent_confirm_wins"]),
    m("I3", "IMCD", "integration", BS,
      "        self._store.lock_seat(booking.seat_id)\n        seat", "        seat",
      "_release_seat -> store.lock_seat deleted",
      repeat=[CONCURRENCY]),
    m("I4", "IMCD", "integration", BS,
      "                self._release_seat(failed)\n", "",
      "confirm_booking (declined) -> _release_seat deleted"),
    m("I5", "IMCD", "integration", BS,
      "            self._release_seat(cancelled)\n", "",
      "cancel_booking -> _release_seat deleted"),
    m("I6", "IMCD", "integration", BS,
      "            self._expire_elapsed(now)\n            return self._require_booking(booking_id)",
      "            return self._require_booking(booking_id)",
      "get_booking -> _expire_elapsed deleted"),
    m("I7", "IMCD", "integration", BS,
      "            self._expire_elapsed(now)\n            booking = self._require_booking(booking_id)\n"
      "            if booking.status == BookingStatus.EXPIRED:\n                raise HoldExpired(booking.id)\n"
      "            if booking.status not in",
      "            booking = self._require_booking(booking_id)\n"
      "            if booking.status == BookingStatus.EXPIRED:\n                raise HoldExpired(booking.id)\n"
      "            if booking.status not in",
      "cancel_booking -> _expire_elapsed deleted"),
    m("I8", "IMCD", "integration", BS,
      "            self._expire_elapsed(now)\n            booking = self._require_booking(booking_id)\n"
      "            if booking.status == BookingStatus.EXPIRED:\n                raise HoldExpired(booking.id)\n"
      "            if booking.status != BookingStatus.HELD:",
      "            booking = self._require_booking(booking_id)\n"
      "            if booking.status == BookingStatus.EXPIRED:\n                raise HoldExpired(booking.id)\n"
      "            if booking.status != BookingStatus.HELD:",
      "confirm_booking -> _expire_elapsed deleted"),
    m("I9", "IMCD", "integration", BS,
      "            self._expire_elapsed(now)\n            if self._store.get_flight(flight_id) is None:\n"
      "                raise FlightNotFound(flight_id)\n            self._store.lock_seat",
      "            if self._store.get_flight(flight_id) is None:\n"
      "                raise FlightNotFound(flight_id)\n            self._store.lock_seat",
      "hold_seat -> _expire_elapsed deleted"),
    m("I10", "IMCD", "integration", BS,
      "            self._expire_elapsed(now)\n            if self._store.get_flight(flight_id) is None:\n"
      "                raise FlightNotFound(flight_id)\n            seats =",
      "            if self._store.get_flight(flight_id) is None:\n"
      "                raise FlightNotFound(flight_id)\n            seats =",
      "list_seats -> _expire_elapsed deleted"),
    m("I11", "IMCD", "integration", BS,
      "if self._passenger_has_active_reservation(flight_id, email, now):", "if False:",
      "hold_seat -> duplicate check call replaced by its default (False)"),
    # --- IPEX: parameter exchange -------------------------------------------------
    m("I12", "IPEX", "integration", BS,
      "list_bookings_for_passenger(flight_id, email)", "list_bookings_for_passenger(email, flight_id)",
      "store query: flight_id <-> email"),
    m("I13", "IPEX", "integration", BS,
      "raise DuplicateReservation(email, flight_id)", "raise DuplicateReservation(flight_id, email)",
      "error constructor: email <-> flight_id"),
    m("I14", "IPEX", "integration", BS,
      "raise SeatNotFound(seat_id, flight_id)", "raise SeatNotFound(flight_id, seat_id)",
      "error constructor: seat_id <-> flight_id"),
    m("I15", "IPEX", "integration", BS,
      "is_active_reservation(existing.status, existing.expires_at, now)",
      "is_active_reservation(existing.status, now, existing.expires_at)",
      "rule call: expires_at <-> now"),
    # --- IPVR: parameter variable replacement --------------------------------------
    m("I16", "IPVR", "integration", BS,
      "                booking_id=booking.id,\n", "                booking_id=booking.seat_id,\n",
      "gateway.charge: booking_id -> seat_id"),
    m("I17", "IPVR", "integration", BS,
      "        self._store.lock_seat(booking.seat_id)\n        seat",
      "        self._store.lock_seat(booking.id)\n        seat",
      "_release_seat -> lock_seat(booking.id): locks nothing",
      repeat=[CONCURRENCY]),
    m("I18", "IPVR", "integration", BS,
      "normalize_email(passenger_email)", "normalize_email(passenger_name)",
      "validation call: email -> name"),
    # --- IUOI: unary operator on a call argument / result --------------------------
    m("I19", "IUOI", "integration", BS,
      "amount_cents=booking.price_cents,", "amount_cents=-booking.price_cents,",
      "gateway.charge: negate the amount"),
    m("I20", "IUOI", "integration", BS,
      "if self._passenger_has_active_reservation(", "if not self._passenger_has_active_reservation(",
      "duplicate check: negate the call result"),
    # --- IREM: return expression modification ------------------------------------------
    m("I21", "IREM", "integration", BS,
      "        return expired\n", "        return expired + 1\n",
      "_expire_elapsed returns count + 1"),
    m("I22", "IREM", "integration", VAL,
      '        raise ValueError("passenger_email is invalid")\n    return cleaned',
      '        raise ValueError("passenger_email is invalid")\n    return email',
      "normalize_email returns the uncleaned input"),
    m("I23", "IREM", "integration", VAL,
      'characters")\n    return cleaned', 'characters")\n    return name',
      "normalize_name returns the uncleaned input"),
    # --- API seam: route -> error handler (HTTP contract) ----------------------------
    m("I24", "IREM", "integration", API_ERR,
      "status_code=exc.http_status", "status_code=400",
      "error handler: every error becomes HTTP 400"),
    m("I25", "IMCD", "integration", API_ERR,
      '    if exc.booking_id is not None:\n        body["booking_id"] = exc.booking_id\n', "",
      "error handler: booking_id dropped from the body"),
]


def tree_hash(path: Path) -> str:
    digest = hashlib.sha256()
    for file in sorted(path.rglob("*.py")):
        digest.update(str(file.relative_to(path)).encode())
        digest.update(file.read_bytes())
    return digest.hexdigest()


def make_copy() -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="manual-mutants-"))
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    for name in ("app", "tests", "docs"):
        shutil.copytree(ROOT / name, tmp / name, ignore=ignore)
    shutil.copy2(ROOT / "pytest.ini", tmp / "pytest.ini")
    return tmp


def pytest(workdir: Path, targets: list[str], ignore: list[str]) -> tuple[int, str]:
    cmd = [sys.executable, "-m", "pytest", "-x", "-rfE", "-p", "no:cacheprovider", "-p", "no:warnings"]
    cmd += [f"--ignore={path}" for path in ignore]
    cmd += targets
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        done = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return -1, "TIMEOUT"
    out = done.stdout + done.stderr
    if "Cannot reach PostgreSQL" in out:
        sys.exit("PostgreSQL is not reachable. Start it with `docker compose up -d db`.")
    return done.returncode, out


def first_failure(out: str) -> str:
    match = re.search(r"^(?:FAILED|ERROR) (\S+)", out, re.MULTILINE)
    return match.group(1).split("::")[-1] if match else ""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeat", type=int, default=10, help="extra runs for nondeterministic mutants")
    parser.add_argument("--only", default="", help="comma-separated mutant ids")
    parser.add_argument("--ignore", action="append", default=[], help="test path to leave out")
    parser.add_argument("--json", default="", help="also write results to this file")
    parser.add_argument("--repeat-full", action="store_true",
                        help="repeat the whole suite for racy mutants, not just their target test "
                             "(the pool is warm in a full run, so races behave differently)")
    args = parser.parse_args()

    chosen = [mu for mu in MUTANTS if not args.only or mu.id in args.only.split(",")]
    before = tree_hash(ROOT / "app")
    work = make_copy()
    results = []
    try:
        code, out = pytest(work, [], args.ignore)
        if code != 0:
            sys.exit("The unmutated suite does not pass:\n" + out[-3000:])
        passed = re.findall(r"(\d+) passed", out)
        print(f"baseline: {passed[-1] if passed else '?'} passed", file=sys.stderr)

        for mu in chosen:
            target = work / mu.path
            original = target.read_text()
            count = original.count(mu.old)
            if count != 1:
                sys.exit(f"{mu.id}: expected the original text once in {mu.path}, found {count}")
            target.write_text(original.replace(mu.old, mu.new))
            try:
                code, out = pytest(work, [], args.ignore)
                status = {0: "survived", 1: "killed"}.get(code, "error")
                row = {**asdict(mu), "status": status, "killer": first_failure(out)}
                if mu.repeat:
                    kills = 0
                    for _ in range(args.repeat):
                        rcode, _ = pytest(work, [] if args.repeat_full else mu.repeat, args.ignore)
                        kills += rcode == 1
                    row["repeat_kills"] = f"{kills}/{args.repeat}"
                results.append(row)
                extra = f" (repeat {row['repeat_kills']})" if mu.repeat else ""
                print(f"{mu.id:4} {status:8} {row['killer']}{extra}", file=sys.stderr)
            finally:
                target.write_text(original)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if tree_hash(ROOT / "app") != before:
        sys.exit("app/ changed during the run. This must never happen.")

    print("| ID | Operator | Seam | Where | Change | Result | Killed by |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for row in results:
        result = row["status"]
        if row.get("repeat_kills"):
            result += f"; races {row['repeat_kills']}"
        print(f"| {row['id']} | {row['operator']} | {row['kind']} | `{row['path']}` | {row['note']} "
              f"| {result} | {('`' + row['killer'] + '`') if row['killer'] else '-'} |")
    killed = sum(row["status"] == "killed" for row in results)
    print(f"\n{killed} of {len(results)} killed on the full-suite run. app/ unchanged.")
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
