# Report text: mutation testing (Daman)

Paste this into the report. **Renumber before pasting.** Ramy's figures come
first, so `Fig. M` becomes the next free figure number, and `Table A`–`Table C`
the next free table numbers.

- Image: `docs/figures/mutation-scores.png`
- Full detail and reproduce steps: `docs/mutation-testing.md`
- Every number below comes from the runs recorded there.

---

## Methodology subsection: Mutation testing

**What mutation testing measures.** Coverage shows that a statement or branch
ran. It does not show that a test checked what it computed. We therefore
measured fault detection directly with mutation testing (Ammann & Offutt,
Ch. 9).

**Terms.**
- A *mutant* is the program with one small syntactic change made by a
  mutation operator.
- A mutant is *killed* when some test result differs, and *survives* when
  every test passes.
- An *equivalent* mutant behaves like the original for every input and cannot
  be killed. We decided equivalence by reasoning, stated per group, and
  counted mutants in unreachable code as equivalent.
- To kill a mutant, a test must *reach* the mutated statement, *infect* the
  state, and *propagate* the difference to the output (the RIP model).
- Our runs measure *strong* killing: a pytest assertion must fail, an
  exception must escape, or the run must time out. Timeouts count as kills.
- We report the course score, killed / (total − equivalent), and also the
  killed / all ratio from the slides.

**Three sources of mutants.**
1. **mutmut 3.9** mutated the rule and persistence modules:
   `booking_service.py`, `rules.py`, `validation.py`, `payment.py` and
   `postgres.py`. That gave 682 mutants.
2. **Hand-made mutants.** mutmut's operators cover the course operators only
   in part:
   - ROR has no trueOp/falseOp; COR is only `and`↔`or`.
   - There is no SDL, ABS, UOI, SVR or BOMB/FAIL, and no integration operator.
   - Module-level constants are never mutated.

   We therefore wrote 55 hand mutants (`tools/manual_mutants.py`):
   - **30 unit mutants:** SDL, trueOp/falseOp ROR, ABS, UOI, SVR, BOMB/FAIL,
     constants.
   - **25 integration mutants** at the call seams between `BookingService` and
     the store, the payment gateway, the rule and validation functions, and
     the API error handler: IMCD, IPEX, IPVR, IUOI, IREM.
3. **A separate mutmut run on the error modules** (107 mutants), which form
   the API error contract.

**How the runs were done.**
- Each mutant ran the full pytest suite against PostgreSQL 16, the same
  database as CI.
- Mutants run one at a time, because the tests share one database. A full
  mutmut run takes 10–17 minutes.
- Mutants that depend on thread timing were rerun 20 times alone and 10 times
  within the full suite.

**Method.**
1. Run all mutants against the original 76 tests.
2. Read every survivor and assign a RIP verdict.
3. Write tests only for the real gaps.
4. Re-run the same mutants against the final 96 tests.

No application code was changed between runs.

## Findings subsection: Mutation testing results

**Table A.** mutmut mutation score per module (682 mutants; 62 equivalent).

| Module | Mutants | Equivalent | Original 76 tests: course / slides | Final 96 tests: course / slides |
| --- | ---: | ---: | ---: | ---: |
| `booking_service.py` | 263 | 2 | 82.0% / 81.4% | **100%** / 99.2% |
| `rules.py` | 7 | 0 | 100% / 100% | **100%** / 100% |
| `validation.py` | 16 | 0 | 62.5% / 62.5% | **100%** / 100% |
| `payment.py` | 26 | 0 | 88.5% / 88.5% | **100%** / 100% |
| `postgres.py` | 370 | 60 | 89.0% / 74.6% | **92.9%** / 77.8% |
| **All** | **682** | **62** | **85.5% / 77.7%** | **96.5% / 87.7%** |

![Mutation score per module](figures/mutation-scores.png)

**Fig. M.** Course mutation score, killed / (total − equivalent), per module
(mutant count in brackets), before and after the mutation-driven tests.

**Table B.** Hand-made mutants by operator (killed / total).

| Operator | Original 76 tests | Final 96 tests |
| --- | ---: | ---: |
| SDL | 6/7 | 7/7 |
| ROR (trueOp / falseOp) | 4/4 | 4/4 |
| ABS | 1/3 | 3/3 |
| UOI | 3/3 | 3/3 |
| SVR | 2/4 | 4/4 |
| BOMB / FAIL | 4/5 | 5/5 |
| Module-level constants | 3/4 | 4/4 |
| IMCD | 9/12 | 11/12 |
| IPEX | 2/4 | 4/4 |
| IPVR | 2/3 | 2/3 |
| IUOI | 2/2 | 2/2 |
| IREM | 4/4 | 4/4 |
| **All** | **42/55 (76.4%)** | **53/55 (96.4%)** |

**Coverage vs mutation.** The original suite had 96% branch coverage, but its
mutation score was only 85.5% by the course formula (77.7% by the slides'
formula). This is what subsumption predicts. Branch coverage needs only
Reachability, while killing a mutant also needs Infection and Propagation, and
a test that checks the changed output.

The coverage criteria map onto the mutants as follows:
- **CACC.** `rules.py`, which received CACC logic coverage, scored 100% in
  every run.
- **Graph coverage.** Every hand mutant that deletes a state change was killed
  by the original suite.
- **The survivors sat where no coverage criterion looks:**
  - the order of bookings inside the expiry loop,
  - boundaries that ISP had not listed,
  - error contents that were never asserted,
  - interleaving between threads.

**The survivors exposed 18 groups of gaps.** Some would be real defects in a
deployed system:
- **G1 (Infection).** Changing `continue` to `break` in the expiry sweep
  survived, because no test placed a confirmed booking or a live hold ahead of
  an elapsed one. As a real fault, one confirmed booking would stop every
  later expired hold from being released.
- **G3 (Propagation).** `list_seats` did not have to expire elapsed holds,
  because no test listed seats while one existed.
- **G4.** `get_flight` was only tested with an unknown id, so "never found"
  survived.
- **G12–G14 (Infection).** These are boundaries that ISP did not list:
  - a negative seat price, which the ABS mutants exposed;
  - an email with surrounding spaces (SVR);
  - an email domain with no dot. That mutant exists only by hand, because
    mutmut never mutates module-level constants.

Most of the rest were Revealability failures. The wrong value reached the
output, but tests checked only the exception type, or never read the stored
field:
- error ids and messages (G9),
- `confirmed_at` and `payment_reference` read back from PostgreSQL (G10),
- error codes and HTTP statuses: 19 of 107 error-module mutants survived
  (G17).

**Concurrency.** The schema has no constraint against two active bookings on
one seat, so the `FOR UPDATE` lock in `hold_seat` is the only guard.
- **The threaded test rarely notices it missing.** With that call deleted
  (IMCD), `test_only_one_concurrent_hold_wins` killed the mutant in only 0–3 of
  20 runs. This matches the earlier safeguard-removal experiment (Table 2).
- **A deterministic test now kills it.** We added a test that forces the
  interleaving: a store wrapper stops both threads after they read the seat and
  before either writes. It kills the mutant in 5 of 5 runs and passed 15 of
  15 runs on the real code.
- **The confirm-path lock behaves differently in and out of the full suite.**
  It was killed in 10 of 10 full-suite runs but in 0 of 20 isolated runs. A
  likely cause is the connection pool: it is cold in isolation and warm in a
  full run.
- **One gap remains open.** The lock in `_release_seat` (I3, I17) needs a
  cancel or expiry racing a confirm on the same seat, and no test does that.

**After the new tests.**
- The course score rose to **96.5%**: 598 of the 620 non-equivalent mutants,
  or 87.7% of all 682.
- `booking_service.py`, `rules.py`, `validation.py` and `payment.py` all
  reached 100%.
- The error modules reached 107/107.
- The hand mutants reached 53/55.

**Table C.** The 84 mutmut survivors after the final run.

| Group | Count | Status | Reason |
| --- | ---: | --- | --- |
| SQL keyword case | 33 | equivalent | PostgreSQL ignores case |
| `aborted` flag after a unique violation | 8 | equivalent | PostgreSQL turns `COMMIT` on an aborted transaction into `ROLLBACK`; verified by a test and shown by the weak-mutation demo |
| Redundant unique-index check | 8 | equivalent | both halves of the check always agree |
| Dead or unused code | 8 | equivalent (infeasible) | unreachable branch, or a field never read |
| Other infeasible branches and fields | 5 | equivalent | UTC branch, depth guard, two service fields |
| Pool and connection settings | 15 | killable | tuning values, not behaviour |
| Internal `RuntimeError` text | 7 | killable | developer messages, not the API |

**Weak vs strong.** The `aborted`-flag mutant shows the difference.
- It is **weakly killed**: the flag differs right after the mutated statement.
- It is **not strongly killed**: PostgreSQL has already aborted the
  transaction, so the stored data and the raised error are identical.

**Limits.**
- Equivalence was decided by reasoning; only the aborted-flag group is pinned
  by a test.
- The hand mutants are a sample: one or a few per operator.
- Thread races were measured by repetition, not proved.

**Interpretation.**
- High statement and branch coverage, together with ISP, graph and CACC
  criteria, still left about one fault in seven undetected by the course
  formula.
- Mutation analysis found those gaps, and its RIP verdicts said what each
  missing test needed:
  - an input that infects the state (a new booking order, boundary or input
    shape),
  - an observation that reveals it (an assertion on the message, field or
    status),
  - for race conditions, a forced interleaving.
- Coverage criteria were most useful for designing the tests; mutation
  analysis was needed to show that the tests actually detect faults.
