#!/usr/bin/env bash
# Re-run the whole testing pipeline and save the terminal output as evidence.
# Run inside WSL/Linux from the repo root, with PostgreSQL up (docker compose up -d db):
#     bash tools/collect_evidence.sh
# Output goes to docs/evidence/. Mutation runs happen in a scratch copy, so the
# working tree is never edited.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$REPO/docs/evidence"
WORK="${WORK:-$HOME/mut-evidence}"
mkdir -p "$OUT"

log() { echo; echo "\$ $*"; "$@"; }

{
  echo "# Environment ($(date -u '+%Y-%m-%d %H:%M UTC'))"
  log uname -srm
  log python --version
  log pip show mutmut pytest pytest-cov coverage psycopg fastapi
  log docker ps --filter name=booking-db --format '{{.Names}}  {{.Image}}  {{.Status}}'
} > "$OUT/01-environment.txt" 2>&1

cd "$REPO"
{
  echo "# Full test suite with statement + branch coverage"
  log python -m pytest -q -p no:cacheprovider --cov=app --cov-branch --cov-report=term-missing
} > "$OUT/02-pytest-coverage.txt" 2>&1

{
  echo "# Original 76-test suite (mutation-driven tests left out)"
  log python -m pytest -q -p no:cacheprovider --ignore=tests/test_mutation_survivors.py \
      --cov=app --cov-branch --cov-report=term
} > "$OUT/03-pytest-original-suite.txt" 2>&1

# Fresh scratch copy for mutmut
rm -rf "$WORK" && mkdir -p "$WORK"
cp -r app tests docs pytest.ini pyproject.toml "$WORK/"
cd "$WORK"
{
  echo "# mutmut: 682 mutants over the five rule and persistence modules"
  echo "\$ mutmut run --max-children 1"
  start=$(date +%s)
  mutmut run --max-children 1 > "$WORK/mutmut-raw.log" 2>&1
  # mutmut redraws one progress line with \r; keep the phase lines and the final count
  tr '\r' '\n' < "$WORK/mutmut-raw.log" | grep -E 'done|Generating|Running mutation' | sed 's/^.*\(done\)/    \1/' | uniq
  tr '\r' '\n' < "$WORK/mutmut-raw.log" | grep -E '[0-9]+/682' | tail -n 1
  echo "elapsed: $(( $(date +%s) - start )) s"
  echo "legend: 🎉 killed  🫥 no tests  ⏰ timeout  🤔 suspicious  🙁 survived  🔇 skipped"
} > "$OUT/04-mutmut-run.txt" 2>&1

{
  echo "# mutmut results: every mutant that was not killed"
  log mutmut results
} > "$OUT/05-mutmut-survivors.txt" 2>&1

cd "$REPO"
{
  echo "# Hand-made Chapter 9 mutants (SDL, ABS, UOI, SVR, BOMB/FAIL, integration)"
  log python tools/manual_mutants.py --repeat 20
} > "$OUT/06-manual-mutants.txt" 2>&1

{
  echo "# Weak vs strong killing demo"
  log python tools/weak_mutation_demo.py
} > "$OUT/07-weak-vs-strong.txt" 2>&1

echo "done: $OUT"
