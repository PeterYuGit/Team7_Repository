"""Scale Reader component (P2 section 6.3; ADR-02; built from spike S-01).

Owner: Nicholas Suther.

Provides the WeightSource interface to Packing Workflow:
``read_weight()`` returns a stable weight in pounds, or raises
``ScaleUnavailable`` so the station switches to manual entry (FR-02,
UC-01 alternate flow 3a).

The reader gives up and raises ScaleUnavailable when:

* the scale sends nothing for SILENCE_TIMEOUT_S (unplugged or switched off;
  QAS-02 requires detection within 1.5 s), or
* no agreeing pair of stable readings arrives within TOTAL_TIMEOUT_S.

Timing budget. QAS-01 allows the scale read at most 1.05 s (S-01 p95) of the
3 s recommendation budget in QR-01, and a normal read meets that (T-SR-17).
TOTAL_TIMEOUT_S = 3.0 s is NOT a QR-01 or QAS-01 target. It is the give-up
limit for the failure path: a scale that keeps sending but never settles. A
read that runs past 1.05 s is a slow outlier inside QR-01's 5% allowance; at
3.0 s the reader stops waiting and the employee types the weight (FR-02).
The value is a team design choice (ADR-02), not a requirement.

Range checks (0 lb, 70 lb) are NOT done here. They belong to Classification
Rules (P2 section 6.3, FR-09, CON-01). This component returns what the scale
says, in pounds, or nothing.

The scale's line format is known only to this file (P2 section 6.6,
information hiding). If the bookstore's real scale (Q3) uses a different
format, only ``parse_line`` changes.

Try it from the repository root:

    python -m src.scale_reader --simulate 2.0            # normal read
    python -m src.scale_reader --simulate 2.0 --unplug   # scale pulled mid-read
    python -m src.scale_reader --port COM3               # real scale (needs pyserial)
"""

from __future__ import annotations

import argparse
import random
import re
import sys
import time
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

SILENCE_TIMEOUT_S = 1.0
TOTAL_TIMEOUT_S = 3.0
NEEDED_STABLE = 2
# Two stable readings must be this close to count as settled. The spike used
# 0.02 lb, but the scale's own noise is +/-0.02 lb (S-01), so two honest
# readings can differ by up to 0.04 lb and were being thrown away (found by
# T-SR-02). Each reading is still within 0.02 lb of the true weight, so the
# average stays inside FR-01's +/-0.05 lb.
AGREE_LB = 0.04
# Weights are compared in whole hundredths of a pound, because the scale
# reports two decimals and float subtraction is inexact: 2.02 - 1.98 gives
# 0.040000000000000036, which wrongly failed "<= 0.04" (found in PR #23 review).
_AGREE_HUNDREDTHS = round(AGREE_LB * 100)


def _hundredths(lb: float) -> int:
    return round(lb * 100)


def _agree(a_lb: float, b_lb: float) -> bool:
    return abs(_hundredths(a_lb) - _hundredths(b_lb)) <= _AGREE_HUNDREDTHS


# ---------------------------------------------------------------- interface

class ScaleUnavailable(Exception):
    """No trustworthy weight could be read; switch to manual entry (FR-02)."""

    SILENT = "silent"                # scale sent nothing for SILENCE_TIMEOUT_S
    NO_STABLE = "no_stable"          # data arrived but never settled
    CLOSED = "closed"                # port closed or cable pulled
    NOT_CONNECTED = "not_connected"  # port could not be opened at all

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


class WeightSource(Protocol):
    def read_weight(self) -> float:
        """Return a stable weight in pounds, or raise ScaleUnavailable."""
        ...


class LineSource(Protocol):
    def readline(self, timeout: float) -> Optional[str]:
        """Return the next line, or None if nothing arrived within timeout.

        Raise ScaleUnavailable(CLOSED) if the port has gone away.
        """
        ...


# ------------------------------------------------------------------ parsing

# Format from spike S-01:  ST,GS,+0002.00lb   (ST = stable, US = unstable).
# Units must be "lb": CON-02 stores weight in pounds, so a scale switched to
# kg or oz is rejected rather than having its number read as pounds.
_LINE_RE = re.compile(r"^(ST|US),GS,([+-]?\d+\.\d+)lb$")


@dataclass(frozen=True)
class Reading:
    stable: bool
    weight_lb: float


def parse_line(line: str) -> Optional[Reading]:
    """Return a Reading, or None if the line is garbled or not in pounds."""
    m = _LINE_RE.match(line.strip())
    if m is None:
        return None
    return Reading(stable=(m.group(1) == "ST"), weight_lb=float(m.group(2)))


# ------------------------------------------------------------------- reader

class ScaleReader:
    """Implements WeightSource on top of any LineSource."""

    def __init__(self, source: LineSource,
                 clock: Callable[[], float] = time.monotonic):
        self._source = source
        self._clock = clock
        self.last_stats: dict = {}

    def _drop_connection(self) -> None:
        """Close the source if it holds a connection; the next read reopens it."""
        close = getattr(self._source, "close", None)
        if callable(close):
            close()

    def read_weight(self) -> float:
        stats = {"lines": 0, "rejected": 0, "unstable": 0, "elapsed_s": 0.0}
        self.last_stats = stats
        start = self._clock()
        recent: list[float] = []

        while True:
            elapsed = self._clock() - start
            stats["elapsed_s"] = elapsed
            # Also catches a driver that returns later than the timeout it
            # was given (T-SR-21).
            if elapsed >= TOTAL_TIMEOUT_S:
                raise ScaleUnavailable(ScaleUnavailable.NO_STABLE,
                                       f"no stable weight in {TOTAL_TIMEOUT_S} s")

            wait = min(SILENCE_TIMEOUT_S, TOTAL_TIMEOUT_S - elapsed)
            line = self._source.readline(wait)
            if line is None:
                stats["elapsed_s"] = self._clock() - start
                if wait < SILENCE_TIMEOUT_S:
                    # Ran out of total time, not out of patience with silence.
                    raise ScaleUnavailable(ScaleUnavailable.NO_STABLE,
                                           f"no stable weight in {TOTAL_TIMEOUT_S} s")
                # A silent scale may have been unplugged: its old handle can
                # stay open but never deliver data again. Drop it so the next
                # read opens a fresh one (found in PR #23 review, T-SR-33).
                self._drop_connection()
                raise ScaleUnavailable(ScaleUnavailable.SILENT,
                                       f"no data for {SILENCE_TIMEOUT_S} s")

            stats["lines"] += 1
            reading = parse_line(line)
            if reading is None:
                stats["rejected"] += 1
                continue
            if not reading.stable:
                stats["unstable"] += 1
                recent.clear()           # book moved: start a fresh pair
                continue

            if recent and not _agree(reading.weight_lb, recent[-1]):
                recent.clear()
            recent.append(reading.weight_lb)
            if len(recent) >= NEEDED_STABLE:
                elapsed = self._clock() - start
                stats["elapsed_s"] = elapsed
                # A driver can return a line later than the timeout it was
                # given. Never accept a weight that completed after the
                # deadline (found in PR #23 review, T-SR-24).
                if elapsed > TOTAL_TIMEOUT_S:
                    raise ScaleUnavailable(ScaleUnavailable.NO_STABLE,
                                           f"stable weight arrived after {TOTAL_TIMEOUT_S} s")
                pair = recent[-NEEDED_STABLE:]
                return round(sum(pair) / NEEDED_STABLE, 2)


# ------------------------------------------------------------- line sources

class SerialLineSource:
    """A real USB/serial postal scale, through pyserial.

    pyserial is imported only here, so the rest of BookPack and every test run
    on the standard library alone (see docs/p3/scale-reader.md to install it
    on a station).

    The constructor never touches the hardware. The port is opened on the first
    readline(), which runs inside ScaleReader.read_weight(), so a missing
    pyserial, a wrong port name or an unplugged scale all surface as
    ScaleUnavailable from read_weight(), exactly where Packing Workflow catches
    it (found in PR #23 review). After a port error, or after the scale goes
    silent, the port is closed and the next read opens it again, so plugging
    the scale back in recovers without restarting BookPack (QAS-02 "no work
    lost"). Silence matters too: an unplugged USB scale can leave its old
    handle open but dead, returning no data and raising no error (T-SR-33).

    Verified with a fake pyserial (T-SR-29 to T-SR-33); never run against the
    bookstore's real scale (Q3).
    """

    def __init__(self, port: str, baudrate: int = 9600):
        self.port_name = port
        self.baudrate = baudrate
        self._port = None
        self._serial = None

    def _open(self) -> None:
        try:
            import serial  # type: ignore[import-not-found]
        except ImportError as exc:
            raise ScaleUnavailable(ScaleUnavailable.NOT_CONNECTED,
                                   "pyserial is not installed") from exc
        self._serial = serial
        try:
            self._port = serial.Serial(self.port_name, baudrate=self.baudrate, timeout=1.0)
        except (serial.SerialException, OSError, ValueError) as exc:
            self._port = None
            raise ScaleUnavailable(ScaleUnavailable.NOT_CONNECTED, str(exc)) from exc

    def readline(self, timeout: float) -> Optional[str]:
        if self._port is None:
            self._open()
        try:
            self._port.timeout = max(0.0, timeout)
            raw = self._port.readline()
        except (self._serial.SerialException, OSError) as exc:
            self.close()
            raise ScaleUnavailable(ScaleUnavailable.CLOSED, str(exc)) from exc
        if not raw:
            return None
        # A partial line (timeout mid-line) fails parse_line and is ignored.
        return raw.decode("ascii", "replace")

    def close(self) -> None:
        if self._port is not None:
            try:
                self._port.close()
            except Exception:
                pass
            self._port = None


class SimulatedScale:
    """Imitates the S-01 scale. Used for the demo until Q3 is answered.

    About 10 lines a second, unstable while the book settles, +/-0.02 lb noise
    once stable, and the odd garbled line. ``unplug_after`` makes it go silent
    to show the manual-entry fallback (FR-02).
    """

    LINE_INTERVAL_S = 0.1
    STABLE_NOISE_LB = 0.02

    def __init__(self, true_weight_lb: float, settle_lines: Optional[int] = None,
                 unplug_after: Optional[int] = None, garble_rate: float = 0.05,
                 seed: Optional[int] = None):
        self.true_weight = true_weight_lb
        self._rng = random.Random(seed)
        self.settle = settle_lines if settle_lines is not None else self._rng.randint(3, 8)
        self.unplug_after = unplug_after
        self.garble_rate = garble_rate
        self._sent = 0

    def _make_line(self, n: int) -> str:
        if n < self.settle:
            swing = 0.5 * (self.settle - n) / self.settle
            status = "US"
            value = self.true_weight + self._rng.uniform(-swing, swing)
        else:
            status = "ST"
            value = self.true_weight + self._rng.uniform(-self.STABLE_NOISE_LB,
                                                          self.STABLE_NOISE_LB)
        line = f"{status},GS,{max(0.0, round(value, 2)):+08.2f}lb"
        if self._rng.random() < self.garble_rate:
            cut = self._rng.randint(1, len(line) - 2)
            line = line[:cut] + "#?" + line[cut + 2:]
        return line + "\r\n"

    def readline(self, timeout: float) -> Optional[str]:
        timeout = max(0.0, timeout)
        if self.unplug_after is not None and self._sent >= self.unplug_after:
            time.sleep(timeout)          # unplugged: nothing ever arrives
            return None
        time.sleep(min(self.LINE_INTERVAL_S, timeout))
        if timeout < self.LINE_INTERVAL_S:
            return None
        line = self._make_line(self._sent)
        self._sent += 1
        return line


# ---------------------------------------------------------------------- CLI

def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m src.scale_reader",
                                description="Read one weight from the scale.")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--simulate", type=float, metavar="LB",
                       help="use the simulated scale with a book of this weight")
    group.add_argument("--port", help="serial port of a real scale, e.g. COM3 or /dev/ttyUSB0")
    p.add_argument("--unplug", action="store_true",
                   help="simulated scale goes silent after 3 lines")
    args = p.parse_args(argv)

    started = time.monotonic()
    try:
        if args.simulate is not None:
            source: LineSource = SimulatedScale(
                args.simulate, unplug_after=3 if args.unplug else None)
        else:
            source = SerialLineSource(args.port)
        reader = ScaleReader(source)
        weight = reader.read_weight()
    except ScaleUnavailable as exc:
        print(f"Scale unavailable ({exc.reason}) after "
              f"{time.monotonic() - started:.2f} s -> switch to manual entry (FR-02)")
        return 1
    s = reader.last_stats
    print(f"Weight: {weight:.2f} lb in {s['elapsed_s']:.2f} s "
          f"({s['lines']} lines, {s['unstable']} unstable, {s['rejected']} garbled ignored)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
