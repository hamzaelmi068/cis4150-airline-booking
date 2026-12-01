# Mutation testing

This note records the mutation testing of the booking backend (Daman),
following Ammann & Offutt, Chapter 9 (syntax-based testing: source-code
mutation and integration mutation). It answers one question: if a small fault
is planted in the code, does the test suite notice?

## Terms (Chapter 9)

- **Mutant**: a copy of the program with one small syntactic change, made by a
  *mutation operator* (for example ROR: `<=` becomes `<`).
- **Killed**: some test gives a different result on the mutant than on the
  original program. **Survived**: every test still passes.
- **Equivalent mutant**: a mutant that behaves exactly like the original for
  every possible input, so no test can kill it. We include mutants in
  unreachable (infeasible) code in this group. Equivalence is decided by
  reasoning; we state the reason for each group below.
- **RIP model.** A test kills a mutant only if it:
  1. **Reaches** the mutated statement,
  2. **Infects** the state (the state right after that statement differs), and
  3. **Propagates** the difference to the output.

  The 2nd edition adds a fourth step, *Revealability*: the test oracle must
  actually check the output that differs. We use it where it explains a
  survivor.
- **Strong vs weak killing.** Strong killing means the final output differs;
  weak killing means only the state right after the mutated statement differs.
  **All our runs measure strong killing**: a mutant counts as killed only when a
  pytest assertion fails, an exception escapes, or the run times out.
  `tools/weak_mutation_demo.py` shows the difference on two of our mutants
  (see "Weak vs strong" below).
- **Mutation score.** We report two formulas:
  - **Course formula (headline):** killed / (total − equivalent).
  - **Slides 9.1 formula:** killed / all mutants.
  - Timeouts count as killed in both. A hang is a different output, and that
    is mutmut's convention too.

## How the mutants were made

There are three sources, because one tool does not cover Chapter 9:

1. **mutmut 3.9**: automatic source-code mutation of the five rule and
   persistence modules (682 mutants).
2. **`tools/manual_mutants.py`**: 55 hand-made mutants for the operators
   mutmut does not generate, including all the integration operators.
3. **A separate mutmut run on the error modules**
   (`tools/mutmut-errors.toml`, 107 mutants): the API error contract. It is
   kept apart so that the 682-mutant numbers stay comparable across runs.

Modules mutated by mutmut:

| File | What it holds | Mutants |
| --- | --- | ---: |
| `app/services/booking_service.py` | every booking transition | 263 |
| `app/domain/rules.py` | `is_active_reservation` | 7 |
| `app/domain/validation.py` | passenger name and email checks | 16 |
| `app/services/payment.py` | simulated payment gateway | 26 |
| `app/repositories/postgres.py` | PostgreSQL store, row lock, unique-index translation | 370 |
| `app/domain/errors.py`, `app/api/errors.py` (separate run) | error codes, HTTP statuses, error body | 107 |

Routes, schemas and models hold no rules and were not mutated.

### Course operators vs mutmut 3.9

The table below is built from mutmut 3.9's own operator list
(`mutmut/mutation/mutators.py`). "Partial" means mutmut makes only some of the
course's replacements.

| Course operator | What it does | mutmut 3.9 | Hand mutants |
| --- | --- | --- | --- |
| AOR | arithmetic operator replacement | Partial: one swap each (`+`↔`-`, `*`↔`/`); `+=` → `-=` and `+=` → `=` | U3 (with UOI) |
| ROR | relational operator replacement, plus trueOp/falseOp | Partial: one neighbour only (`<`↔`<=`, `>`↔`>=`, `==`↔`!=`, `is`↔`is not`, `in`↔`not in`); no trueOp/falseOp for a comparison | R1–R4 (trueOp/falseOp) |
| COR / LCR | logical connector replacement | Partial: `and`↔`or` only | R1, R2 replace one clause with a constant |
| ABS | wrap an expression in `abs()` / `-abs()` | Not generated | A1–A3 |
| UOI | insert a unary operator (`-x`, `not x`) | Not generated; mutmut only *deletes* `not` / `~` | U1–U3 |
| SVR | replace a variable with another in-scope variable of the same type | Not generated | V1–V4 |
| SDL | delete a statement | Not generated; the closest are `x = y` → `x = None` and `continue` → `break` | S1–S7 |
| BOMB / FAIL | replace a statement with a crash | Not generated | B1–B5 |
| (constants) | change a literal | Only inside functions (`n` → `n+1`, string changes); **module-level constants are never mutated** | K1–K4 |
| IPVR | integration: replace a call argument with another variable | Partial: an argument becomes `None` or is dropped (a constant, not another variable) | I16–I18, V2 |
| IUOI | integration: unary operator on an argument or result | Not generated | I19, I20 |
| IPEX | integration: swap two arguments of the same type | Not generated | I12–I15 |
| IMCD | integration: delete a call, or use a default for its return value | Partial: `x = call()` → `x = None`; a call statement is never deleted | I1–I11, I25 |
| IREM | integration: change a return expression | Partial: `return True` ↔ `return False`, and operators inside a return | I21–I24 |

mutmut also makes changes that are not on the Chapter 9 list: string wrap and
case, `lower`↔`upper`, lambda bodies, and forcing a ternary down each branch.

### Subsumption: why 96% branch coverage still let mutants through

Chapter 9 shows that mutation with ROR (including trueOp/falseOp) subsumes
branch coverage, and that SDL or BOMB subsumes statement coverage. The reverse
does not hold:
- Branch coverage needs only **Reachability**: the branch must be taken.
- Killing a mutant also needs **Infection** and **Propagation**, and a test
  that checks the result.

That is why the original 76 tests reached 96% branch coverage but only a 77.7%
mutation score (85.5% by the course formula).

The other coverage criteria in this project line up the same way:
- `rules.py` holds the predicate that Ramy covered with CACC
  (`docs/logic-coverage.md`). It scored **100% in every run**, because CACC
  already makes each clause decide the outcome.
- The graph tests (`docs/graph-coverage.md`) cover every booking and seat
  transition, and the original suite killed every hand mutant that deletes a
  state change: S1–S5 and I4–I9. The misses were elsewhere:
  - `list_seats` (I10), which is not a graph edge;
  - the row locks (I1, I3, V2, I17), which only matter when threads overlap;
  - boundaries that ISP had not listed (S7, A1, A2, V3, K4).
- Edge coverage says nothing about loop order inside one transition, which is
  where G1 below hid.

Note that mutmut's ROR is partial (no trueOp/falseOp), so mutmut alone does not
give the subsumption guarantee. R1–R4 add those mutants by hand for the main
predicates.

## Setup and reproduce

The tests share one `booking_test` database, so mutants run one at a time
(`--max-children 1`).
- One full mutmut run takes **10–17 minutes** (four runs measured: 10m25s,
  14m26s, 16m10s and 16m58s).
- The error-module run takes about 1 minute.
- The hand-made mutants take about 10 minutes with 20 repeats.

mutmut 3 does not run on native Windows, so use WSL, Linux or macOS. Start
PostgreSQL first (`docker compose up -d db`).

```bash
pip install -r requirements.txt mutmut
mutmut run --max-children 1          # config: pyproject.toml
mutmut results                       # list survivors
mutmut show <mutant-name>            # diff of one mutant

python tools/manual_mutants.py --repeat 20                 # hand mutants
python tools/manual_mutants.py --only I1,I2,I3,V2,I17 --repeat 10 --repeat-full
python tools/manual_mutants.py --ignore tests/test_mutation_survivors.py   # ~original suite
python tools/weak_mutation_demo.py

# error modules, from a scratch copy so pyproject.toml is not overwritten
cp -r app tests docs pytest.ini /tmp/mut-errors/ && cp tools/mutmut-errors.toml /tmp/mut-errors/pyproject.toml
cd /tmp/mut-errors && mutmut run --max-children 1
```

`tools/manual_mutants.py` works like this:
1. It copies `app/`, `tests/` and `docs/` to a temporary folder.
2. It applies one exact text substitution at a time; the text must occur
   exactly once.
3. It runs pytest and records killed (exit 1), survived (exit 0) or error.
4. It restores the file before the next mutant.

The script refuses to start if the unmutated suite fails or PostgreSQL is down,
so a database outage is never counted as a kill. It also hashes `app/` before
and after, to prove the working tree is untouched.

## Results

### mutmut, 682 mutants

| File | Mutants | Equivalent | Run 1: 76 tests, killed (+timeout) | Run 1 course / slides | Final: 96 tests, killed (+timeout) | Final course / slides |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `booking_service.py` | 263 | 2 | 214 | 82.0% / 81.4% | 261 | **100%** / 99.2% |
| `rules.py` | 7 | 0 | 7 | 100% / 100% | 7 | **100%** / 100% |
| `validation.py` | 16 | 0 | 10 | 62.5% / 62.5% | 16 | **100%** / 100% |
| `payment.py` | 26 | 0 | 23 | 88.5% / 88.5% | 26 | **100%** / 100% |
| `postgres.py` | 370 | 60 | 266 (+10) | 89.0% / 74.6% | 278 (+10) | **92.9%** / 77.8% |
| **Total** | **682** | **62** | **520 (+10)** | **85.5% / 77.7%** | **588 (+10)** | **96.5% / 87.7%** |

Notes on the table:
- **Course score** = killed / (682 − 62). **Slides score** = killed / 682.
- Counting timeouts as survivors instead, the final course score is
  588 / 620 = 94.8%.
- The intermediate run with 85 tests scored 596 / 620 = 96.1% (course) and
  87.4% (slides).
- All 10 timeouts are in `postgres.py`: 9 in pool setup in `connect`, where a
  wrong setting makes the pool wait for a connection, and 1 in `_run`.
- No `app/` code changed between runs. Only tests were added.
- The final run used the final suite, except for one later refactor of
  `test_error_handler_maps_each_domain_error`, which touches none of these five
  modules.

![Mutation score per module](figures/mutation-scores.png)

### Hand-made mutants, 55 mutants

Original 76 tests: **42 of 55 killed (76.4%)**. Final 96 tests: **53 of 55
killed (96.4%)**. None of them is equivalent. "Killed by" is the first failing
test in run order.

| ID | Operator | File | Mutation | Original 76 tests | Final 96 tests | Killed by (final) |
| --- | --- | --- | --- | --- | --- | --- |
| S1 | SDL | booking_service | `_expire_elapsed`: drop the seat release | killed | killed | `test_get_booking_reports_expiry` |
| S2 | SDL | booking_service | `confirm_booking`: drop saving `payment_failed` | killed | killed | `test_http_booking_flow` |
| S3 | SDL | booking_service | `confirm_booking`: drop marking the seat booked | killed | killed | `test_hold_confirm_and_block_second_reservation` |
| S4 | SDL | booking_service | `cancel_booking`: drop saving the cancellation | killed | killed | `test_cancel_hold_and_confirmed_booking` |
| S5 | SDL | booking_service | `hold_seat`: drop saving the new hold | killed | killed | `test_http_booking_flow` |
| S6 | SDL | validation | drop the name-length check | killed | killed | `test_passenger_name_accepts_80_and_rejects_81` |
| S7 | SDL | booking_service | drop the `hold_minutes` guard | survived | killed | `test_hold_minutes_boundary_and_default` |
| R1 | ROR trueOp | rules | `expires_at > now` → `True` | killed | killed | `test_get_booking_reports_expiry` |
| R2 | ROR falseOp | rules | `expires_at > now` → `False` | killed | killed | `test_http_booking_flow` |
| R3 | ROR falseOp | booking_service | `seat.flight_id != flight_id` → `False` | killed | killed | `test_seat_on_another_flight_is_not_found` |
| R4 | ROR falseOp | booking_service | `seat.booking_id != booking.id` → `False` | killed | killed | `test_expiry_does_not_release_a_seat_owned_by_another_booking` |
| A1 | ABS | payment | `amount_cents <= 0` → `abs(amount_cents) <= 0` | survived | killed | `test_negative_price_is_an_invalid_amount` |
| A2 | ABS | booking_service | charge `abs(price)` | survived | killed | `test_negative_price_is_an_invalid_amount` |
| A3 | ABS | booking_service | charge `-abs(price)` | killed | killed | `test_http_booking_flow` |
| U1 | UOI | payment | `token in DECLINE_TOKENS` → `not (…)` | killed | killed | `test_http_booking_flow` |
| U2 | UOI | rules | `status == CONFIRMED` → `not (…)` | killed | killed | `test_http_booking_flow` |
| U3 | UOI | booking_service | `now + hold` → `now + -hold` | killed | killed | `test_http_booking_flow` |
| V1 | SVR | rules | `expires_at > now` → `expires_at > expires_at` | killed | killed | `test_http_booking_flow` |
| V2 | SVR | booking_service | `lock_seat(seat_id)` → `lock_seat(flight_id)` | survived | killed | `test_seat_lock_serialises_two_holds_on_one_seat` |
| V3 | SVR | validation | validate raw `email`, not `cleaned` | survived | killed | `test_email_is_trimmed_before_it_is_validated` |
| V4 | SVR | booking_service | duplicate check: `expires_at` → `created_at` | killed | killed | `test_duplicate_passenger_wins_over_unavailable_seat` |
| B1 | BOMB | booking_service | `_release_seat` early `return` → crash | killed | killed | `test_expiry_does_not_release_a_seat_owned_by_another_booking` |
| B2 | FAIL | booking_service | blank-id `InvalidRequest` → `RuntimeError` | killed | killed | `test_passenger_validation` |
| B3 | BOMB | booking_service | `get_flight` success `return` → crash | survived | killed | `test_get_flight_returns_the_seeded_flight` |
| B4 | FAIL | validation | name-length `ValueError` → `RuntimeError` | killed | killed | `test_passenger_name_accepts_80_and_rejects_81` |
| B5 | BOMB | payment | invalid-amount `return` → crash | killed | killed | `test_non_positive_amount_is_a_payment_failure` |
| K1 | constant | validation | `MAX_NAME_LENGTH` 80 → 81 | killed | killed | `test_passenger_name_accepts_80_and_rejects_81` |
| K2 | constant | validation | `MAX_NAME_LENGTH` 80 → 79 | killed | killed | `test_passenger_name_accepts_80_and_rejects_81` |
| K3 | constant | payment | drop `insufficient_funds` from `DECLINE_TOKENS` | killed | killed | `test_http_booking_flow` |
| K4 | constant | validation | `EMAIL_RE` without the dot in the domain | survived | killed | `test_email_domain_needs_a_dot` |
| I1 | IMCD | booking_service | `hold_seat` → `lock_seat` deleted | survived | killed | `test_seat_lock_serialises_two_holds_on_one_seat` |
| I2 | IMCD | booking_service | `confirm_booking` → `lock_seat` deleted | killed | killed | `test_only_one_concurrent_confirm_wins` |
| I3 | IMCD | booking_service | `_release_seat` → `lock_seat` deleted | survived | **survived** | - |
| I4 | IMCD | booking_service | declined path → `_release_seat` deleted | killed | killed | `test_http_booking_flow` |
| I5 | IMCD | booking_service | `cancel_booking` → `_release_seat` deleted | killed | killed | `test_http_booking_flow` |
| I6 | IMCD | booking_service | `get_booking` → `_expire_elapsed` deleted | killed | killed | `test_get_booking_reports_expiry` |
| I7 | IMCD | booking_service | `cancel_booking` → `_expire_elapsed` deleted | killed | killed | `test_cancel_expired_or_failed_booking_is_rejected` |
| I8 | IMCD | booking_service | `confirm_booking` → `_expire_elapsed` deleted | killed | killed | `test_expired_hold_is_not_charged` |
| I9 | IMCD | booking_service | `hold_seat` → `_expire_elapsed` deleted | killed | killed | `test_S5_S1_expired_hold_then_another_passenger_holds` |
| I10 | IMCD | booking_service | `list_seats` → `_expire_elapsed` deleted | survived | killed | `test_list_seats_releases_an_elapsed_hold` |
| I11 | IMCD | booking_service | duplicate-check call → its default `False` | killed | killed | `test_duplicate_passenger_wins_over_unavailable_seat` |
| I12 | IPEX | booking_service | `list_bookings_for_passenger(email, flight_id)` | killed | killed | `test_duplicate_passenger_wins_over_unavailable_seat` |
| I13 | IPEX | booking_service | `DuplicateReservation(flight_id, email)` | survived | killed | `test_error_details_name_the_flight_seat_and_booking` |
| I14 | IPEX | booking_service | `SeatNotFound(flight_id, seat_id)` | survived | killed | `test_error_details_name_the_flight_seat_and_booking` |
| I15 | IPEX | booking_service | rule call: `expires_at` ↔ `now` | killed | killed | `test_duplicate_passenger_wins_over_unavailable_seat` |
| I16 | IPVR | booking_service | `charge(booking_id=booking.seat_id)` | killed | killed | `test_hold_confirm_and_block_second_reservation` |
| I17 | IPVR | booking_service | `_release_seat` → `lock_seat(booking.id)` | survived | **survived** | - |
| I18 | IPVR | booking_service | `normalize_email(passenger_name)` | killed | killed | `test_http_booking_flow` |
| I19 | IUOI | booking_service | `charge(amount_cents=-price)` | killed | killed | `test_http_booking_flow` |
| I20 | IUOI | booking_service | `if not _passenger_has_active_reservation(…)` | killed | killed | `test_http_booking_flow` |
| I21 | IREM | booking_service | `_expire_elapsed` returns `expired + 1` | killed | killed | `test_get_booking_reports_expiry` |
| I22 | IREM | validation | `normalize_email` returns the raw input | killed | killed | `test_http_booking_flow` |
| I23 | IREM | validation | `normalize_name` returns the raw input | killed | killed | `test_hold_confirm_and_block_second_reservation` |
| I24 | IREM | api/errors | every error becomes HTTP 400 | killed | killed | `test_health_flights_and_seat_filter` |
| I25 | IMCD | api/errors | `booking_id` dropped from the error body | killed | killed | `test_http_booking_flow` |

Two of your examples were already mutmut mutants and were killed:
- UOI `if not result.success` → `if result.success` is `confirm_booking__mutmut_44`.
- IREM `_passenger_has_active_reservation` returning the opposite is mutants 1–12
  of that function.

### Concurrency: the row-lock mutants

`docs/postgres.sql` has no constraint that stops two active bookings on one
seat. The `FOR UPDATE` row lock taken by `lock_seat` is the only guard, so
deleting that call is the integration fault that matters most here. These
mutants depend on thread timing, so each was rerun: alone, with its own test
20 times, and as part of the full suite 10 times.

| Mutant | Original 76 tests: own test alone | Final suite: own test alone | Final suite: full suite ×10 |
| --- | ---: | ---: | ---: |
| I1 `hold_seat` lock deleted | 3/20 | 0/20 | 10/10 |
| V2 `hold_seat` locks the wrong row | 2/20 | 0/20 | 10/10 |
| I2 `confirm_booking` lock deleted | 0/20 | 0/20 | 10/10 |
| I3 `_release_seat` lock deleted | 0/20 | 0/20 | 0/10 |
| I17 `_release_seat` locks the wrong row | 0/20 | 0/20 | 0/10 |

What this shows:
- The threaded test `test_only_one_concurrent_hold_wins` almost never kills a
  missing hold lock: 0–3 kills in 20 runs. This is the mutation-testing answer
  to the open point "no mutant removed `FOR UPDATE`". It also agrees with the
  safeguard-removal experiment in the paper, where the eight-way hold race had
  one winner in every run without the lock.
- `test_only_one_concurrent_confirm_wins` kills I2 in every full-suite run but
  in no isolated run. A likely cause, not yet proven:
  - The connection pool starts with one connection (`min_size=1`).
  - In an isolated run, threads queue while new connections open, so they run
    one after another.
  - In the full suite the pool is already warm, so the threads really do
    overlap.
- **Fix:** `test_seat_lock_serialises_two_holds_on_one_seat` forces the
  interleaving. A store wrapper makes both threads meet at a barrier after
  reading the seat and before writing it.
  - With the lock, the second thread blocks in `lock_seat` and the holds run
    in turn.
  - Without the lock, both threads see the seat free and both win.
  - It passed 15 of 15 runs on the real code and killed I1 and V2 in 5 of 5
    runs each.
- **I3 and I17 remain**, and they are a real gap, not equivalent mutants. To
  kill them, a test would have to race a cancel or expiry against a confirm on
  the same seat. That is future work, and the same barrier technique would
  apply.

### Error modules, 107 mutants (separate run)

- **Before:** 88 of 107 killed (82.2%), with the 91-test suite at that point.
  The 19 survivors were real gaps in the API error contract:
  - the codes and HTTP statuses of `InvalidRequest` (400), `SeatNotFound`
    (404) and `HoldExpired` (409),
  - the `PaymentFailedError` message,
  - `str(exc)`,
  - the `"detail"` key of the error body.
- **After:** `test_error_handler_maps_each_domain_error` was added. **107 of
  107 killed (100%)**.

One pitfall is worth knowing. The first version of that test built its error
objects inside `@pytest.mark.parametrize`. That code runs at collection time,
before mutmut switches a mutant on, so those objects came from the original
code and 17 mutants still survived. Building the errors inside the test fixed
it.

## Survivor analysis with RIP

Every survivor from run 1 and from the hand-made mutants was read and given a
RIP verdict.

**Real gaps.** All are fixed by tests in `tests/test_mutation_survivors.py`
unless the table says otherwise.

| # | Mutant(s) | What the old tests failed | Why | Risk if it were a real fault | Killed by |
| --- | --- | --- | --- | --- | --- |
| G1 | `_expire_elapsed`: `continue` → `break` (2) | **Infection** | Without a booking after the `break`, it behaves like `continue`. No test listed a non-held booking or a live hold ahead of an elapsed hold. | One confirmed booking stops every later expired hold from being released | `test_expiry_sweep_skips_other_bookings_and_counts_every_expiry` |
| G2 | `expired += 1` → `expired = 1` | **Infection** | The first increment gives 1 either way, and no test expired two holds in one sweep | `POST /maintenance/expire-holds` reports the wrong count | same |
| G3 | `list_seats`: `now = None`, `_expire_elapsed(None)`, I10 | **Propagation** | `now` was wrong, but it is only compared when a held booking exists. No test listed seats with one, or with an elapsed one. | Seat map shows expired holds as taken | `test_list_seats_releases_an_elapsed_hold` |
| G4 | `get_flight`: `flight = None`, B3 | **Infection** | Only an unknown id was tested, where the store already returns `None` | `GET /flights/{id}` returns 404 for every flight | `test_get_flight_returns_the_seeded_flight` |
| G5 | `hold_minutes <= 0` → `< 0` / `<= 1`; default 15 → 16; S7 | **Infection**; **Reachability** for the default | Every test passed `hold_minutes=15`, where all variants agree. No call used the default. | A zero-minute hold is accepted; the hold window silently changes | `test_hold_minutes_boundary_and_default` |
| G6 | `confirmed_at=now` → `None` or removed | **Revealability** | The wrong value reached the returned booking, but no test read `confirmed_at` | Confirmation time lost | `test_confirmed_and_cancelled_fields_survive_a_database_round_trip` |
| G7 | confirmation code `.upper()` → `.lower()` | **Revealability** | The test checked the length, not the characters | Codes change format | same |
| G8 | `result.reason or "declined"` → other text | **Reachability** | The simulated gateway always gives a reason, so the fallback never ran | Wrong `failure_reason` for a gateway that declines without a reason | `test_decline_without_a_reason_is_recorded_as_declined` |
| G9 | error ids → `None`; message text changed; I13, I14 | **Revealability** | The wrong id reached the exception and the API `detail`, but tests checked only the exception type | `detail` names the wrong flight, seat or booking | `test_error_details_name_the_flight_seat_and_booking`, `test_confirm_rejects_a_seat_mismatch_with_a_named_error`, new assertion in `test_postgres_unique_index_becomes_duplicate_reservation` |
| G10 | row reader: `confirmed_at`, `cancelled_at`, `payment_reference` read as `None` | **Revealability** | Nothing read these columns back from PostgreSQL | Stored confirmation data comes back empty | round-trip test (G6) |
| G11 | `amount_cents <= 0` → `<= 1`; `False` → `None` | **Infection** for `<= 1` (0 and 100 agree); **Revealability** for `None` (`not None` is true, like `not False`) | as stated | 1-cent charges declined; `success` is not a real boolean | `test_payment_amount_boundary_and_failure_flag` |
| G12 | A1, A2: `abs()` on the amount | **Infection** | Every seat price is positive, so `abs(x) == x` | A negative price would be charged instead of rejected | `test_negative_price_is_an_invalid_amount` |
| G13 | V3: validate raw `email` | **Infection** of the predicate | The test emails differed from their cleaned form only by case, which the regex accepts either way | Valid emails with spaces rejected | `test_email_is_trimmed_before_it_is_validated` |
| G14 | K4: `EMAIL_RE` without the dot | **Infection**; mutmut never even creates this mutant (module constant) | No test email had a domain with no dot | `ada@example` accepted | `test_email_domain_needs_a_dot` |
| G15 | I1, V2: hold-path row lock | **Propagation**, nondeterministic | The lock is missing at once (infection), but it shows only if two threads interleave between reading and writing the seat | Two passengers hold one seat | `test_seat_lock_serialises_two_holds_on_one_seat` |
| G16 | `getattr(self._local, "state")` without a default, in `lock_seat` and `save_booking` (mutmut) | **Infection** | The main test thread always has `state` set (to `None`), so both forms return the same. Only a thread that never opened a transaction differs. | `AttributeError` instead of the intended error | `test_lock_seat_outside_a_transaction_on_a_fresh_thread`, `test_store_duplicate_on_a_fresh_thread_is_a_domain_error` |
| G17 | error codes and statuses, `"detail"`, `str(exc)` (error-module run, 19) | **Revealability** | Values reached the HTTP body; nobody checked them for these errors | API clients get wrong codes or statuses | `test_error_handler_maps_each_domain_error` |
| G18 | I3, I17: release-path row lock | **Propagation**, needs a race | Infection is certain (no lock), but it needs a cancel or expiry racing a confirm on the same seat | A cancelled seat could overwrite a confirmed one | **not fixed: future work** |

For G1, PostgreSQL returns rows in no fixed order without `ORDER BY`. The test
therefore wraps the real store so that `list_bookings` returns a known order:
confirmed, live hold, elapsed, elapsed. A `break` at either `continue` then
expires zero holds instead of two.

## Remaining survivors

mutmut leaves **84 survivors** out of 682. **62 are equivalent**, and 22 are
killable but outside the booking rules.

| Group | Count | Example | Kind | Reason |
| --- | ---: | --- | --- | --- |
| SQL keyword / identifier case | 33 | `"SELECT id …"` → `"select id …"` | equivalent | PostgreSQL ignores case in unquoted keywords and names |
| `aborted` flag after a unique violation | 8 | `state.aborted = True` → `False`; the state lookup → `None` (incl. `"state"` → `"STATE"`); `_finish_tx` reset | equivalent | (a) After a violation, PostgreSQL has aborted the transaction. psycopg 3.3.9 sends `COMMIT`, the server answers `ROLLBACK`, and nothing is raised. **Verified, not assumed:** `test_commit_after_a_unique_violation_keeps_nothing` pins it, and fails if psycopg ever changes. (b) The two `_finish_tx` mutants reset the flag on a state object that is discarded right after. |
| Redundant unique-index check | 8 | `constraint == INDEX or INDEX in str(exc)` → `and` / `!=` / `not in`; `exc.diag` variants | equivalent | Every unique violation `save_booking` can raise comes from that one index (the primary key uses `ON CONFLICT`), so both halves are always true |
| Dead or unused code | 8 | `_insert_seats(overwrite=False)` branch; `self._dsn = None` | equivalent (infeasible) | 5 mutants are inside a branch nothing reaches (the only caller passes `overwrite=True`). 2 make `replace_catalog` take that branch, which after `TRUNCATE` inserts the same rows. `_dsn` is assigned and never read. |
| Naive-timestamp branch in `_utc` | 2 | `tzinfo is None` → `is not None` | equivalent (infeasible) | `TIMESTAMPTZ` columns and the `timezone=UTC` session always return aware UTC values |
| `lock_seat` depth guard | 1 | `depth <= 0` → `depth < 0` | equivalent (infeasible) | `depth` is at least 1 whenever a transaction state exists |
| `booking_service.py` | 2 | `failure_reason=None` dropped; `booking_id=confirmed.id` dropped | equivalent | A held booking never has a failure reason, and the seat already points at this booking (checked a few lines earlier) |
| Pool and connection settings | 15 | `max_size=16` → `17`, `timeout=30` → `31` | killable, not booking rules | These change behaviour only under load or outages; pinning them in tests would add nothing |
| Internal `RuntimeError` text | 7 | `"lock_seat must be called inside transaction()"` → `"XX…XX"` | killable, not booking rules | Developer messages, not part of the API. Tests check that the error is raised, not its wording. |

Compared with the first version of this doc:
- **Dead code moved.** The dead-code group (7) and `_dsn` (1) are now counted
  as equivalent. That is the textbook treatment of infeasible mutants.
- **One mutant re-grouped.** `"state"` → `"STATE"` was wrongly counted as SQL
  case; it belongs with the aborted flag.
- **Two mutants were not equivalent.** The two `getattr`-without-default
  mutants were killable (G16) and are now killed.
- **Equivalent count:** 56 → 62.
- **Score on the 85-test run:** 95.2% → 96.1%, with the same mutants and a
  different classification.

## Weak vs strong

`python tools/weak_mutation_demo.py` prints:

```
Example 1: ROR `expires_at > now` -> `expires_at >= now`
  1 s before deadline  original=True  mutant=True  infected=False
  at deadline          original=False mutant=True  infected=True
Example 2: `state.aborted = True` -> `state.aborted = False` in save_booking
  state right after statement: original aborted=True  mutant aborted=False  -> infected=True (weak kill)
  final output: original raised=DuplicateReservation, rows kept=0; mutant raised=DuplicateReservation, rows kept=0  -> output differs=False (strong kill)
```

- **Example 1** is weakly killed at the deadline, and strongly killed by
  `test_hold_is_inactive_at_expiry_boundary`.
- **Example 2** is weakly killed, because the flag differs right after the
  statement. It is not strongly killed, because the database ends up the same.
  So it counts as equivalent under strong mutation, which is what our scores
  measure. Under weak mutation it would count as killed.

## Proposed `app/` changes (not made)

Mutation testing points at three things in the code. None was changed; each
needs the team's agreement.

1. Remove the unreachable `_insert_seats(overwrite=False)` branch and the
   unused `_dsn` field in `postgres.py`. This removes 8 infeasible mutants.
2. Drop the redundant `or ACTIVE_RESERVATION_INDEX in str(exc)` half of the
   unique-violation check, or document it as a fallback for older drivers.
3. Add `CHECK (price_cents >= 0)` to `docs/postgres.sql`, so that a negative
   price (G12) cannot be stored at all.

## Limits

- **Equivalence is decided by reasoning, not proved.** The aborted-flag group
  is the exception: it is pinned by a test.
- **Some of these faults appear only when threads overlap.** mutmut never
  creates them; the hand mutants I1–I3, I17 and V2 do. Threaded tests kill
  them only now and then, which is why the hold path now has a
  forced-interleaving test. The release path (I3, I17) is still open.
- **The hand mutants are a chosen sample.** They are one or a few per operator
  on the rule code, not every possible mutant.
- **Each configuration was run once for mutmut.** The racy hand mutants were
  repeated.
