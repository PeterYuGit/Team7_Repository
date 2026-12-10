"""Unit tests for the Scale Reader (owner: Nicholas Suther).

Every test states its oracle and where that oracle comes from (P3 section 4.3).
No hardware and no real waiting: a scripted line source and a fake clock let
the timing tests run instantly and give the same result on every run.
"""

import unittest

from src.scale_reader import ScaleReader, ScaleUnavailable, SimulatedScale, parse_line


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class ScriptedSource:
    """Plays back (gap_seconds, line) pairs against a FakeClock.

    A line of None means "the port closed" at that point. When the script runs
    out, the scale is silent forever.
    """

    def __init__(self, clock, script):
        self.clock = clock
        self.script = list(script)
        self._waited = 0.0  # time already spent waiting for the next line

    def readline(self, timeout):
        if not self.script:
            self.clock.now += timeout
            return None
        gap, line = self.script[0]
        remaining = gap - self._waited
        if remaining > timeout:
            self.clock.now += timeout
            self._waited += timeout
            return None
        self.clock.now += remaining
        self._waited = 0.0
        self.script.pop(0)
        if line is None:
            raise ScaleUnavailable(ScaleUnavailable.CLOSED, "port closed")
        return line + "\r\n"


def st(lb):
    return f"ST,GS,{lb:+08.2f}lb"


def us(lb):
    return f"US,GS,{lb:+08.2f}lb"


def read_ok(test, reader):
    """Call read_weight() where the oracle is "a weight is returned".

    Any exception means the expected result was not met, so it is reported as
    a failed assertion, not as a crashed test.
    """
    try:
        return reader.read_weight()
    except Exception as exc:          # noqa: BLE001 - any exception fails the oracle
        test.fail(f"expected a weight, got {type(exc).__name__}: {exc}")


def expect_unavailable(test, reader):
    """Call read_weight() where the oracle is "ScaleUnavailable is raised".

    Returning a weight, or raising any other exception (a crash), means the
    expected result was not met and is reported as a failed assertion.
    Returns an object with .exception, like assertRaises does.
    """
    import types
    try:
        weight = reader.read_weight()
    except ScaleUnavailable as exc:
        return types.SimpleNamespace(exception=exc)
    except Exception as exc:          # noqa: BLE001 - a crash fails the oracle
        test.fail(f"expected ScaleUnavailable, got {type(exc).__name__}: {exc}")
    test.fail(f"expected ScaleUnavailable, got a weight: {weight}")


def make_reader(script):
    clock = FakeClock()
    return ScaleReader(ScriptedSource(clock, script), clock=clock), clock


class TestStableWeight(unittest.TestCase):

    def test_T_SR_01_known_2lb_weight(self):
        """T-SR-01 | 2.00 lb stable readings -> 2.00 lb +/-0.05 | FR-01 acceptance criterion"""
        reader, _ = make_reader([(0.1, st(2.00)), (0.1, st(2.00))])
        self.assertAlmostEqual(read_ok(self, reader), 2.00, delta=0.05)

    def test_T_SR_02_noise_within_tolerance(self):
        """T-SR-02 | 2.00 lb with +/-0.02 noise -> within 2.00 +/-0.05 | FR-01; noise level from S-01"""
        reader, _ = make_reader([(0.1, st(2.02)), (0.1, st(1.99))])
        self.assertAlmostEqual(read_ok(self, reader), 2.00, delta=0.05)

    def test_T_SR_03_waits_for_stable(self):
        """T-SR-03 | unstable lines are never returned; result is the stable weight | ADR-02 (accept only a stable reading)"""
        reader, _ = make_reader([(0.1, us(3.40)), (0.1, us(2.60)), (0.1, us(2.10)),
                                 (0.1, st(2.00)), (0.1, st(2.00))])
        self.assertEqual(read_ok(self, reader), 2.00)
        self.assertEqual(reader.last_stats["unstable"], 3)

    def test_T_SR_04_unstable_between_stables_restarts_pair(self):
        """T-SR-04 | ST 2.00, US, ST 2.00 -> not accepted yet; the book moved, so a fresh pair is needed (4 lines read) | ADR-02 (accept only a settled weight)"""
        reader, _ = make_reader([(0.1, st(2.00)), (0.1, us(2.50)),
                                 (0.1, st(2.00)), (0.1, st(2.00))])
        self.assertEqual(read_ok(self, reader), 2.00)
        self.assertEqual(reader.last_stats["lines"], 4)

    def test_T_SR_05_disagreeing_stables_not_accepted(self):
        """T-SR-05 | stable 1.70 then 2.00, 2.01 -> 1.70 is discarded, result 2.00 +/-0.05 (not 1.85) | ADR-02 (only a settled weight is accepted), FR-01"""
        reader, _ = make_reader([(0.1, st(1.70)), (0.1, st(2.00)), (0.1, st(2.01))])
        self.assertAlmostEqual(read_ok(self, reader), 2.00, delta=0.05)
        self.assertEqual(reader.last_stats["lines"], 3)

    def test_T_SR_06_garbled_lines_ignored(self):
        """T-SR-06 | garbled lines are skipped, weight still read | P2 6.4 (Zone 0: every scale line validated), ADR-02"""
        reader, _ = make_reader([(0.1, "ST,G#?+0002.00lb"), (0.1, st(2.00)),
                                 (0.1, "\x00\x00garbage"), (0.1, st(2.00))])
        self.assertEqual(read_ok(self, reader), 2.00)
        self.assertEqual(reader.last_stats["rejected"], 2)

    def test_T_SR_07_over_70lb_passed_on_unchanged(self):
        """T-SR-07 | 71.00 lb is returned as 71.00, not clamped or dropped | P2 6.3 (range check belongs to Classification Rules, FR-09/CON-01)"""
        reader, _ = make_reader([(0.1, st(71.00)), (0.1, st(71.00))])
        self.assertEqual(read_ok(self, reader), 71.00)

    def test_T_SR_20_negative_weight_passed_on(self):
        """T-SR-20 | scale sends -1.00 lb (bad tare) -> returned as -1.00 so it can be rejected | FR-09 (reject <= 0 lb), P2 6.3"""
        reader, _ = make_reader([(0.1, st(-1.00)), (0.1, st(-1.00))])
        self.assertEqual(read_ok(self, reader), -1.00)

    def test_T_SR_08_flag_boundary_weight(self):
        """T-SR-08 | 5.00 lb book -> 5.00 +/-0.05 (inside the FR-08 tolerance band) | FR-01, FR-08 (CH-01)"""
        reader, _ = make_reader([(0.1, st(5.02)), (0.1, st(5.01))])
        self.assertAlmostEqual(read_ok(self, reader), 5.00, delta=0.05)


class TestScaleUnavailable(unittest.TestCase):

    def test_T_SR_09_silent_from_start(self):
        """T-SR-09 | scale sends nothing -> ScaleUnavailable within 1.5 s | QAS-02, FR-02"""
        reader, clock = make_reader([])
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.SILENT)
        self.assertLessEqual(clock.now, 1.5)

    def test_T_SR_10_unplugged_while_settling(self):
        """T-SR-10 | scale stops mid-settle -> ScaleUnavailable within 1.5 s of the last line | QAS-02, FR-02"""
        reader, clock = make_reader([(0.1, us(2.5)), (0.1, us(2.2)), (0.1, us(2.1))])
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.SILENT)
        self.assertLessEqual(clock.now - 0.3, 1.5)

    def test_T_SR_11_never_settles(self):
        """T-SR-11 | scale keeps sending unstable lines -> gives up by 3.0 s | ADR-02 give-up limit of 3.0 s (team design value, docs/p3/scale-reader.md)"""
        reader, clock = make_reader([(0.1, us(2.0))] * 100)
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.NO_STABLE)
        self.assertLessEqual(clock.now, 3.0 + 0.1)

    def test_T_SR_19_quiet_near_deadline(self):
        """T-SR-19 | unstable for 2.5 s, then quiet -> gives up at 3.0 s, not 3.5 s | ADR-02 give-up limit of 3.0 s (team design value)"""
        reader, clock = make_reader([(0.1, us(2.0))] * 25)
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.NO_STABLE)
        self.assertAlmostEqual(clock.now, 3.0, delta=0.01)

    def test_T_SR_21_late_driver_still_gives_up(self):
        """T-SR-21 | serial driver returns each line 0.6 s late, ignoring the timeout -> still gives up by 3.6 s | ADR-02 give-up limit of 3.0 s (team design value)"""
        clock = FakeClock()

        class LateSource:
            def readline(self, timeout):
                clock.now += 0.6          # ignores the timeout it was given
                return us(2.0) + "\r\n"

        reader = ScaleReader(LateSource(), clock=clock)
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.NO_STABLE)
        self.assertLessEqual(clock.now, 3.0 + 0.6)

    def test_T_SR_12_port_closed(self):
        """T-SR-12 | port closes (cable pulled) -> ScaleUnavailable, not a crash | FR-02, QAS-02"""
        reader, _ = make_reader([(0.1, us(2.0)), (0.1, None)])
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.CLOSED)

    def test_T_SR_13_gap_under_limit_is_not_disconnect(self):
        """T-SR-13 | 0.9 s gap between lines -> still reads the weight | ADR-02 (about 1 s before a disconnect is noticed)"""
        reader, _ = make_reader([(0.1, st(2.00)), (0.9, st(2.00))])
        self.assertEqual(read_ok(self, reader), 2.00)

    def test_T_SR_14_gap_over_limit_is_disconnect(self):
        """T-SR-14 | 1.2 s gap between lines -> ScaleUnavailable | QAS-02 (detect within 1.5 s), ADR-02"""
        reader, _ = make_reader([(0.1, st(2.00)), (1.2, st(2.00))])
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.SILENT)


class TestLineParser(unittest.TestCase):

    def test_T_SR_15_reads_pounds(self):
        """T-SR-15 | 'ST,GS,+0002.00lb' -> stable, 2.00 lb | S-01 line format, ADR-02"""
        r = parse_line("ST,GS,+0002.00lb\r\n")
        self.assertTrue(r.stable)
        self.assertEqual(r.weight_lb, 2.00)

    def test_T_SR_16_rejects_other_units(self):
        """T-SR-16 | a reading in kg or oz is rejected, never read as pounds | CON-02 (weight stored in pounds)"""
        self.assertIsNone(parse_line("ST,GS,+0002.00kg"))
        self.assertIsNone(parse_line("ST,GS,+0032.00oz"))


class TestSimulatedScale(unittest.TestCase):
    """The simulator is what the demo runs on, so check it end to end (real time, ~1 s)."""

    def test_T_SR_17_simulated_scale_end_to_end(self):
        """T-SR-17 | simulated 2.00 lb book -> 2.00 +/-0.05 within 1.05 s | FR-01; QAS-01 (scale read budget 1.05 s of QR-01's 3 s)"""
        reader = ScaleReader(SimulatedScale(2.00, settle_lines=3, garble_rate=0.0, seed=1))
        self.assertAlmostEqual(read_ok(self, reader), 2.00, delta=0.05)
        self.assertLessEqual(reader.last_stats["elapsed_s"], 1.05)

    def test_T_SR_18_simulated_unplug(self):
        """T-SR-18 | simulated scale unplugged -> ScaleUnavailable within 1.5 s of last line | QAS-02, FR-02"""
        reader = ScaleReader(SimulatedScale(2.00, settle_lines=8, unplug_after=2, seed=1))
        ctx = expect_unavailable(self, reader)
        self.assertLessEqual(reader.last_stats["elapsed_s"], 0.2 + 1.5)


class LateSource:
    """A driver that ignores the timeout: each line arrives after its own gap."""

    def __init__(self, clock, script):
        self.clock = clock
        self.script = list(script)

    def readline(self, timeout):
        gap, line = self.script.pop(0)
        self.clock.now += gap
        return line + "\r\n"


class TestReviewRegressions(unittest.TestCase):
    """Defects Patrick found reviewing PR #23 (commit dc8d9b9)."""

    def test_T_SR_24_stable_pair_completed_late_is_rejected(self):
        """T-SR-24 | stable 2.00 at 0.1 s, stable 2.00 at 3.1 s -> ScaleUnavailable, not 2.00 | ADR-02 give-up limit of 3.0 s; PR #23 review defect 1"""
        clock = FakeClock()
        reader = ScaleReader(LateSource(clock, [(0.1, st(2.00)), (3.0, st(2.00))]), clock=clock)
        ctx = expect_unavailable(self, reader)
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.NO_STABLE)

    def test_T_SR_25_stable_pair_completed_on_deadline_is_accepted(self):
        """T-SR-25 | stable 2.00 at 1.0 s and at exactly 3.0 s -> 2.00 accepted (limit is inclusive) | ADR-02 give-up limit of 3.0 s"""
        clock = FakeClock()
        reader = ScaleReader(LateSource(clock, [(1.0, st(2.00)), (2.0, st(2.00))]), clock=clock)
        self.assertEqual(read_ok(self, reader), 2.00)

    def test_T_SR_26_readings_exactly_0_04_apart_agree(self):
        """T-SR-26 | 1.98 then 2.02 (0.04 apart) -> accepted as the first pair, 2.00 +/-0.05 | AGREE_LB = 0.04 from S-01 noise of +/-0.02; FR-01; PR #23 review defect 2"""
        reader, _ = make_reader([(0.1, st(1.98)), (0.1, st(2.02)),
                                 (0.1, st(5.00)), (0.1, st(5.00))])
        self.assertAlmostEqual(read_ok(self, reader), 2.00, delta=0.05)   # FR-01 tolerance
        self.assertEqual(reader.last_stats["lines"], 2)

    def test_T_SR_27_readings_0_05_apart_do_not_agree(self):
        """T-SR-27 | 1.97 then 2.02 (0.05 apart) -> not a pair; result comes from the next agreeing pair | AGREE_LB = 0.04 from S-01 noise of +/-0.02"""
        reader, _ = make_reader([(0.1, st(1.97)), (0.1, st(2.02)), (0.1, st(2.02))])
        self.assertEqual(read_ok(self, reader), 2.02)
        self.assertEqual(reader.last_stats["lines"], 3)

    def test_T_SR_28_other_pairs_at_0_04_agree(self):
        """T-SR-28 | pairs exactly 0.04 apart at several weights all agree (float rounding cannot break any) | AGREE_LB = 0.04; PR #23 review defect 2"""
        for low in (0.46, 0.96, 1.01, 2.98, 4.98, 5.01, 69.96):
            with self.subTest(low=low):
                reader, _ = make_reader([(0.1, st(low)), (0.1, st(low + 0.04))])
                self.assertAlmostEqual(read_ok(self, reader), low + 0.02, delta=0.05)   # FR-01 tolerance
                self.assertEqual(reader.last_stats["lines"], 2)


class FakeSerialException(Exception):
    pass


class FakePort:
    """Stands in for pyserial's Serial. Plays scripted reads: bytes, or an exception.

    Like a real USB scale that was unplugged and plugged back in, only the most
    recently opened handle receives data. An older handle stays open but dead:
    it never raises, it just returns nothing (b"") forever.
    """

    script = []
    opened = 0
    fail_open = False
    latest = None

    def __init__(self, port, baudrate=9600, timeout=None):
        if FakePort.fail_open:
            raise FakeSerialException(f"could not open port {port}")
        FakePort.opened += 1
        FakePort.latest = self
        self.timeout = timeout

    def readline(self):
        if self is not FakePort.latest:
            return b""                      # stale handle: silent, no error
        item = FakePort.script.pop(0) if FakePort.script else b""
        if isinstance(item, Exception):
            raise item
        return item

    def close(self):
        pass


def fake_pyserial():
    import types
    mod = types.ModuleType("serial")
    mod.Serial = FakePort
    mod.SerialException = FakeSerialException
    return mod


class TestSerialLineSource(unittest.TestCase):
    """The real-scale adapter, run against a fake pyserial. Not hardware evidence (Q3)."""

    def setUp(self):
        from unittest import mock
        FakePort.script, FakePort.opened, FakePort.fail_open, FakePort.latest = [], 0, False, None
        patcher = mock.patch.dict("sys.modules", {"serial": fake_pyserial()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_T_SR_29_bad_port_reported_by_read_weight(self):
        """T-SR-29 | wrong port name -> constructing is fine; read_weight raises ScaleUnavailable(not_connected) | FR-02; PR #23 review (errors inside the documented boundary)"""
        from src.scale_reader import SerialLineSource
        FakePort.fail_open = True
        source = SerialLineSource("COM99")          # must not raise
        ctx = expect_unavailable(self, ScaleReader(source))
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.NOT_CONNECTED)

    def test_T_SR_30_reads_weight_through_serial(self):
        """T-SR-30 | port sends two stable 2.00 lb lines -> 2.00 | FR-01"""
        from src.scale_reader import SerialLineSource
        FakePort.script = [b"US,GS,+0002.40lb\r\n", b"ST,GS,+0002.00lb\r\n", b"ST,GS,+0002.00lb\r\n"]
        self.assertEqual(read_ok(self, ScaleReader(SerialLineSource("COM3"))), 2.00)

    def test_T_SR_31_cable_pulled_then_replugged(self):
        """T-SR-31 | port error mid-read -> ScaleUnavailable(closed); next read reopens and succeeds | FR-02; QAS-02 (no work lost)"""
        from src.scale_reader import SerialLineSource
        source = SerialLineSource("COM3")
        FakePort.script = [b"US,GS,+0002.40lb\r\n", FakeSerialException("device disconnected")]
        ctx = expect_unavailable(self, ScaleReader(source))
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.CLOSED)
        FakePort.script = [b"ST,GS,+0002.00lb\r\n", b"ST,GS,+0002.00lb\r\n"]
        self.assertEqual(read_ok(self, ScaleReader(source)), 2.00)
        self.assertEqual(FakePort.opened, 2)

    def test_T_SR_33_silent_scale_reconnects_on_next_read(self):
        """T-SR-33 | scale goes silent (no error) -> ScaleUnavailable(silent); after replug, next read opens a fresh handle and gets 2.00 | FR-02; QAS-02 (no work lost, recover without restart); PR #23 review (Patrick, 30f3556)"""
        from src.scale_reader import SerialLineSource
        clock = FakeClock()
        source = SerialLineSource("COM3")
        # Every empty read advances the fake clock by the timeout it was given.
        real_readline = source.readline

        def timed_readline(timeout):
            line = real_readline(timeout)
            if line is None:
                clock.now += timeout
            return line

        source.readline = timed_readline
        FakePort.script = [b"US,GS,+0002.40lb\r\n"]          # then silence
        ctx = expect_unavailable(self, ScaleReader(source, clock=clock))
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.SILENT)

        # Scale plugged back in: the OS gives a new handle; the old one stays dead.
        FakePort.latest = object()
        FakePort.script = [b"ST,GS,+0002.00lb\r\n", b"ST,GS,+0002.00lb\r\n"]
        self.assertAlmostEqual(read_ok(self, ScaleReader(source, clock=clock)), 2.00, delta=0.05)
        self.assertEqual(FakePort.opened, 2)

    def test_T_SR_32_pyserial_missing(self):
        """T-SR-32 | pyserial not installed -> read_weight raises ScaleUnavailable(not_connected), never ImportError | FR-02; docs/p3/scale-reader.md install note"""
        from unittest import mock
        from src.scale_reader import SerialLineSource
        with mock.patch.dict("sys.modules", {"serial": None}):
            source = SerialLineSource("COM3")
            ctx = expect_unavailable(self, ScaleReader(source))
        self.assertEqual(ctx.exception.reason, ScaleUnavailable.NOT_CONNECTED)


class TestDemoCommand(unittest.TestCase):
    """The command we run at the demo: python -m src.scale_reader ..."""

    def run_cli(self, args):
        import contextlib
        import io
        from src.scale_reader import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(args)
        return code, out.getvalue()

    def test_T_SR_22_demo_unplug_says_manual_entry(self):
        """T-SR-22 | --unplug -> exit code 1 and tells the user to switch to manual entry | FR-02, UC-01 alt. flow 3a"""
        code, out = self.run_cli(["--simulate", "2.0", "--unplug"])
        self.assertEqual(code, 1)
        self.assertIn("manual entry", out)

    def test_T_SR_23_missing_port_is_not_a_crash(self):
        """T-SR-23 | a serial port that does not exist -> ScaleUnavailable, exit code 1, no traceback | FR-02, QAS-02"""
        code, out = self.run_cli(["--port", "BOOKPACK_NO_SUCH_PORT"])
        self.assertEqual(code, 1)
        self.assertIn("not_connected", out)


if __name__ == "__main__":
    unittest.main()
