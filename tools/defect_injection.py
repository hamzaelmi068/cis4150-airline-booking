"""Defect injection experiment.

It runs the suite once to make sure everything passes. Then, for each of 12 defects, it 
reads the file, replaces one exact piece of code with a buggy version, runs the whole 
suite through pytest's JUnit XML report, collects the failing tests, and restores the 
original in a finally block so the code is always put back. Each failing test is mapped 
to a technique by its file name. At the end, it counts how many defects were caught and 
writes the results as a CSV and a Markdown table.

Run from the repository root, with PostgreSQL running:

    docker compose up -d db
    python tools/defect_injection.py

Results are written to docs/defect-injection-results.md and
docs/defect-injection-results.csv.
"""

from __future__ import annotations

import csv
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SERVICE = "app/services/booking_service.py"
RULES = "app/domain/rules.py"
PAYMENT = "app/services/payment.py"
VALIDATION = "app/domain/validation.py"

# Which testing technique each test file belongs to.
TECHNIQUE = {
    "test_booking_service": "ISP",
    "test_isp_boundaries": "ISP",
    "test_rules": "ISP",
    "test_payment": "ISP",
    "test_graph_coverage": "Graph",
    "test_logic_coverage": "Logic",
    "test_concurrency": "Concurrency",
    "test_postgres_store": "Store",
    "test_api": "API",
}


@dataclass
class Defect:
    id: str
    description: str
    path: str
    old: str
    new: str


DEFECTS = [
    Defect(
        "D1",
        "A declined payment does not release the seat",
        SERVICE,
        "                self._store.save_booking(failed)\n"
        "                self._release_seat(failed)\n",
        "                self._store.save_booking(failed)\n",
    ),
    Defect(
        "D2",
        "Cancelling does not release the seat",
        SERVICE,
        "            self._store.save_booking(cancelled)\n"
        "            self._release_seat(cancelled)\n",
        "            self._store.save_booking(cancelled)\n",
    ),
    Defect(
        "D3",
        "Expiry boundary off by one: a hold is still active at its deadline",
        RULES,
        "return expires_at is not None and expires_at > now",
        "return expires_at is not None and expires_at >= now",
    ),
    Defect(
        "D4",
        "hold_seat no longer expires elapsed holds before checking the seat",
        SERVICE,
        "        with self._store.transaction():\n"
        "            self._expire_elapsed(now)\n"
        "            if self._store.get_flight(flight_id) is None:\n"
        "                raise FlightNotFound(flight_id)\n"
        "            self._store.lock_seat(seat_id)\n",
        "        with self._store.transaction():\n"
        "            if self._store.get_flight(flight_id) is None:\n"
        "                raise FlightNotFound(flight_id)\n"
        "            self._store.lock_seat(seat_id)\n",
    ),
    Defect(
        "D5",
        "Releasing a seat does not check that the booking still owns it",
        SERVICE,
        "        if seat is None or seat.booking_id != booking.id:\n            return\n",
        "        if seat is None:\n            return\n",
    ),
    Defect(
        "D6",
        "The service no longer checks for an existing active reservation",
        SERVICE,
        "            if self._passenger_has_active_reservation(flight_id, email, now):\n"
        "                raise DuplicateReservation(email, flight_id)\n",
        "",
    ),
    Defect(
        "D7",
        "Seat availability only checks the status, not the attached booking",
        SERVICE,
        "if seat.status != SeatStatus.AVAILABLE or seat.booking_id is not None:",
        "if seat.status != SeatStatus.AVAILABLE:",
    ),
    Defect(
        "D8",
        "confirm_booking only rejects cancelled bookings, not every non-held status",
        SERVICE,
        "            if booking.status != BookingStatus.HELD:\n"
        '                raise InvalidTransition(booking.id, booking.status, "confirm")\n',
        "            if booking.status == BookingStatus.CANCELLED:\n"
        '                raise InvalidTransition(booking.id, booking.status, "confirm")\n',
    ),
    Defect(
        "D9",
        "A booking whose payment failed can be cancelled",
        SERVICE,
        "if booking.status not in (BookingStatus.HELD, BookingStatus.CONFIRMED):",
        "if booking.status not in (BookingStatus.HELD, BookingStatus.CONFIRMED, BookingStatus.PAYMENT_FAILED):",
    ),
    Defect(
        "D10",
        "confirm_booking no longer reports an expired hold as HoldExpired",
        SERVICE,
        "            if booking.status == BookingStatus.EXPIRED:\n"
        "                raise HoldExpired(booking.id)\n"
        "            if booking.status != BookingStatus.HELD:\n",
        "            if booking.status != BookingStatus.HELD:\n",
    ),
    Defect(
        "D11",
        "Decline tokens are compared case-sensitively, so FAIL is accepted",
        PAYMENT,
        "token = payment_token.strip().lower()",
        "token = payment_token.strip()",
    ),
    Defect(
        "D12",
        "Passenger name limit off by one: 80 characters is rejected",
        VALIDATION,
        "if len(cleaned) > MAX_NAME_LENGTH:",
        "if len(cleaned) >= MAX_NAME_LENGTH:",
    ),
]


def run_suite(extra_args: list[str]) -> tuple[list[str], int, str]:
    """Run pytest and return (failing test ids, total tests, summary line)."""
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.xml"
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             f"--junitxml={report}", *extra_args],
            cwd=ROOT,
            capture_output=True,
            text=True,
        )
        if not report.exists():
            raise RuntimeError(f"pytest did not produce a report:\n{proc.stdout}\n{proc.stderr}")
        failed, total = [], 0
        for case in ET.parse(report).iter("testcase"):
            total += 1
            if case.find("failure") is not None or case.find("error") is not None:
                module = case.get("classname", "").split(".")[-1]
                failed.append(f"{module}::{case.get('name')}")
        summary = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
        return failed, total, summary


def techniques(failed: list[str]) -> str:
    found = sorted({TECHNIQUE.get(t.split("::")[0], "Other") for t in failed})
    return ", ".join(found) if found else "-"


def main() -> int:
    extra = sys.argv[1:]

    print("Baseline run...")
    failed, total, summary = run_suite(extra)
    if failed:
        print(f"Baseline is not green ({summary}). Fix these first:")
        for t in failed:
            print("  ", t)
        return 1
    print(f"  {total} tests, all passing\n")

    rows = []
    for d in DEFECTS:
        path = ROOT / d.path
        original = path.read_text()
        if original.count(d.old) != 1:
            print(f"{d.id}: could not find the code to change in {d.path}, skipped")
            rows.append([d.id, d.description, d.path, "skipped", 0, "-", ""])
            continue
        try:
            path.write_text(original.replace(d.old, d.new))
            failed, _, _ = run_suite(extra)
        finally:
            path.write_text(original)
        status = "caught" if failed else "missed"
        print(f"{d.id}: {status:6} ({len(failed)} failing) {d.description}")
        rows.append([d.id, d.description, d.path, status, len(failed),
                     techniques(failed), "; ".join(failed)])

    caught = sum(1 for r in rows if r[3] == "caught")
    run = sum(1 for r in rows if r[3] != "skipped")
    print(f"\nCaught {caught} of {run} defects")

    docs = ROOT / "docs"
    with open(docs / "defect-injection-results.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "defect", "file", "result", "failing_tests", "techniques", "tests"])
        w.writerows(rows)

    lines = [
        "# Defect injection results",
        "",
        f"Baseline: {total} tests, all passing. Caught {caught} of {run} defects.",
        "",
        "| ID | Defect | Result | Failing tests | Caught by |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines += [f"| {r[0]} | {r[1]} | {r[3]} | {r[4]} | {r[5]} |" for r in rows]
    lines += ["", "## Failing tests per defect", ""]
    for r in rows:
        lines.append(f"**{r[0]}** ({r[3]})")
        lines += [f"- `{t}`" for t in r[6].split("; ") if t] or ["- none"]
        lines.append("")
    (docs / "defect-injection-results.md").write_text("\n".join(lines))
    print("Wrote docs/defect-injection-results.md and .csv")
    return 0


if __name__ == "__main__":
    sys.exit(main())