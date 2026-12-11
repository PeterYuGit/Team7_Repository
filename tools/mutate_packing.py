"""Hand-written mutation check for the Packing Workflow (P3 section 4.5).

Same method and states as tools/mutate_scale.py (Nicholas Suther), applied
to src/packing_workflow.py.

Each mutant plants one small, realistic bug in src/packing_workflow.py and runs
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

    python tools/mutate_packing.py
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "src/packing_workflow.py"
TIMEOUT_S = 120

# (original text, mutated text, what bug it stands for). Each original text
# must appear exactly once in the target, or the mutant is SKIPPED.
MUTANTS = [
    ('getattr(record, "valuable", False)', 'getattr(record, "valuable", True)', "absent valuable flag treated as valuable"),
    ("valuable=valuable,\n                weight_source", "valuable=False,\n                weight_source", "valuable flag never passed to rules"),
    ("weight_source=measurements.weight_source,", 'weight_source="manual",', "scale weights judged as manual"),
    ("if not reason:  # FR-12", "if False:  # FR-12", "override saved without a reason"),
    ('reason = (override_reason or "").strip()', 'reason = (override_reason or "")', "whitespace-only reason accepted"),
    ("if chosen_packaging is not None and chosen_packaging != draft.recommended_packaging:",
     "if chosen_packaging is not None:", "choosing the recommended type treated as override"),
    ("            packaging = chosen_packaging\n", "", "override not applied to saved packaging"),
    ("if chosen_packaging not in PACKAGING_TYPES:", "if False:", "any string accepted as packaging"),
    ("(AWAITING_INSPECTION if draft.requires_inspection", "(NOT_REQUIRED if draft.requires_inspection",
     "flagged book saved as not needing inspection"),
    ("except (ValueError, TypeError) as exc:", "except TypeError as exc:", "invalid weight crashes instead of rejecting"),
    ("return ConfirmOutcome(SAVE_FAILED, draft,", "return ConfirmOutcome(SAVED, draft,", "failed save reported as success"),
    ("return StartOutcome(LOOKUP_FAILED,", "return StartOutcome(NOT_FOUND,", "lookup failure reported as missing record"),
    ("if record is None:", "if False:", "missing record treated as found"),
    ("except ScaleUnavailable as exc:", "except KeyError as exc:", "scale failure crashes instead of manual entry"),
    ('"length_in": m.length_in,', '"length_in": m.width_in,', "length saved as width"),
    ('"weight_lb": m.weight_lb,', '"weight_lb": round(m.weight_lb),', "weight rounded to whole pounds"),
    ("and math.isfinite(value) and value > 0)", "and math.isfinite(value) and value >= 0)", "zero length/width accepted"),
    ("and math.isfinite(value) and value > 0)", "and value > 0)", "infinite length/width accepted (NaN is already rejected by > 0)"),
    ('"override_reason": reason,', '"override_reason": override_reason,', "reason saved even when no override"),
    ("        self._store.save_packing(draft.record_id, update)\n", "        pass\n", "confirm never writes the record"),
    ("                                  override_reason=reason)", "                                  override_reason=None)", "failed override save drops the reason"),
    ("chosen_packaging=packaging if reason else None,", "chosen_packaging=None,", "failed override save drops the chosen packaging"),
    ("chosen_packaging=packaging if reason else None,", "chosen_packaging=packaging,", "failed plain save reports an override"),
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
