"""Record Gateway tests. Oracles: docs/p3/packing-workflow.md contract,
FR-10 (save fields), FR-16 (absent valuable = false), KD-02 (real bool)."""
import unittest

from src.packing_workflow import PackingWorkflow, Measurements, RecordStoreError
from src.classification_rules import ClassificationRules
from src.scale_reader import ScaleReader, SimulatedScale
from src.record_gateway import RecordGateway, ShippingRecord, to_bool

def rows():
    return {"r1": {"order_number": "A1", "title": "Plain"},
            "r2": {"order_number": "A2", "title": "Rare", "valuable": "true"},
            "r3": {"order_number": "A3", "title": "Text no", "valuable": "false"},
            "r4": {"order_number": "A4", "title": "Weird", "valuable": "maybe"}}

def update(**kw):
    u = dict(weight_lb=2.0, length_in=9.0, width_in=6.0, thickness_in=1.0,
             packaging_type="Cardboard mailer", inspection_status="Not required",
             override_reason=None)
    u.update(kw)
    return u

class FindTests(unittest.TestCase):
    def test_missing_order_returns_none(self):            # contract: None if no match
        self.assertIsNone(RecordGateway(rows()).find_by_order("ZZ"))
    def test_absent_valuable_is_false_bool(self):         # FR-16
        r = RecordGateway(rows()).find_by_order("A1")
        self.assertIs(r.valuable, False)
    def test_text_true_becomes_bool_true(self):           # KD-02
        self.assertIs(RecordGateway(rows()).find_by_order("A2").valuable, True)
    def test_text_false_becomes_bool_false(self):         # KD-02: "false" must not be truthy
        self.assertIs(RecordGateway(rows()).find_by_order("A3").valuable, False)
    def test_unrecognized_valuable_raises(self):          # fail loudly, not guess
        with self.assertRaises(RecordStoreError):
            RecordGateway(rows()).find_by_order("A4")
    def test_duplicate_order_raises(self):
        r = rows(); r["r5"] = {"order_number": "A1", "title": "Dup"}
        with self.assertRaises(RecordStoreError):
            RecordGateway(r).find_by_order("A1")
    def test_row_missing_title_raises(self):
        with self.assertRaises(RecordStoreError):
            RecordGateway({"x": {"order_number": "B1"}}).find_by_order("B1")
    def test_record_has_contract_fields(self):
        r = RecordGateway(rows()).find_by_order("A1")
        self.assertEqual((r.record_id, r.order_number, r.title), ("r1", "A1", "Plain"))

class SaveTests(unittest.TestCase):
    def test_save_stores_all_fr10_fields(self):           # FR-10
        g = RecordGateway(rows()); g.save_packing("r1", update())
        saved = g.get_saved("r1")
        self.assertEqual(saved["packaging_type"], "Cardboard mailer")
        self.assertEqual(saved["inspection_status"], "Not required")
        self.assertIsNone(saved["override_reason"])
    def test_unknown_record_raises(self):
        with self.assertRaises(RecordStoreError):
            RecordGateway(rows()).save_packing("nope", update())
    def test_missing_key_raises_and_writes_nothing(self):
        g = RecordGateway(rows()); u = update(); del u["packaging_type"]
        with self.assertRaises(RecordStoreError):
            g.save_packing("r1", u)
        self.assertNotIn("packaging_type", g.get_saved("r1"))
    def test_bad_inspection_status_raises_and_writes_nothing(self):
        g = RecordGateway(rows())
        with self.assertRaises(RecordStoreError):
            g.save_packing("r1", update(inspection_status="Pass"))
        self.assertNotIn("inspection_status", g.get_saved("r1"))
    def test_unknown_packaging_type_raises_and_writes_nothing(self):  # Table 3.1 types only
        g = RecordGateway(rows())
        with self.assertRaises(RecordStoreError):
            g.save_packing("r1", update(packaging_type="Poly mailer"))
        self.assertNotIn("packaging_type", g.get_saved("r1"))
    def test_input_rows_not_aliased(self):
        src = rows(); g = RecordGateway(src); g.save_packing("r1", update())
        self.assertNotIn("packaging_type", src["r1"])

class ToBoolTests(unittest.TestCase):
    def test_values(self):
        for v, want in [(True, True), (False, False), (None, False), (1, True),
                        (0, False), ("Y", True), ("N", False), (" TRUE ", True)]:
            self.assertIs(to_bool(v), want, v)
    def test_bad_values_raise(self):
        for v in (2, "maybe", [], {}):
            with self.assertRaises(RecordStoreError):
                to_bool(v)

class WithPackingWorkflowTests(unittest.TestCase):
    """The real workflow, rules and scale over the real gateway."""
    def make(self, r=None):
        g = RecordGateway(r or rows())
        return g, PackingWorkflow(ScaleReader(SimulatedScale(2.0)), ClassificationRules(), g)
    def test_found_and_not_found(self):
        _, w = self.make()
        self.assertEqual(w.start("A1").status, "found")
        self.assertEqual(w.start("ZZ").status, "not_found")
    def test_end_to_end_save(self):                        # UC-01 steps 9-10
        g, w = self.make()
        rec = w.start("A1").record
        draft = w.preview(rec, Measurements(2.0, 9.0, 6.0, 1.0, "manual")).draft
        self.assertEqual(w.confirm(draft).status, "saved")
        self.assertEqual(g.get_saved("r1")["packaging_type"], draft.recommended_packaging)
    def test_valuable_text_flows_through_as_valuable(self):  # FR-16
        _, w = self.make()
        rec = w.start("A2").record
        self.assertTrue(w.preview(rec, Measurements(2.0, 9.0, 6.0, 1.0, "manual")).draft.valuable)
    def test_text_false_is_not_valuable_in_workflow(self):   # KD-02 closed
        _, w = self.make()
        rec = w.start("A3").record
        self.assertFalse(w.preview(rec, Measurements(2.0, 9.0, 6.0, 1.0, "manual")).draft.valuable)
    def test_bad_flag_surfaces_as_lookup_failed(self):
        _, w = self.make()
        self.assertEqual(w.start("A4").status, "lookup_failed")

if __name__ == "__main__":
    unittest.main()