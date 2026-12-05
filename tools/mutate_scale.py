"""Hand-written mutation check for the Scale Reader (P3 section 4.5).

Each mutant plants one small, realistic bug. A mutant is KILLED if at least one
test fails, and SURVIVES if every test still passes (meaning the tests could
not tell the bug apart from the real code). Source files are restored after
every run.

    python tools/mutate_scale.py
"""

import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
READER = ROOT / "src/scale_reader.py"
PARSER = READER

# (file, original text, mutated text, what bug it stands for)
MUTANTS = [
    (READER, "SILENCE_TIMEOUT_S = 1.0", "SILENCE_TIMEOUT_S = 2.0", "disconnect noticed too late"),
    (READER, "SILENCE_TIMEOUT_S = 1.0", "SILENCE_TIMEOUT_S = 0.5", "disconnect declared too early"),
    (READER, "TOTAL_TIMEOUT_S = 3.0", "TOTAL_TIMEOUT_S = 5.0", "gives up too late"),
    (READER, "AGREE_LB = 0.04", "AGREE_LB = 0.40", "accepts readings that disagree"),
    (READER, "AGREE_LB = 0.04", "AGREE_LB = 0.01", "agreement window too tight"),
    (READER, "NEEDED_STABLE = 2", "NEEDED_STABLE = 1", "accepts a single reading"),
    (READER, "if elapsed >= TOTAL_TIMEOUT_S:", "if elapsed > TOTAL_TIMEOUT_S + 1:", "total limit off by one second"),
    (READER, "if not reading.stable:", "if False:", "unstable readings accepted"),
    (READER, "                recent.clear()           # book moved: start a fresh pair\n                continue", "                continue", "unstable line does not reset the pair"),
    (READER, "> AGREE_LB:", "< AGREE_LB:", "agreement test reversed"),
    (READER, "if reading is None:", "if False and reading is None:", "garbled line not skipped"),
    (READER, "if wait < SILENCE_TIMEOUT_S:", "if False:", "wrong reason near the deadline"),
    (READER, "return round(sum(pair) / NEEDED_STABLE, 2)", "return round(pair[0], 2)", "returns first reading, not average"),
    (READER, "return round(sum(pair) / NEEDED_STABLE, 2)", "return round(sum(pair), 2)", "forgets to divide"),
    (PARSER, "\\d+\\.\\d+)lb$", "\\d+\\.\\d+)(?:lb|kg|oz)$", "accepts kg/oz as pounds"),
    (PARSER, "stable=(m.group(1) == \"ST\")", "stable=True", "every line treated as stable"),
    (PARSER, "weight_lb=float(m.group(2))", "weight_lb=abs(float(m.group(2)))", "negative weight turned positive"),
]


def run_tests() -> bool:
    r = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                       cwd=ROOT, capture_output=True, text=True, timeout=120)
    return r.returncode == 0


def main() -> int:
    if not run_tests():
        print("Tests fail on the unmutated code; fix that first.")
        return 2
    killed, survived = 0, []
    for path, old, new, why in MUTANTS:
        original = path.read_text()
        if old not in original:
            print(f"SKIP (text not found): {why}")
            continue
        path.write_text(original.replace(old, new, 1))
        try:
            passed = run_tests()
        finally:
            path.write_text(original)
        if passed:
            survived.append(why)
            print(f"SURVIVED  {why}")
        else:
            killed += 1
            print(f"killed    {why}")
    total = killed + len(survived)
    print(f"\nMutation score: {killed}/{total} = {100 * killed / total:.0f}%")
    return 0


if __name__ == "__main__":
    sys.exit(main())
