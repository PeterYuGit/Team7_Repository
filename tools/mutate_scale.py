"""Hand-written mutation check for the Scale Reader (P3 section 4.5).

Each mutant plants one small, realistic bug in src/scale_reader.py and runs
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

A kill is also labelled by HOW the suite noticed it: "assertion failed" (a
test's expected result was wrong) or "only by test error" (no assertion
failed; a test raised an unexpected exception). Both count as kills under the
usual convention, and a second, stricter score counts assertion kills only.

Score = KILLED / (KILLED + SURVIVED). INVALID, BROKEN, TIMEOUT and SKIPPED are
reported separately and never counted as kills. The script exits with code 1
if any mutant is SKIPPED, BROKEN or TIMEOUT, so a stale or failed run cannot
be mistaken for a good result. The source file is restored after every run.

    python tools/mutate_scale.py
"""

from __future__ import annotations

import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
TARGET = ROOT / "src/scale_reader.py"
TIMEOUT_S = 120

# (original text, mutated text, what bug it stands for). Each original text
# must appear exactly once in the target, or the mutant is SKIPPED.
MUTANTS = [
    ("\nSILENCE_TIMEOUT_S = 1.0\n", "\nSILENCE_TIMEOUT_S = 2.0\n", "disconnect noticed too late"),
    ("\nSILENCE_TIMEOUT_S = 1.0\n", "\nSILENCE_TIMEOUT_S = 0.5\n", "disconnect declared too early"),
    ("\nTOTAL_TIMEOUT_S = 3.0\n", "\nTOTAL_TIMEOUT_S = 5.0\n", "gives up too late"),
    ("\nAGREE_LB = 0.04\n", "\nAGREE_LB = 0.40\n", "accepts readings that disagree"),
    ("\nAGREE_LB = 0.04\n", "\nAGREE_LB = 0.01\n", "agreement window too tight"),
    ("<= _AGREE_HUNDREDTHS", "< _AGREE_HUNDREDTHS", "agreement boundary made exclusive"),
    ("\nNEEDED_STABLE = 2\n", "\nNEEDED_STABLE = 1\n", "accepts a single reading"),
    ("if elapsed >= TOTAL_TIMEOUT_S:", "if elapsed > TOTAL_TIMEOUT_S + 1:", "loop deadline off by one second"),
    ("if elapsed > TOTAL_TIMEOUT_S:", "if False:", "late stable pair accepted"),
    ("if elapsed > TOTAL_TIMEOUT_S:", "if elapsed >= TOTAL_TIMEOUT_S:", "pair on the deadline rejected"),
    ("if not reading.stable:", "if False:", "unstable readings accepted"),
    ("                recent.clear()           # book moved: start a fresh pair\n",
     "", "unstable line does not reset the pair"),
    ("if recent and not _agree(", "if recent and _agree(", "agreement test reversed"),
    ("if reading is None:", "if False and reading is None:", "garbled line not skipped"),
    ("if wait < SILENCE_TIMEOUT_S:", "if False:", "wrong reason near the deadline"),
    ("return round(sum(pair) / NEEDED_STABLE, 2)", "return round(pair[0], 2)", "returns first reading, not average"),
    ("return round(sum(pair) / NEEDED_STABLE, 2)", "return round(sum(pair), 2)", "forgets to divide"),
    ("\\d+\\.\\d+)lb$", "\\d+\\.\\d+)(?:lb|kg|oz)$", "accepts kg/oz as pounds"),
    ("stable=(m.group(1) == \"ST\")", "stable=True", "every line treated as stable"),
    ("weight_lb=float(m.group(2))", "weight_lb=abs(float(m.group(2)))", "negative weight turned positive"),
    ("        if self._port is None:\n            self._open()\n", "", "serial port never opened"),
    ("            self.close()\n            raise ScaleUnavailable(ScaleUnavailable.CLOSED",
     "            raise ScaleUnavailable(ScaleUnavailable.CLOSED", "dead port kept, no reconnect"),
    ("                self._drop_connection()\n", "", "silent scale keeps its dead handle"),
    ("except (serial.SerialException, OSError, ValueError) as exc:",
     "except (OSError, ValueError) as exc:", "port-open error escapes as a crash"),
]

_RAN_RE = re.compile(r"^Ran (\d+) tests? in ", re.MULTILINE)
_FAIL_RE = re.compile(r"^FAILED \(.*?failures=(\d+)", re.MULTILINE)
_ERR_RE = re.compile(r"^FAILED \(.*?errors=(\d+)", re.MULTILINE)


def run_suite() -> tuple[str, int | None, int, int]:
    """Return (outcome, tests_ran, failures, errors).

    outcome is 'pass', 'fail' or 'timeout'. failures counts tests whose
    assertion failed; errors counts tests that raised an unexpected exception.
    """
    try:
        r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                           cwd=ROOT, capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "timeout", None, 0, 0
    m = _RAN_RE.search(r.stderr)
    ran = int(m.group(1)) if m else None
    f = _FAIL_RE.search(r.stderr)
    e = _ERR_RE.search(r.stderr)
    failures = int(f.group(1)) if f else 0
    errors = int(e.group(1)) if e else 0
    return ("pass" if r.returncode == 0 else "fail"), ran, failures, errors


def main() -> int:
    outcome, baseline, _, _ = run_suite()
    if outcome != "pass" or not baseline:
        print("The suite does not pass on the unmutated code; fix that first.")
        return 2
    print(f"Baseline: {baseline} tests pass on the unmutated code.\n")

    original = TARGET.read_text(encoding="utf-8")
    counts = {k: 0 for k in ("KILLED", "SURVIVED", "INVALID", "BROKEN", "TIMEOUT", "SKIPPED")}
    by_assertion = 0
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
                        outcome, ran, failures, errors = run_suite()
                    finally:
                        TARGET.write_text(original, encoding="utf-8")
                    if outcome == "timeout":
                        state = "TIMEOUT"
                    elif ran != baseline:
                        state = "BROKEN"
                    else:
                        state = "SURVIVED" if outcome == "pass" else "KILLED"
            counts[state] += 1
            how = ""
            if state == "KILLED":
                if failures:
                    by_assertion += 1
                    how = "  (assertion failed)"
                else:
                    how = f"  (only by {errors} test error(s), no assertion failed)"
            print(f"{state:<9} {why}{how}")
    finally:
        TARGET.write_text(original, encoding="utf-8")

    scored = counts["KILLED"] + counts["SURVIVED"]
    print("\n" + ", ".join(f"{k.lower()} {v}" for k, v in counts.items()))
    if scored:
        print(f"Mutation score: {counts['KILLED']}/{scored} = {100 * counts['KILLED'] / scored:.0f}%"
              " (killed / (killed + survived))")
        print(f"Killed by a failed assertion: {by_assertion}/{scored} = {100 * by_assertion / scored:.0f}%"
              " (the stricter count: a kill where a test only crashed is excluded)")
    bad = counts["SKIPPED"] + counts["BROKEN"] + counts["TIMEOUT"]
    if bad:
        print(f"WARNING: {bad} mutant(s) skipped, broken or timed out; the score above is incomplete.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
