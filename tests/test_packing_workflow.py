"""Unit and component-integration tests for the Packing Workflow.

Owner: Afeef Zarraf. Every test names its oracle and where that oracle comes
from (P3 section 4.3): a numbered requirement, Table 3.1, or a numbered step or
alternate flow of UC-01 / UC-02 (P2 section 4). No expected value here was read
off a run of the code.

The real Classification Rules (with the approved rules.json) and the real
Scale Reader are used. Only the shipping record system is a test double,
because the Record Gateway contract is not merged yet and the live interface is
open (Q5).
"""

import unittest
from types import SimpleNamespace

from src.classification_rules import ClassificationRules
from src.packing_workflow import (
    AWAITING_INSPECTION, FOUND, INVALID, LOOKUP_FAILED, MANUAL_ENTRY_NEEDED,
    NOT_FOUND, NOT_REQUIRED, READY, REASON_REQUIRED, SAVE_FAILED, SAVED,
    SCALE_OK, UNKNOWN_PACKAGING, Measurements, PackingWorkflow, RecordStoreError,
)
from src.scale_reader import ScaleReader, ScaleUnavailable, SimulatedScale


# ------------------------------------------------------------- test doubles

class FakeScale:
    """Returns a fixed weight, or raises ScaleUnavailable when unplugged."""

    def __init__(self, weight=None, unavailable_reason=None):
        self.weight = weight
        self.unavailable_reason = unavailable_reason

    def read_weight(self):
        if self.unavailable_reason:
            raise ScaleUnavailable(self.unavailable_reason)
        return self.weight


class FakeStore:
    """Seeded synthetic shipping records with a write log and failure switches."""

    def __init__(self, records=(), fail_lookup=False, fail_save=False):
        self.records = {r.order_number: r for r in records}
        self.fail_lookup = fail_lookup
        self.fail_save = fail_save
        self.writes = []

    def find_by_order(self, order_number):
        if self.fail_lookup:
            raise RecordStoreError("connection refused")
        return self.records.get(order_number)

    def save_packing(self, record_id, update):
        if self.fail_save:
            raise RecordStoreError("write rejected")
        self.writes.append((record_id, dict(update)))


def record(order="A100", valuable=None, record_id=None):
    fields = dict(record_id=record_id or f"R-{order}", order_number=order,
                  title="Synthetic Test Title")
    if valuable is not None:  # None means the record has no valuable flag
        fields["valuable"] = valuable
    return SimpleNamespace(**fields)


def manual(weight, thickness=0.5, length=9.0, width=6.0):
    return Measurements(weight, length, width, thickness, "manual")


def scale(weight, thickness=0.5, length=9.0, width=6.0):
    return Measurements(weight, length, width, thickness, "scale")


class PackingTestCase(unittest.TestCase):
    def make(self, records=None, scale_double=None, **store_flags):
        recs = records if records is not None else [record()]
        self.store = FakeStore(recs, **store_flags)
        self.wf = PackingWorkflow(scale_double or FakeScale(1.0),
                                  ClassificationRules(), self.store)
        return self.wf

    def preview_ok(self, measurements, rec=None):
        rec = rec or self.store.records["A100"]
        out = self.wf.preview(rec, measurements)
        self.assertEqual(out.status, READY, out.message)
        return out.draft


# ------------------------------------------------------- UC-01 main flow

class TestOrdinaryPacking(PackingTestCase):

    def test_T_PW_01_small_book_end_to_end(self):
        """0.8 lb, 0.5 in -> Small, Cardboard mailer, not flagged; all FR-10
        fields saved to the right record only after confirm.
        Oracle: Table 3.1, FR-04/05/08/10, UC-01 steps (6)-(10). (IT-01)"""
        wf = self.make()
        self.assertEqual(wf.start("A100").status, FOUND)
        draft = self.preview_ok(manual(0.8, thickness=0.5, length=9, width=6))
        self.assertEqual(draft.size_class, "Small")
        self.assertEqual(draft.recommended_packaging, "Cardboard mailer")
        self.assertFalse(draft.requires_inspection)
        self.assertEqual(self.store.writes, [], "nothing saved before confirmation")

        out = wf.confirm(draft)
        self.assertEqual(out.status, SAVED)
        self.assertEqual(self.store.writes, [("R-A100", {
            "weight_lb": 0.8, "length_in": 9, "width_in": 6, "thickness_in": 0.5,
            "packaging_type": "Cardboard mailer",
            "inspection_status": NOT_REQUIRED, "override_reason": None,
        })])

    def test_T_PW_02_medium_and_large_recommendations(self):
        """Oracle: Table 3.1 and FR-06/07: 2.0 lb -> Medium, Padded mailer;
        4.0 lb -> Large, Reinforced box."""
        self.make()
        for weight, cls, pack in ((2.0, "Medium", "Padded mailer"),
                                  (4.0, "Large", "Reinforced box")):
            with self.subTest(weight=weight):
                draft = self.preview_ok(manual(weight))
                self.assertEqual((draft.size_class, draft.recommended_packaging),
                                 (cls, pack))

    def test_T_PW_03_dimensions_stored_unchanged_in_inches(self):
        """Same weight and thickness, different length/width: same class, and
        each record stores its own length and width.
        Oracle: FR-03, FR-10, Table 3.1 note (length/width do not affect class), CON-02. (IT-14)"""
        wf = self.make([record("A1"), record("A2")])
        d1 = self.preview_ok(manual(2.0, 0.75, 9.0, 6.0), self.store.records["A1"])
        d2 = self.preview_ok(manual(2.0, 0.75, 11.5, 8.25), self.store.records["A2"])
        self.assertEqual(d1.size_class, d2.size_class)
        wf.confirm(d1)
        wf.confirm(d2)
        saved = {rid: (u["length_in"], u["width_in"]) for rid, u in self.store.writes}
        self.assertEqual(saved, {"R-A1": (9.0, 6.0), "R-A2": (11.5, 8.25)})


# ------------------------------------------------- UC-01 alternate flows

class TestLookup(PackingTestCase):

    def test_T_PW_04_missing_order_writes_nothing(self):
        """Oracle: UC-01 A1: no record found, nothing saved. (IT-15)"""
        wf = self.make()
        out = wf.start("ZZZ999")
        self.assertEqual(out.status, NOT_FOUND)
        self.assertIsNone(out.record)
        self.assertEqual(self.store.writes, [])

    def test_T_PW_05_lookup_failure_is_not_reported_as_missing(self):
        """Oracle: interface-proposal RecordStore contract ("separate a missing
        record from a failed read"); IT-12."""
        wf = self.make(fail_lookup=True)
        self.assertEqual(wf.start("A100").status, LOOKUP_FAILED)

    def test_T_PW_06_blank_order_number(self):
        """Oracle: UC-01 A1 (no record can match an empty order number)."""
        wf = self.make()
        self.assertEqual(wf.start("   ").status, NOT_FOUND)


class TestWeighing(PackingTestCase):

    def test_T_PW_07_scale_weight_returned(self):
        """Oracle: FR-01, UC-01 step (4)."""
        wf = self.make(scale_double=FakeScale(2.0))
        out = wf.capture_weight()
        self.assertEqual((out.status, out.weight_lb), (SCALE_OK, 2.0))

    def test_T_PW_08_every_unavailable_reason_falls_back_to_manual(self):
        """Oracle: FR-02, UC-01 A2, ADR-02 (all four ScaleUnavailable reasons)."""
        for reason in (ScaleUnavailable.SILENT, ScaleUnavailable.NO_STABLE,
                       ScaleUnavailable.CLOSED, ScaleUnavailable.NOT_CONNECTED):
            with self.subTest(reason=reason):
                wf = self.make(scale_double=FakeScale(unavailable_reason=reason))
                self.assertEqual(wf.capture_weight().status, MANUAL_ENTRY_NEEDED)

    def test_T_PW_09_manual_fallback_saves_entered_weight(self):
        """Scale unavailable, 1.5 lb entered -> Medium, Padded mailer, 1.5 lb saved.
        Oracle: FR-02 acceptance criterion, FR-06, Table 3.1. (IT-02)"""
        wf = self.make(scale_double=FakeScale(unavailable_reason="silent"))
        self.assertEqual(wf.capture_weight().status, MANUAL_ENTRY_NEEDED)
        draft = self.preview_ok(manual(1.5))
        self.assertEqual(draft.recommended_packaging, "Padded mailer")
        wf.confirm(draft)
        self.assertEqual(self.store.writes[0][1]["weight_lb"], 1.5)


class TestValidation(PackingTestCase):

    def test_T_PW_10_invalid_weights_rejected_nothing_saved(self):
        """Oracle: FR-09 acceptance criterion (0, -1, 71 rejected, nothing
        saved), CON-01, UC-01 A3. (IT-03)"""
        self.make()
        for weight in (-1, 0, 70.01, 71):
            with self.subTest(weight=weight):
                out = self.wf.preview(self.store.records["A100"], manual(weight))
                self.assertEqual(out.status, INVALID)
                self.assertIsNone(out.draft)
        self.assertEqual(self.store.writes, [])

    def test_T_PW_11_upper_limit_70_lb_accepted_and_flagged(self):
        """Oracle: FR-09 (only > 70 rejected), FR-08 (> 5.0 flagged). (IT-03)"""
        self.make()
        draft = self.preview_ok(manual(70.0))
        self.assertTrue(draft.requires_inspection)

    def test_T_PW_12_invalid_dimensions_rejected(self):
        """Oracle: FR-03 (dimensions are lengths in inches, so must be positive
        numbers); UC-01 A3 pattern: show an error, save nothing."""
        self.make()
        bad = [manual(1.0, thickness=0), manual(1.0, length=0),
               manual(1.0, width=-2), manual(1.0, length=float("nan")),
               manual(1.0, width=float("inf"))]
        for m in bad:
            with self.subTest(m=m):
                out = self.wf.preview(self.store.records["A100"], m)
                self.assertEqual(out.status, INVALID)
        self.assertEqual(self.store.writes, [])


class TestInspectionFlag(PackingTestCase):

    def test_T_PW_13_manual_weight_threshold(self):
        """Oracle: FR-08 acceptance criterion: entered manually, 5.0 lb is not
        flagged and 5.1 lb is flagged; 4.99 not flagged. (IT-06)"""
        self.make()
        for weight, flagged in ((4.99, False), (5.0, False), (5.1, True)):
            with self.subTest(weight=weight):
                self.assertEqual(self.preview_ok(manual(weight)).requires_inspection,
                                 flagged)

    def test_T_PW_14_scale_weight_strict_cases_only(self):
        """Oracle: FR-08: from the scale, any book over 5.05 lb is always
        flagged. 4.90 is outside the +/-0.05 band so is not flagged. 4.95-5.05
        "may be flagged" and is deliberately not asserted (Q7/Q9). (IT-06)"""
        self.make()
        self.assertFalse(self.preview_ok(scale(4.90)).requires_inspection)
        self.assertTrue(self.preview_ok(scale(5.06)).requires_inspection)

    def test_T_PW_15_flagged_book_saved_as_awaiting_inspection(self):
        """Oracle: UC-01 A4 (status saved as awaiting inspection), FR-10, FR-14."""
        wf = self.make()
        wf.confirm(self.preview_ok(manual(6.0)))
        self.assertEqual(self.store.writes[0][1]["inspection_status"],
                         AWAITING_INSPECTION)


class SpyRules:
    """Wraps the real rules and records the arguments the workflow passes."""

    def __init__(self):
        self.real = ClassificationRules()
        self.calls = []

    def evaluate(self, weight, thickness, valuable=False, weight_source="manual"):
        self.calls.append((weight, thickness, valuable, weight_source))
        return self.real.evaluate(weight, thickness, valuable, weight_source)


class TestArgumentsPassedToRules(PackingTestCase):

    def test_T_PW_27_weight_source_and_valuable_reach_the_rules(self):
        """FR-08 judges a scale weight differently from a manual one, so the
        workflow must pass the weight source and the record's valuable flag to
        Classification Rules unchanged. This is checked directly because the
        only weights where the two sources give different results (4.95-5.05
        lb) have no strict FR-08 oracle (Q7/Q9).
        Oracle: interface-proposal ClassificationRules contract ("Measurements
        carry ... weight source"), FR-08, FR-16."""
        spy = SpyRules()
        store = FakeStore([record("V1", valuable=True), record("N1")])
        wf = PackingWorkflow(FakeScale(1.0), spy, store)
        wf.preview(store.records["V1"], scale(2.0, 0.75))
        wf.preview(store.records["N1"], manual(2.0, 0.75))
        self.assertEqual(spy.calls, [(2.0, 0.75, True, "scale"),
                                     (2.0, 0.75, False, "manual")])


class TestValuableBook(PackingTestCase):

    def test_T_PW_16_valuable_flag_forces_reinforced_box(self):
        """Oracle: FR-16 acceptance criterion: a 0.5 lb/0.5 in (Small) and a
        2.0 lb (Medium) valuable book both get "Reinforced box"; class and
        measurements are still recorded. UC-01 A5. (IT-05)"""
        wf = self.make([record("V1", valuable=True), record("V2", valuable=True)])
        d1 = self.preview_ok(manual(0.5, 0.5), self.store.records["V1"])
        d2 = self.preview_ok(manual(2.0, 0.75), self.store.records["V2"])
        self.assertEqual((d1.size_class, d1.recommended_packaging), ("Small", "Reinforced box"))
        self.assertEqual((d2.size_class, d2.recommended_packaging), ("Medium", "Reinforced box"))
        wf.confirm(d1)
        self.assertEqual(self.store.writes[0][1]["weight_lb"], 0.5)
        self.assertEqual(self.store.writes[0][1]["thickness_in"], 0.5)

    def test_T_PW_17_false_or_absent_flag_is_not_valuable(self):
        """Oracle: FR-16: the same books without the flag get "Cardboard mailer"
        and "Padded mailer"; a record with no valuable flag is not valuable. (IT-05)"""
        self.make([record("F1", valuable=False), record("N1", valuable=None)])
        for order in ("F1", "N1"):
            with self.subTest(order=order):
                rec = self.store.records[order]
                self.assertEqual(self.preview_ok(manual(0.5, 0.5), rec).recommended_packaging,
                                 "Cardboard mailer")
                self.assertEqual(self.preview_ok(manual(2.0, 0.75), rec).recommended_packaging,
                                 "Padded mailer")


class TestSaveFailure(PackingTestCase):

    def test_T_PW_18_save_failure_not_reported_as_success(self):
        """Oracle: UC-01 A7: the system says the record was not saved and keeps
        the entries on screen (the draft is returned intact). (IT-12)"""
        wf = self.make(fail_save=True)
        draft = self.preview_ok(manual(0.8))
        out = wf.confirm(draft)
        self.assertEqual(out.status, SAVE_FAILED)
        self.assertIsNone(out.saved_update)
        self.assertIs(out.draft, draft)

    def test_T_PW_19_retry_after_failure_saves_once(self):
        """Oracle: UC-01 A7 rejoins (9): confirming again after the failure is
        cleared saves the same entries."""
        wf = self.make(fail_save=True)
        draft = self.preview_ok(manual(0.8))
        wf.confirm(draft)
        self.store.fail_save = False
        self.assertEqual(wf.confirm(draft).status, SAVED)
        self.assertEqual(len(self.store.writes), 1)


# --------------------------------------------------------------- UC-02

class TestOverride(PackingTestCase):

    def test_T_PW_20_override_requires_reason(self):
        """Empty and whitespace reasons rejected with nothing saved; a written
        reason saves the chosen type and the reason in place of the
        recommendation. Oracle: FR-11, FR-12, FR-10, UC-02 A1 and step (6). (IT-07)"""
        wf = self.make()
        draft = self.preview_ok(manual(0.8))  # recommends Cardboard mailer
        for reason in (None, "", "   "):
            with self.subTest(reason=reason):
                out = wf.confirm(draft, "Padded mailer", reason)
                self.assertEqual(out.status, REASON_REQUIRED)
        self.assertEqual(self.store.writes, [])

        out = wf.confirm(draft, "Padded mailer", "Corner of cover already bent")
        self.assertEqual(out.status, SAVED)
        update = self.store.writes[0][1]
        self.assertEqual(update["packaging_type"], "Padded mailer")
        self.assertEqual(update["override_reason"], "Corner of cover already bent")

    def test_T_PW_21_choosing_recommended_type_is_not_an_override(self):
        """Oracle: UC-02 A2: no override is recorded; the recommendation is saved
        with no reason."""
        wf = self.make()
        draft = self.preview_ok(manual(0.8))
        for reason in (None, "I agree with it"):
            with self.subTest(reason=reason):
                self.assertEqual(wf.confirm(draft, "Cardboard mailer", reason).status, SAVED)
        self.assertEqual([u["override_reason"] for _, u in self.store.writes], [None, None])
        self.assertEqual([u["packaging_type"] for _, u in self.store.writes],
                         ["Cardboard mailer", "Cardboard mailer"])

    def test_T_PW_22_override_keeps_inspection_status(self):
        """Oracle: UC-02 postcondition: the inspection status is unchanged."""
        wf = self.make()
        draft = self.preview_ok(manual(6.0))  # Large, flagged
        wf.confirm(draft, "Padded mailer", "Customer request on order note")
        self.assertEqual(self.store.writes[0][1]["inspection_status"], AWAITING_INSPECTION)

    def test_T_PW_23_unknown_packaging_type_rejected(self):
        """Oracle: UC-02 step (2): the employee chooses from the packaging types
        FR-05/06/07 define; anything else is not a packaging type."""
        wf = self.make()
        draft = self.preview_ok(manual(0.8))
        self.assertEqual(wf.confirm(draft, "Shoebox", "fits").status, UNKNOWN_PACKAGING)
        self.assertEqual(self.store.writes, [])

    def test_T_PW_24_override_save_failure(self):
        """Oracle: UC-02 A4: override not saved, the chosen type and reason are
        kept, and confirming again with them saves the override (A4 rejoins
        step 5)."""
        wf = self.make(fail_save=True)
        draft = self.preview_ok(manual(0.8))  # recommends Cardboard mailer
        out = wf.confirm(draft, "Padded mailer", "Damaged corner")
        self.assertEqual(out.status, SAVE_FAILED)
        self.assertEqual(self.store.writes, [])
        self.assertEqual((out.chosen_packaging, out.override_reason),
                         ("Padded mailer", "Damaged corner"))

        self.store.fail_save = False
        retry = wf.confirm(out.draft, out.chosen_packaging, out.override_reason)
        self.assertEqual(retry.status, SAVED)
        self.assertEqual(self.store.writes[0][1]["packaging_type"], "Padded mailer")
        self.assertEqual(self.store.writes[0][1]["override_reason"], "Damaged corner")

    def test_T_PW_28_failed_save_without_override_keeps_nothing_extra(self):
        """Oracle: UC-01 A7: a failed save of the recommendation returns the
        draft; no override values are invented (UC-02 A2: no override)."""
        wf = self.make(fail_save=True)
        out = wf.confirm(self.preview_ok(manual(0.8)))
        self.assertEqual(out.status, SAVE_FAILED)
        self.assertIsNone(out.chosen_packaging)
        self.assertIsNone(out.override_reason)


# ------------------------------------- integration with the real Scale Reader

class TestWithRealScaleReader(PackingTestCase):

    def test_T_PW_25_simulated_scale_weight_flows_to_record(self):
        """Real ScaleReader over SimulatedScale(2.0): the saved weight is within
        2.00 +/- 0.05 lb and the book is Medium.
        Oracle: FR-01 acceptance criterion, Table 3.1."""
        wf = self.make(scale_double=ScaleReader(SimulatedScale(2.0, garble_rate=0, seed=7)))
        w = wf.capture_weight()
        self.assertEqual(w.status, SCALE_OK)
        self.assertAlmostEqual(w.weight_lb, 2.0, delta=0.05)
        draft = self.preview_ok(scale(w.weight_lb, 0.75))
        self.assertEqual(draft.size_class, "Medium")

    def test_T_PW_26_unplugged_simulated_scale_switches_to_manual(self):
        """Real ScaleReader over a SimulatedScale that goes silent before it is
        stable. Oracle: FR-02, UC-01 A2, ADR-02."""
        sim = SimulatedScale(2.0, settle_lines=5, unplug_after=2, seed=1)
        wf = self.make(scale_double=ScaleReader(sim))
        self.assertEqual(wf.capture_weight().status, MANUAL_ENTRY_NEEDED)


if __name__ == "__main__":
    unittest.main()
