# Scale Reader (`src/scale_reader.py`)

Owner: Nicholas Suther. Implements the Scale Reader component from
[P2 section 6.3](../p2/section-6-architecture.md#63-component-view), following
[ADR-02](../p2/adr-02-scale-integration.md) and built from spike
[S-01](../../spikes/S-01-scale-read/README.md).

## Contract (`WeightSource`)

```python
from src.scale_reader import ScaleReader, SimulatedScale, SerialLineSource, ScaleUnavailable

reader = ScaleReader(SimulatedScale(2.0))          # demo, or no scale connected
# reader = ScaleReader(SerialLineSource("COM3"))   # real scale; needs pyserial

try:
    weight_lb = reader.read_weight()               # float, pounds, rounded to 0.01
except ScaleUnavailable as e:
    # e.reason: "silent", "no_stable", "closed" or "not_connected"
    ...  # Packing Workflow switches to manual entry (FR-02, UC-01 3a)
```

- Returns within 3.0 s or raises. A silent scale is detected after 1.0 s
  (QAS-02 requires 1.5 s).
- Does **not** reject 0 lb, negative or over-70 lb weights. It passes them on
  unchanged, and Classification Rules rejects them (FR-09, CON-01), as P2 6.3
  assigns. The P3 traceability draft lists Scale Reader under FR-09/CON-01;
  that should point to Classification Rules only.
- Standard library only. `SerialLineSource` imports pyserial when it is used,
  so nothing is added to `requirements.txt` until a real scale is connected.

## Settings

| Setting | Value | Source |
|---|---|---|
| Silence before "scale unavailable" | 1.0 s | ADR-02; QAS-02 (detect within 1.5 s) |
| Give up if never stable | 3.0 s | QR-01 (3 s for the whole recommendation) |
| Stable readings needed | 2 | S-01 |
| How close they must agree | 0.04 lb | S-01 noise is ±0.02 lb; the spike's 0.02 lb was too tight (found by T-SR-02) |
| Line format | `ST,GS,+0002.00lb`, pounds only | S-01 (real scale unconfirmed, Q3); CON-02 |

## Run it and test it (from the repository root)

```sh
python -m src.scale_reader --simulate 2.0            # normal read
python -m src.scale_reader --simulate 2.0 --unplug   # scale pulled -> manual entry
python -m unittest discover -s tests -v              # T-SR-01 to T-SR-23
python tools/mutate_scale.py                         # mutation check, 17 planted bugs
```

Each test's docstring gives its expected result and the FR, QAS or ADR the
expected result comes from. The timing tests use a fake clock, so they need no
hardware and give the same result on every run.

## Measured on 2026-12-04 (Linux, Python 3.13)

| Measure | Result |
|---|---|
| Tests | 23 written, 23 passing |
| Coverage of `ScaleReader` class | 100% statements and branches |
| Coverage of whole file | 86% (untested: `SerialLineSource`, needs the real scale) |
| Mutation score | 16/17 killed (94%) |

The surviving mutant returns the first stable reading instead of the average
of two. No test can catch it, because no requirement says to average: FR-01
only requires ±0.05 lb, and both versions meet that.

## Known limits

- Never connected to the bookstore's real scale (Q3). `SerialLineSource` and
  the line format are unverified; IT-13 in the integration plan covers this.
- The simulator matches the spike's assumptions, so tests that use it cannot
  find a wrong assumption about the real scale's behaviour.
