# Methodology: Mutation Testing (Daman Kumar)

My part of the project was **mutation testing** of the airline seat-booking
backend (FastAPI + PostgreSQL 16), following Ammann & Offutt, *Introduction to
Software Testing*, Chapter 9 (syntax-based testing). This section describes
the approach, the test requirements, the harness, the test cases, the evidence,
CI and how to reproduce every number.

Every block marked **Terminal output** is copied from the files in
`docs/evidence/`, which `tools/collect_evidence.sh` produced on
2026-12-01.

---

## 1. Approach

### 1.1 Why mutation testing

My teammates designed tests from three coverage criteria:
- input space partitioning (ISP),
- graph coverage of the booking and seat state machines,
- CACC logic coverage of the active-reservation predicate.

Coverage shows that a statement or branch **ran**. It does not show that a
test **checked** what that code computed. Mutation testing measures this
directly. We plant one small fault at a time and ask whether any test notices.

### 1.2 Terms

- **Mutant:** a copy of the program with one small syntactic change, made by
  a *mutation operator*. Example: ROR changes `<=` to `<`.
- **Killed:** at least one test fails on the mutant. **Survived:** every test
  still passes.
- **Equivalent mutant:** a mutant that behaves like the original for every
  input, so no test can kill it. Mutants in unreachable code are counted here.
  Each equivalent group is backed by a written reason.
- **RIP model:** to kill a mutant, a test must **R**each the changed
  statement, **I**nfect the program state, and **P**ropagate the difference to
  an output that an assertion checks.
- **Strong killing:** the final output differs. All of our scores count only
  strong kills: a pytest assertion fails, an exception escapes, or the run
  times out. Timeouts count as kills, which is also mutmut's convention.
- **Mutation score:** we report two formulas.
  - **Course formula (headline):** killed / (total − equivalent).
  - **Slides formula:** killed / total.

### 1.3 Process

```
 1. Run all mutants against the ORIGINAL suite (76 tests)
 2. Read every survivor and give it a RIP verdict:
        real gap  -> write a test that kills it
        equivalent -> record the reason
 3. Re-run the SAME mutants against the FINAL suite (96 tests)
 4. Compare scores. No code under app/ changes between runs; only tests are added.
```

---

## 2. Test requirements

In mutation testing, **each non-equivalent mutant is one test requirement**:
"some test must kill this mutant". The requirements come from three sources,
because no single tool covers every Chapter 9 operator.

| Source | Tool | What it mutates | Requirements |
| --- | --- | --- | ---: |
| Automatic source mutation | **mutmut 3.9.0** | `booking_service.py`, `rules.py`, `validation.py`, `payment.py`, `postgres.py` | 682 mutants (620 non-equivalent) |
| Hand-made mutants | `tools/manual_mutants.py` | Operators mutmut does not generate (below) | 55 mutants |
| Separate mutmut run | `tools/mutmut-errors.toml` | `domain/errors.py`, `api/errors.py` (the API error contract) | 107 mutants |

These five modules hold every booking rule and all persistence. Routes,
schemas and models hold no logic, so they were not mutated.

**Why hand-made mutants were needed.** I checked mutmut 3.9's operator list
(`mutmut/mutation/mutators.py`) against the course operators. It covers ROR,
AOR and COR only partly, and it has **no** SDL (statement deletion), ABS, UOI
(unary insertion), SVR (scalar variable replacement), BOMB/FAIL, or
integration operators. It also never mutates module-level constants. So I
wrote 55 mutants by hand:
- **30 unit mutants:** SDL, ROR trueOp/falseOp, ABS, UOI, SVR, BOMB/FAIL and
  constants.
- **25 integration mutants:** these sit at the call seams between
  `BookingService` and the store, the payment gateway, the validators and the
  API error handler. They use IMCD, IPEX, IPVR, IUOI and IREM.

Example requirements (full list in `docs/mutation-testing.md`):

| ID | Operator | Mutation |
| --- | --- | --- |
| S7 | SDL | delete the `hold_minutes <= 0` guard |
| A1 | ABS | `amount_cents <= 0` → `abs(amount_cents) <= 0` |
| V3 | SVR | validate the raw `email` instead of the trimmed `cleaned` |
| K4 | constant | `EMAIL_RE` without the dot in the domain |
| I1 | IMCD | delete the `lock_seat` call in `hold_seat` (the row lock) |
| I13 | IPEX | `DuplicateReservation(flight_id, email)`, arguments swapped |

---

## 3. Test harness

| Part | What it is |
| --- | --- |
| Test runner and oracles | **pytest 8.4.2**. The oracles are `assert` statements on return values, stored rows, error codes, HTTP statuses and error messages, plus `pytest.raises(...)` for expected errors. |
| Database | **PostgreSQL 16** in Docker (`docker compose up -d db`), the same image CI uses. Tests use a separate `booking_test` database, which is truncated and reseeded before every test, so each test starts from identical data. |
| Clock | Tests use a fake clock (`app/domain/clock.py`), so hold expiry is deterministic. |
| Coverage | **coverage.py 7.16.2** through **pytest-cov 5.0.0**, with statement and branch coverage. |
| Automatic mutation | **mutmut 3.9.0**, configured in `pyproject.toml`. It copies the code into `mutants/`, switches one mutant on at a time, and runs pytest. It uses `--max-children 1` because all tests share one database. |
| Hand mutation | `tools/manual_mutants.py`. It copies `app/`, `tests/` and `docs/` to a temporary folder, checks that the clean suite passes, then applies one exact text substitution per mutant and runs pytest (exit 1 = killed, exit 0 = survived). It restores the file afterwards and hashes `app/` before and after to prove the real code was never edited. Thread-timing mutants are rerun N times (`--repeat`). |
| Weak vs strong demo | `tools/weak_mutation_demo.py` |
| Evidence collection | `tools/collect_evidence.sh` reruns everything and saves the terminal output to `docs/evidence/`. |

**Terminal output (environment):** `docs/evidence/01-environment.txt`
```
$ uname -srm
Linux 6.18.58.1-microsoft-standard-WSL2 x86_64
$ python --version
Python 3.10.12
$ pip show mutmut pytest pytest-cov coverage psycopg fastapi
Name: mutmut
Version: 3.9.0
Name: pytest
Version: 8.4.2
Name: pytest-cov
Version: 5.0.0
Name: coverage
Version: 7.16.2
Name: psycopg
Version: 3.3.9
Name: fastapi
Version: 0.162.5
$ docker ps --filter name=booking-db --format {{.Names}}  {{.Image}}  {{.Status}}
booking-db  postgres:16  Up 1 second
```

---

## 4. Test cases

The final suite has **96 test cases** across ten files. **20 of them came out
of mutation testing** (`tests/test_mutation_survivors.py`), plus a stronger
assertion in an existing store test. Each new test names,
in a comment, the mutant it targets.

Each survivor was given a RIP verdict that says *why* the old tests missed it,
and that verdict decided what the new test had to do:

| Gap | Surviving mutant | RIP failure | New test (oracle) |
| --- | --- | --- | --- |
| G5 | `hold_minutes <= 0` → `< 0`, `<= 1`; default 15 → 16 | **Infection:** every test used 15, where all variants agree | `test_hold_minutes_boundary_and_default`: 0 is rejected, 1 minute works, the default is 15 |
| G12 | A1/A2: `abs()` on the price | **Infection:** all seat prices are positive, so `abs(x) == x` | `test_negative_price_is_an_invalid_amount` |
| G13 | V3: validate raw email | **Infection:** test emails had no surrounding spaces | `test_email_is_trimmed_before_it_is_validated` |
| G1 | `continue` → `break` in the expiry sweep | **Infection:** no test had a confirmed booking ahead of an elapsed hold | `test_expiry_sweep_skips_other_bookings_and_counts_every_expiry` |
| G3 | `list_seats` skips expiring old holds | **Propagation:** no test listed seats while a hold had expired | `test_list_seats_releases_an_elapsed_hold` |
| G9 | wrong ids in error messages | **Revealability:** tests checked only the exception type | `test_error_details_name_the_flight_seat_and_booking` |
| G17 | error codes and HTTP statuses (19 of 107) | **Revealability** | `test_error_handler_maps_each_domain_error` |
| G15 | I1/V2: hold-path row lock deleted | **Propagation**, needs a thread race | `test_seat_lock_serialises_two_holds_on_one_seat` |

**Example test** (`tests/test_mutation_survivors.py:43`):
```python
def test_hold_minutes_boundary_and_default(store, clock) -> None:
    with pytest.raises(ValueError, match="^hold_minutes must be positive$"):
        _service(store, clock, hold_minutes=0)           # kills `< 0`, deleted guard

    one_minute = _service(store, clock, hold_minutes=1)  # kills `<= 1`
    held = one_minute.hold_seat("flt-100", "flt-100-1A", "Ada Lovelace", "ada@example.com")
    assert held.expires_at == START + timedelta(minutes=1)

    default = _service(store, clock)                     # kills default 15 -> 16
    held = default.hold_seat("flt-100", "flt-100-1B", "Alan Turing", "alan@example.com")
    assert held.expires_at == START + timedelta(minutes=15)
```

**Flaky (thread-timing) tests.** The row-lock mutants only show up when two
threads interleave. The original threaded test killed a deleted `hold_seat`
lock in only 0–3 of 20 runs. Instead of retrying a flaky test, I made the race
deterministic: a store wrapper stops both threads at a `threading.Barrier`
after they read the seat and before either writes. Without the lock both
threads win; with it the second thread waits. The new test passed 15 of 15
runs on the real code and killed I1 and V2 in 5 of 5 runs each. No test in the
suite uses retries.

---

## 5. Evidence

### 5.1 Coverage (statement + branch)

**Terminal output:** `docs/evidence/02-pytest-coverage.txt`
```
# Full test suite with statement + branch coverage

$ python -m pytest -q -p no:cacheprovider --cov=app --cov-branch --cov-report=term-missing
........................................................................ [ 75%]
........................                                                 [100%]
---------- coverage: platform linux, python 3.10.12-final-0 ----------
Name                              Stmts   Miss Branch BrPart  Cover   Missing
-----------------------------------------------------------------------------
app/__init__.py                       0      0      0      0   100%
app/api/__init__.py                   0      0      0      0   100%
app/api/bookings.py                  19      0      0      0   100%
app/api/deps.py                       4      0      0      0   100%
app/api/errors.py                     8      0      2      0   100%
app/api/flights.py                   16      0      0      0   100%
app/api/router.py                    15      0      0      0   100%
app/domain/__init__.py                0      0      0      0   100%
app/domain/clock.py                  16      2      2      1    83%   12, 20
app/domain/enums.py                  11      0      0      0   100%
app/domain/errors.py                 39      0      2      0   100%
app/domain/models.py                 35      0      0      0   100%
app/domain/rules.py                   8      0      4      0   100%
app/domain/validation.py             15      0      6      0   100%
app/main.py                          20      1      0      0    95%   20
app/repositories/__init__.py          3      0      0      0   100%
app/repositories/base.py             15      0      0      0   100%
app/repositories/postgres.py        181      6     36     10    93%   38, 168, 172->186, 177->179, 182->184, 187->exit, 196, 319, 345, 420
app/schemas.py                       66      2      4      2    94%   41, 63
app/seed.py                          17      0      6      0   100%
app/services/__init__.py              0      0      0      0   100%
app/services/booking_service.py     145      0     48      0   100%
app/services/payment.py              18      0      4      0   100%
-----------------------------------------------------------------------------
TOTAL                               651     11    114     13    97%
```

**Thresholds and gaps.**
- `booking_service.py`, `rules.py`, `validation.py` and `payment.py` are at
  **100%** statement and branch coverage.
- The missed lines are almost all outside the booking rules:
  - `postgres.py` (93%): connection-error and defensive branches;
  - `clock.py`: the real system clock, which tests replace with a fake;
  - `main.py`: production startup;
  - `schemas.py`: two validator branches.
- I did not set a coverage gate. The original 76-test suite already had about
  96% branch coverage, yet it scored only 85.5% on mutation. That gap is the
  main finding of this section, so a coverage target alone was not a useful
  goal.

### 5.2 Mutation score: mutmut (682 mutants)

**Terminal output:** `docs/evidence/04-mutmut-run.txt`
```
# mutmut: 682 mutants over the five rule and persistence modules
$ mutmut run --max-children 1
Generating mutants
Generating mutants
    done in 1681ms (5 files mutated, 0 ignored, 0 unmodified)
    done
Running mutation testing
682/682  🎉 589 🫥 0  ⏰ 9  🤔 0  🙁 84  🔇 0  🧙 0
elapsed: 627 s
legend: 🎉 killed  🫥 no tests  ⏰ timeout  🤔 suspicious  🙁 survived  🔇 skipped
```

**Terminal output (survivors, first lines):** `docs/evidence/05-mutmut-survivors.txt`
```
# mutmut results: every mutant that was not killed

$ mutmut results
    app.services.booking_service.xǁBookingServiceǁconfirm_booking__mutmut_73: survived
    app.services.booking_service.xǁBookingServiceǁconfirm_booking__mutmut_84: survived
    app.repositories.postgres.x__utc__mutmut_2: survived
    app.repositories.postgres.x__utc__mutmut_3: survived
    app.repositories.postgres.xǁPostgresBookingStoreǁ__init____mutmut_1: survived
    ... (84 survivors in total)
```

| Module | Mutants | Equivalent | Original 76 tests: course / slides | Final 96 tests: course / slides |
| --- | ---: | ---: | ---: | ---: |
| `booking_service.py` | 263 | 2 | 82.0% / 81.4% | **100%** / 99.2% |
| `rules.py` | 7 | 0 | 100% / 100% | **100%** / 100% |
| `validation.py` | 16 | 0 | 62.5% / 62.5% | **100%** / 100% |
| `payment.py` | 26 | 0 | 88.5% / 88.5% | **100%** / 100% |
| `postgres.py` | 370 | 60 | 89.0% / 74.6% | **92.9%** / 77.8% |
| **All** | **682** | **62** | **85.5% / 77.7%** | **96.5% / 87.7%** |

![Mutation score per module](figures/mutation-scores.png)

**Threshold.** My target was 100% on the four rule modules and at least 90%
(course formula) overall. Both were met.

**Remaining gaps.** Of the 84 survivors:
- **62 are equivalent**, each group with a written reason. Examples:
  - 33 SQL keyword-case changes (`SELECT` → `select`; PostgreSQL ignores case);
  - 8 changes to an `aborted` flag that PostgreSQL makes irrelevant, pinned by
    `test_commit_after_a_unique_violation_keeps_nothing`;
  - 8 redundant halves of the unique-index check;
  - 13 in unreachable branches or fields that are never read.
- **22 are killable but outside the booking rules:**
  - 15 connection-pool tuning values (`max_size=16` → `17`);
  - 7 internal developer error messages.

### 5.3 Mutation score: hand-made mutants (55)

**Terminal output:** `docs/evidence/06-manual-mutants.txt`
```
# Hand-made Chapter 9 mutants (SDL, ABS, UOI, SVR, BOMB/FAIL, integration)

$ python tools/manual_mutants.py --repeat 20
baseline: 96 passed
S1   killed   test_get_booking_reports_expiry
S2   killed   test_http_booking_flow
S3   killed   test_hold_confirm_and_block_second_reservation
S4   killed   test_cancel_hold_and_confirmed_booking
S5   killed   test_http_booking_flow
S6   killed   test_passenger_name_accepts_80_and_rejects_81
S7   killed   test_hold_minutes_boundary_and_default
R1   killed   test_get_booking_reports_expiry
R2   killed   test_http_booking_flow
R3   killed   test_seat_on_another_flight_is_not_found
R4   killed   test_expiry_does_not_release_a_seat_owned_by_another_booking
A1   killed   test_negative_price_is_an_invalid_amount
A2   killed   test_negative_price_is_an_invalid_amount
A3   killed   test_http_booking_flow
U1   killed   test_http_booking_flow
U2   killed   test_http_booking_flow
U3   killed   test_http_booking_flow
V1   killed   test_http_booking_flow
V2   killed   test_seat_lock_serialises_two_holds_on_one_seat (repeat 0/20)
V3   killed   test_email_is_trimmed_before_it_is_validated
V4   killed   test_duplicate_passenger_wins_over_unavailable_seat
B1   killed   test_expiry_does_not_release_a_seat_owned_by_another_booking
B2   killed   test_passenger_validation
B3   killed   test_get_flight_returns_the_seeded_flight
B4   killed   test_passenger_name_accepts_80_and_rejects_81
B5   killed   test_non_positive_amount_is_a_payment_failure
K1   killed   test_passenger_name_accepts_80_and_rejects_81
K2   killed   test_passenger_name_accepts_80_and_rejects_81
K3   killed   test_http_booking_flow
K4   killed   test_email_domain_needs_a_dot
I1   killed   test_seat_lock_serialises_two_holds_on_one_seat (repeat 0/20)
I2   killed   test_only_one_concurrent_confirm_wins (repeat 0/20)
I3   survived  (repeat 0/20)
I4   killed   test_http_booking_flow
I5   killed   test_http_booking_flow
I6   killed   test_get_booking_reports_expiry
I7   killed   test_cancel_expired_or_failed_booking_is_rejected
I8   killed   test_expired_hold_is_not_charged
I9   killed   test_S5_S1_expired_hold_then_another_passenger_holds
I10  killed   test_list_seats_releases_an_elapsed_hold
I11  killed   test_duplicate_passenger_wins_over_unavailable_seat
I12  killed   test_duplicate_passenger_wins_over_unavailable_seat
I13  killed   test_error_details_name_the_flight_seat_and_booking
I14  killed   test_error_details_name_the_flight_seat_and_booking
I15  killed   test_duplicate_passenger_wins_over_unavailable_seat
I16  killed   test_hold_confirm_and_block_second_reservation
I17  survived  (repeat 0/20)
I18  killed   test_http_booking_flow
I19  killed   test_http_booking_flow
I20  killed   test_http_booking_flow
I21  killed   test_get_booking_reports_expiry
I22  killed   test_http_booking_flow
I23  killed   test_hold_confirm_and_block_second_reservation
I24  killed   test_health_flights_and_seat_filter
I25  killed   test_http_booking_flow

53 of 55 killed on the full-suite run. app/ unchanged.
```

| Operator | Original 76 tests | Final 96 tests |
| --- | ---: | ---: |
| SDL | 6/7 | 7/7 |
| ROR trueOp/falseOp | 4/4 | 4/4 |
| ABS | 1/3 | 3/3 |
| UOI | 3/3 | 3/3 |
| SVR | 2/4 | 4/4 |
| BOMB / FAIL | 4/5 | 5/5 |
| Constants | 3/4 | 4/4 |
| IMCD | 9/12 | 11/12 |
| IPEX | 2/4 | 4/4 |
| IPVR | 2/3 | 2/3 |
| IUOI | 2/2 | 2/2 |
| IREM | 4/4 | 4/4 |
| **All** | **42/55 (76.4%)** | **53/55 (96.4%)** |

**Remaining gap:** I3 and I17, the row lock in `_release_seat`. These are not
equivalent. Killing them needs a cancel or expiry racing a confirm on the same
seat. The same barrier technique would work, and this is left as future work.

### 5.4 Error modules (107 mutants)

Before the new test, 88 of 107 were killed (82.2%). After
`test_error_handler_maps_each_domain_error` was added, **107 of 107 (100%)**
were killed.

### 5.5 Weak vs strong killing

**Terminal output:** `docs/evidence/07-weak-vs-strong.txt`
```
# Weak vs strong killing demo

$ python tools/weak_mutation_demo.py
Example 1: ROR `expires_at > now` -> `expires_at >= now`
  1 s before deadline  original=True  mutant=True  infected=False
  at deadline          original=False mutant=True  infected=True
  -> weakly killed at the deadline; strongly killed by test_hold_is_inactive_at_expiry_boundary

Example 2: `state.aborted = True` -> `state.aborted = False` in save_booking
  state right after statement: original aborted=True  mutant aborted=False  -> infected=True (weak kill)
  final output: original raised=DuplicateReservation, rows kept=0; mutant raised=DuplicateReservation, rows kept=0  -> output differs=False (strong kill)
  -> weakly killed, strongly equivalent: PostgreSQL rolls back the aborted transaction anyway
```

The second example is weakly killed, because the flag differs right after the
statement. It is not strongly killed, because the database ends in the same
state. Our scores use strong killing, so this mutant counts as equivalent.

---

## 6. Continuous integration

| Workflow | Trigger | What it runs |
| --- | --- | --- |
| `.github/workflows/tests.yml` | every push and pull request | Installs from `requirements.txt`, starts a `postgres:16` service container, waits for `pg_isready`, runs `pytest --cov=app --cov-report=term-missing` |
| `.github/workflows/mutation.yml` | push to `main`, weekly, or by hand | Same Postgres service, then `mutmut run --max-children 1`. Uploads the log and survivor list as artifacts, and **fails if survivors rise above the recorded baseline of 84**. |

Mutation testing takes 10–17 minutes, so it does not run on every pull
request. The regular test job stays fast, and mutation acts as a regression
gate on `main`.

**Flaky tests.** There are no retries. Thread-timing behaviour is made
deterministic with barriers (section 4). If PostgreSQL is unreachable, pytest
stops at once with a clear message instead of failing every test, so a
database outage is never counted as a killed mutant. `manual_mutants.py` also
refuses to start unless the clean suite passes first.

---

## 7. Reproducibility

- **Containerised database:** `docker-compose.yml` pins `postgres:16`. The
  schema and seed data are files in the repo (`docs/postgres.sql`,
  `docs/seed.sql`), and the test database is reseeded before every test, so
  every run starts from the same data snapshot.
- **Pinned versions:**
  - `requirements.txt` gives version ranges;
  - the exact versions used are recorded in `docs/evidence/01-environment.txt`
    (Python 3.10.12, pytest 8.4.2, coverage 7.16.2, mutmut 3.9.0,
    psycopg 3.3.9);
  - CI pins Python 3.10 and mutmut 3.9.0.
- **Determinism:** a fake clock controls time. The only randomness is thread
  scheduling, which the barrier tests control.
- **Platform:** mutmut 3 does not run on native Windows. Use WSL, Linux or
  macOS.

**Commands** (from the repo root, inside WSL or Linux):
```bash
docker compose up -d db                       # PostgreSQL 16 on port 5433
pip install -r requirements.txt mutmut==3.9.0

pytest --cov=app --cov-branch --cov-report=term-missing   # tests + coverage
mutmut run --max-children 1                   # 682 mutants, 10-17 min
mutmut results                                # list survivors
mutmut show <mutant-name>                     # see one mutant's diff
python tools/manual_mutants.py --repeat 20    # 55 hand-made mutants
python tools/weak_mutation_demo.py

bash tools/collect_evidence.sh                # all of the above -> docs/evidence/
```
