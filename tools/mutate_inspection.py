"""Hand-written mutation check for the Inspection Workflow (P3 section 4.5).

Owner: Ahmet Keles. Same method, states and runner as tools/mutate_scale.py
(Nicholas Suther) and tools/mutate_packing.py (Afeef Zarraf), applied to
src/inspection_workflow.py with its own list of planted bugs.

Each mutant plants one small, realistic bug in src/inspection_workflow.py and runs
the full unittest suite. Every mutant ends in exactly one state:

  KILLED    the suite ran every test and at least one failed: the tests
            noticed the bug. Only this state counts toward the score.
  SURVIVED  the suite ran every test and all passed: the bug went unnoticed.
  INVALID   the mutated file does not compile, so nothing was tested.
  BROKEN    the suite did not run normally (import error, different test
            count, crash): an execution problem, not a detected bug.
  TIMEOUT   the suite did not finish within the time limit.
  SKIPPED   the original text is missing or appears more than once, so the
            mutant was not applied (the source changed; update this list).

Score = KILLED / (KILLED + SURVIVED). INVALID, BROKEN, TIMEOUT and SKIPPED are
reported separately and never counted as kills. The script exits with code 1
if any mutant is SKIPPED, BROKEN or TIMEOUT, so a stale or failed run cannot
be mistaken for a good result. The source file is restored after every run.

    python tools/mutate_inspection.py
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "src/inspection_workflow.py"
TIMEOUT_S = 120

# (original text, mutated text, what bug it stands for). Each original text
# must appear exactly once in the target, or the mutant is SKIPPED.
MUTANTS = [
    ("if row.get(\"inspection_status\") != AWAITING_INSPECTION:", "if False:",
     "unflagged book shown on the inspector's list"),
    ("return ListOutcome(LIST_FAILED,\n                               message=f\"Could not read",
     "return ListOutcome(NONE_AWAITING,\n                               message=f\"Could not read",
     "failed read reported as nothing to inspect"),
    ("            if missing:\n", "            if False:\n",
     "record with a missing field crashes the list"),
    ("count=len(books),", "count=len(books) + 1,", "count of awaiting books off by one"),
    ("            if book.record_id == record_id:\n                return SelectOutcome(SELECTED, book=book,",
     "            if True:\n                return SelectOutcome(SELECTED, book=book,",
     "selecting a book returns the wrong book"),
    ("return inspection_status in (NOT_REQUIRED, PASSED)",
     "return inspection_status in (NOT_REQUIRED, PASSED, AWAITING_INSPECTION)",
     "flagged book ready to ship before any result"),
    ("return inspection_status in (NOT_REQUIRED, PASSED)",
     "return inspection_status in (NOT_REQUIRED, PASSED, FAILED)",
     "failed book ready to ship"),
    ("if normalized not in (PASS, FAIL):", "if normalized is None:",
     "any text accepted as an inspection result"),
    ("normalized = result.strip().capitalize() if", "normalized = result if",
     "lowercase or padded Pass/Fail rejected"),
    ("        if not name:\n", "        if False:\n", "result saved without an inspector"),
    ("name = inspector.strip() if", "name = inspector if",
     "whitespace-only inspector accepted and name saved untrimmed"),
    ("if all(book.record_id != record_id for book in listed.books):", "if False:",
     "result recorded for a book that is not awaiting inspection"),
    ("        passed = normalized == PASS\n", "        passed = True\n",
     "Fail treated as Pass"),
    ('"inspection_status": PASSED if passed else FAILED,',
     '"inspection_status": AWAITING_INSPECTION,',
     "inspected book stays on the awaiting list"),
    ('"shipping_status": READY_TO_SHIP if passed else BLOCKED,',
     '"shipping_status": READY_TO_SHIP,', "failed book marked ready to ship"),
    ('"needs_repackaging": not passed,', '"needs_repackaging": False,',
     "failed book not marked for repackaging"),
    ('"inspection_time": self._clock().isoformat(),',
     '"inspection_time": _utc_now().isoformat(),', "injected clock ignored"),
    ('"inspector": name,', '"inspector": "",', "inspector not saved"),
    ("return ResultOutcome(SAVE_FAILED, record_id, remaining=listed.books,",
     "return ResultOutcome(RESULT_SAVED, record_id, remaining=listed.books,",
     "failed save reported as saved"),
    ("            self._store.save_inspection(record_id, update)\n", "            pass\n",
     "result never written to the record"),
    ("return ResultOutcome(RESULT_SAVED, record_id, ready_to_ship=passed,",
     "return ResultOutcome(RESULT_SAVED, record_id, ready_to_ship=True,",
     "failed book reported to the inspector as ready to ship"),
    ("remaining = after.books", "remaining = listed.books",
     "inspected book still shown in the updated list"),
]

_RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)


def run_suite() -> tuple[str, int | None]:
    """Return (outcome, tests_ran). outcome is 'pass', 'fail' or 'timeout'."""
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                           cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "timeout", None
    m = _RAN_RE.search(r.stderr)
    ran = int(m.group(1)) if m else None
    return ("pass" if r.returncode == 0 else "fail"), ran


def main() -> int:
    outcome, baseline = run_suite()
    if outcome != "pass" or not baseline:
        print("The suite does not pass on the unmutated code; fix that first.")
        return 2
    print(f"Baseline: {baseline} tests pass on the unmutated code.\n")

    original = TARGET.read_text(encoding="utf-8")
    counts = {k: 0 for k in ("KILLED", "SURVIVED", "INVALID", "BROKEN", "TIMEOUT", "SKIPPED")}
    try:
        for old, new, why in MUTANTS:
            if original.count(old) != 1:
                state = "SKIPPED"
            else:
                mutated = original.replace(old, new, 1)
                try:
                    compile(mutated, str(TARGET), "exec")
                except SyntaxError:
                    state = "INVALID"
                else:
                    TARGET.write_text(mutated, encoding="utf-8")
                    try:
                        outcome, ran = run_suite()
                    finally:
                        TARGET.write_text(original, encoding="utf-8")
                    if outcome == "timeout":
                        state = "TIMEOUT"
                    elif ran != baseline:
                        state = "BROKEN"
                    else:
                        state = "SURVIVED" if outcome == "pass" else "KILLED"
            counts[state] += 1
            print(f"{state:<9} {why}")
    finally:
        TARGET.write_text(original, encoding="utf-8")

    scored = counts["KILLED"] + counts["SURVIVED"]
    print("\n" + ", ".join(f"{k.lower()} {v}" for k, v in counts.items()))
    if scored:
        print(f"Mutation score: {counts['KILLED']}/{scored} = {100 * counts['KILLED'] / scored:.0f}%"
              " (killed / (killed + survived))")
    bad = counts["SKIPPED"] + counts["BROKEN"] + counts["TIMEOUT"]
    if bad:
        print(f"WARNING: {bad} mutant(s) skipped, broken or timed out; the score above is incomplete.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
