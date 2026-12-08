# Scale Reader (`src/scale_reader.py`)

Owner: Nicholas Suther. Implements the Scale Reader component from
[P2 section 6.3](../p2/section-6-architecture.md#63-component-view), following
[ADR-02](../p2/adr-02-scale-integration.md) and built from spike
[S-01](../../spikes/S-01-scale-read/README.md).

## Contract (`WeightSource`)

```python
from src.scale_reader import ScaleReader, SimulatedScale, SerialLineSource, ScaleUnavailable

reader = ScaleReader(SimulatedScale(2.0))          # demo, or no scale connected
# reader = ScaleReader(SerialLineSource("COM3"))   # real scale; needs pyserial, see below

try:
    weight_lb = reader.read_weight()               # float, pounds, rounded to 0.01
except ScaleUnavailable as e:
    # e.reason: "silent", "no_stable", "closed" or "not_connected"
    ...  # Packing Workflow switches to manual entry (FR-02, UC-01 3a)
```

- Constructing a source never touches the hardware and never raises. Every
  failure (pyserial missing, wrong port, scale unplugged, no stable weight)
  is raised as `ScaleUnavailable` from `read_weight()`, inside the `try`
  above. After a port error or a silent scale, the next `read_weight()`
  reopens the port, so plugging the scale back in recovers without
  restarting BookPack (T-SR-31, T-SR-33).
- Does **not** reject 0 lb, negative or over-70 lb weights. It passes them on
  unchanged, and Classification Rules rejects them (FR-09, CON-01), as P2 6.3
  assigns.

## Timing

| Limit | Value | What it is |
|---|---|---|
| Normal read | about 0.5 s; S-01 p95 1.0 s | Must fit QAS-01's scale-read budget of 1.05 s out of QR-01's 3 s. Checked by T-SR-17. |
| Silence before "scale unavailable" | 1.0 s | Design value (ADR-02). QAS-02 requires detection within 1.5 s. |
| Give up if never stable | 3.0 s | Design value (ADR-02), **not** a QR-01 or QAS-01 target. Only the failure path reaches it: a scale that keeps sending but never settles. A read slower than 1.05 s is a slow outlier inside QR-01's 5% allowance; at 3.0 s the reader stops and the employee types the weight. A stable pair that completes after 3.0 s is rejected (T-SR-24). |

QAS-01 starts timing when the employee enters the last dimension (P2 6.1),
and UC-01 weighs the book before the dimensions are entered, so in normal use
the scale read finishes before the QAS-01 clock starts. The 1.05 s budget is
kept anyway, as P2 set it.

Two limits on these timing claims:

- **The 3.0 s and 1.0 s limits assume the transport honours the timeout it is
  given.** The reader passes each `readline()` the time it has left, but it
  cannot interrupt a driver that returns late. If a serial driver blocks past
  its timeout, the reader notices only when the driver returns: it still gives
  up, and never accepts a weight completed after 3.0 s (T-SR-24), but it can
  give up late by up to one overrun. T-SR-21 shows a driver 0.6 s late on
  every line ending at 3.6 s, not 3.0 s. pyserial's timeout behaviour has been
  exercised only through a fake; the real driver is unverified (Q3).
- **QR-01 and QAS-01 compliance is unverified.** Every timing result above
  comes from the simulator or a fake clock. Neither the 1.05 s scale-read
  budget nor QR-01's 3 s at 95% has been measured with the bookstore's scale
  on the station computer (IT-13, Q3).

## Other settings

| Setting | Value | Source |
|---|---|---|
| Stable readings needed | 2 | S-01 |
| How close they must agree | 0.04 lb, compared in whole hundredths | S-01 noise is ±0.02 lb, so two honest readings differ by up to 0.04. The spike's 0.02 lb was too tight (T-SR-02). |
| Line format | `ST,GS,+0002.00lb`, pounds only | S-01 (real scale unconfirmed, Q3); CON-02 |

## Installing for a real scale (station only)

Development, tests, CI and the simulated demo need nothing beyond the standard
library. pyserial is only needed on a station with a USB/serial scale attached,
so it is deliberately **not** in `requirements.txt`:

```sh
python -m pip install pyserial==3.5
```

- Windows: the scale appears as a `COMn` port in Device Manager under "Ports
  (COM & LPT)". The scale's USB-serial driver may need installing first.
- Linux: usually `/dev/ttyUSB0` or `/dev/ttyACM0`. The station account must
  be in the `dialout` group to open it.
- macOS: `/dev/tty.usbserial-*` or `/dev/tty.usbmodem*`.
- Baud rate defaults to 9600; change it with `SerialLineSource(port, baudrate=...)`.

If pyserial is missing or the port is wrong, `read_weight()` raises
`ScaleUnavailable("not_connected")` and the station falls back to manual
entry. It does not crash (T-SR-29, T-SR-32).

## Run it and test it (from the repository root)

```sh
python -m src.scale_reader --simulate 2.0            # normal read
python -m src.scale_reader --simulate 2.0 --unplug   # scale pulled -> manual entry
python -m unittest discover -s tests -v              # includes T-SR-01 to T-SR-33
python tools/mutate_scale.py                         # mutation check, 24 planted bugs
```

Each test's docstring gives its expected result and the FR, QAS, ADR or design
value the expected result comes from. Every expected result is checked by an
assertion: tests that expect a weight use `read_ok()`, and tests that expect
"scale unavailable" use `expect_unavailable()`, so any other outcome, a crash
included, is reported as a failed assertion rather than a test error. The timing tests use a fake clock and
the serial tests use a fake pyserial, so no hardware is needed and every run
gives the same result.

## Measured on 2026-12-08 (Linux, Python 3.13)

| Measure | Result |
|---|---|
| Scale Reader tests | 33 written, 33 passing (34 in the suite with the entry-point test) |
| Coverage of `ScaleReader` class | 100% statements and branches |
| Coverage of whole file | 94% (untested: a few demo-printout and simulator lines) |
| Mutation check | 24 mutants: 23 killed, 1 survived, 0 invalid, 0 broken, 0 timeout, 0 skipped. Score 23/24 (96%) |
| Kills by a failed assertion | 23 of the 23 kills (stricter count 23/24, 96%); no kill relies only on a test crashing |

The surviving mutant returns the first stable reading instead of the average
of two. No valid test can catch it, because no requirement says to average:
FR-01 only requires ±0.05 lb, and both versions meet that.

## Defects found and fixed

| Found by | Defect | Fix | Regression tests |
|---|---|---|---|
| T-SR-02 while building | Agreement window 0.02 lb was narrower than the scale's ±0.02 lb noise, so honest pairs were discarded | Window widened to 0.04 lb | T-SR-02 |
| Mutation check | T-SR-04 passed even if an unstable line did not reset the pair | Test rewritten to use the same weight before and after | T-SR-04 |
| Patrick Paul, PR #23 review | A stable pair completing at 3.1 s was accepted despite the 3.0 s limit | Deadline checked again before returning | T-SR-24, T-SR-25 |
| Patrick Paul, PR #23 review | 1.98 and 2.02 lb were rejected because `2.02 - 1.98` is `0.040000000000000036` in floating point | Readings compared in whole hundredths | T-SR-26 to T-SR-28 |
| Patrick Paul, PR #23 review | A wrong port or missing pyserial raised from the constructor, outside the documented `try` | Port opened inside `read_weight()`; reopens after failure | T-SR-29 to T-SR-32 |
| Patrick Paul, PR #23 review | Mutation script counted crashes as kills and replaced the first text match, which could be a comment | States separated, each mutant text must appear exactly once | `tools/mutate_scale.py` |
| Patrick Paul, PR #23 re-review at 30f3556 | A scale that went silent (no error) kept its dead handle, so after unplugging and replugging it never recovered without restarting BookPack | Reader closes the source on silence; the next read opens a fresh handle | T-SR-33 (fails on 30f3556, passes now) |
| Patrick Paul, report review | 6 of 23 mutation kills came only from a test crashing, not from a failed assertion | Expected outcomes made explicit with `read_ok()` and `expect_unavailable()`; the script now reports both counts | `tools/mutate_scale.py`, all T-SR tests |

## Known limits

- Never connected to the bookstore's real scale (Q3). The serial path is
  tested only against a fake pyserial; IT-13 in the integration plan covers
  the real device.
- The simulator matches the spike's assumptions, so tests that use it cannot
  find a wrong assumption about the real scale's behaviour.
