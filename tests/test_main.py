import subprocess
import sys
import unittest
from pathlib import Path

from unittest.mock import patch

from src.inspection_workflow import is_ready_to_ship
from src.main import build_demo_components, main
from src.packing_workflow import Measurements
from src.station_ui import StationUI


class EntryPointTests(unittest.TestCase):
    def test_module_launches_from_repository_root(self):
        result = subprocess.run(
            [sys.executable, "-m", "src.main"],
            cwd=Path(__file__).resolve().parents[1],
            input="4\n",
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("BookPack", result.stdout)
        self.assertIn("4. Exit", result.stdout)
        self.assertIn("Goodbye.", result.stdout)

    def test_no_scale_flag_allows_manual_packing(self):
        result = subprocess.run(
            [sys.executable, "-m", "src.main", "--no-scale"],
            cwd=Path(__file__).resolve().parents[1],
            input="1\nA100\n1.5\n9\n6\n0.75\n1\ny\n3\nA100\n4\n",
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Enter the weight by hand", result.stdout)
        self.assertIn("1.50 lb (manual)", result.stdout)
        self.assertIn("Weight: 1.50 lb\nPackaging: Padded mailer", result.stdout)
        self.assertIn("Goodbye.", result.stdout)


class ComponentWiringTests(unittest.TestCase):
    def test_demo_records_are_available(self):
        packing, _, store = build_demo_components()

        result = packing.start("A100")

        self.assertEqual(result.status, "found")
        self.assertEqual(result.record.record_id, "R001")
        self.assertFalse(result.record.valuable)

    def test_simulated_scale_is_connected(self):
        packing, _, _ = build_demo_components()

        result = packing.capture_weight()

        self.assertEqual(result.status, "scale_ok")
        self.assertAlmostEqual(result.weight_lb, 2.0, delta=0.05)

    def test_packing_updates_shared_gateway(self):
        packing, _, store = build_demo_components()

        record = packing.start("A100").record
        measurements = Measurements(0.8, 9.0, 6.0, 1.0, "manual")

        preview = packing.preview(record, measurements)

        self.assertEqual(preview.status, "ready")
        self.assertEqual(
            preview.draft.recommended_packaging,
            "Cardboard mailer",
        )

        self.assertNotIn("packaging_type", store.get_saved("R001"))

        result = packing.confirm(preview.draft)

        self.assertEqual(result.status, "saved")

        saved = store.get_saved("R001")

        self.assertEqual(saved["weight_lb"], 0.8)
        self.assertEqual(saved["length_in"], 9.0)
        self.assertEqual(saved["width_in"], 6.0)
        self.assertEqual(saved["thickness_in"], 1.0)
        self.assertEqual(saved["packaging_type"], "Cardboard mailer")
        self.assertEqual(saved["inspection_status"], "Not required")
        self.assertIsNone(saved["override_reason"])

    def test_startup_failure_returns_nonzero(self):
        with patch("sys.argv", ["BookPack"]):
            with patch(
                "src.main.build_demo_components",
                side_effect=ValueError("Invalid configuration"),
            ):
                self.assertEqual(main(), 1)

    def test_inspection_uses_shared_gateway(self):
        packing, inspection, store = build_demo_components()

        record = packing.start("A100").record
        measurements = Measurements(6.0, 9.0, 6.0, 1.0, "manual")

        preview = packing.preview(record, measurements)
        self.assertEqual(preview.status, "ready")

        confirmed = packing.confirm(preview.draft)
        self.assertEqual(confirmed.status, "saved")

        awaiting = inspection.list_awaiting()
        self.assertEqual(awaiting.count, 1)
        self.assertEqual(awaiting.books[0].record_id, "R001")

        result = inspection.record_result("R001", "Pass", "Demo Inspector")
        self.assertTrue(result.ready_to_ship)

        saved = store.get_saved("R001")
        self.assertEqual(saved["inspection_status"], "Passed")
        self.assertEqual(saved["shipping_status"], "Ready to ship")
        self.assertEqual(inspection.list_awaiting().count, 0)

    def test_record_review_reflects_saved_workflow_state(self):
        packing, inspection, store = build_demo_components()

        # Verify the initial unprocessed record.
        initial = store.view_by_order("A100")
        self.assertIsNotNone(initial)
        self.assertIsNone(initial.weight_lb)
        self.assertIsNone(initial.packaging_type)
        self.assertIsNone(initial.inspection_status)

        # Process a book requiring inspection.
        record = packing.start("A100").record
        measurements = Measurements(
            6.0, 9.0, 6.0, 1.0, "manual"
        )

        preview = packing.preview(record, measurements)
        self.assertEqual(preview.status, "ready")

        confirmed = packing.confirm(preview.draft)
        self.assertEqual(confirmed.status, "saved")

        # Verify the saved record through the review interface.
        reviewed = store.view_by_order("A100")
        self.assertIsNotNone(reviewed)
        self.assertEqual(reviewed.order_number, "A100")
        self.assertEqual(reviewed.weight_lb, 6.0)
        self.assertEqual(
            reviewed.packaging_type, "Reinforced box"
        )
        self.assertEqual(reviewed.inspection_status, "Awaiting inspection")

        # Verify that inspection updates the reviewed record.
        result = inspection.record_result(
            "R001", "Pass", "Demo Inspector"
        )
        self.assertTrue(result.ready_to_ship)

        reviewed = store.view_by_order("A100")
        self.assertEqual(reviewed.inspection_status, "Passed")
        self.assertEqual(reviewed.weight_lb, 6.0)

        # Verify an unknown order returns no record.
        self.assertIsNone(store.view_by_order("UNKNOWN"))


class StationAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.packing, self.inspection, self.store = build_demo_components()

    def run_station(self, *entries):
        answers = iter((*entries, "4"))
        output = []
        ui = StationUI(
            self.packing, self.inspection, self.store.view_by_order,
            input_fn=lambda prompt: next(answers), output_fn=output.append,
        )
        ui.run()
        self.assertEqual(list(answers), [])
        return "\n".join(output)

    def pack(self, order, weight):
        return self.run_station("1", order, weight, "9", "6", "0.75", "1", "y")

    def test_simulated_packing_and_record_review(self):
        output = self.pack("A100", "")
        self.assertIn("Scale reads: 2.00 lb", output)
        self.assertIn("2.00 lb (scale)", output)
        saved = self.store.get_saved("R001")
        self.assertEqual(
            (saved["weight_lb"], saved["length_in"], saved["width_in"],
             saved["thickness_in"], saved["packaging_type"], saved["inspection_status"]),
            (2.0, 9.0, 6.0, 0.75, "Padded mailer", "Not required"),
        )
        output = self.run_station("3", "A100", "3", "A101", "3", "UNKNOWN")
        self.assertIn("Order: A100 - Introduction to Engineering", output)
        self.assertIn("Weight: 2.00 lb\nPackaging: Padded mailer\nInspection: Not required", output)
        self.assertIn("This record has no saved packing information.", output)
        self.assertIn("No shipping record found for order UNKNOWN.", output)
        self.assertEqual(self.store.get_saved("R001"), saved)

    def test_invalid_inputs_and_cancel_leave_saved_state_unchanged(self):
        before = self.store.get_saved("R001")
        output = self.run_station(
            "1", "UNKNOWN", "A100", "text", "-1", "0", "71", "9", "6", "0.75", "q",
            "1", "A100", "0.8", "9", "6", "0.75", "1", "n",
        )
        self.assertIn("No shipping record for order UNKNOWN.", output)
        self.assertIn("Invalid number.", output)
        self.assertEqual(output.count("Value must be a number greater than 0."), 2)
        self.assertIn("Please correct the measurements", output)
        self.assertIn("Not saved.", output)
        self.assertNotIn("[Success]", output)
        self.assertEqual(self.store.get_saved("R001"), before)

    def test_override_requires_and_saves_a_nonblank_reason(self):
        before = self.store.get_saved("R001")
        pack_inputs = ("1", "A100", "0.8", "9", "6", "0.75", "3")
        output = self.run_station(*pack_inputs, "  ", "q")
        self.assertIn("needs a reason", output)
        self.assertNotIn("[Success]", output)
        self.assertEqual(self.store.get_saved("R001"), before)

        output = self.run_station(*pack_inputs, "Protect the cover", "y")
        saved = self.store.get_saved("R001")
        self.assertIn("Packaging: Padded mailer", output)
        self.assertEqual(
            (saved["packaging_type"], saved["override_reason"]),
            ("Padded mailer", "Protect the cover"),
        )

    def test_inspection_queue_pass_fail_and_repacked_failure(self):
        self.pack("A100", "6")
        self.pack("A101", "5.5")
        self.pack("A102", "0.8")
        saved = self.store.get_saved("R001")
        self.assertEqual(saved["shipping_status"], "Blocked")
        self.assertFalse(is_ready_to_ship(saved["inspection_status"]))
        output = self.run_station("2", "A102")
        self.assertIn("2 book(s) awaiting inspection.", output)
        self.assertIn("A100 - Introduction to Engineering | 6.00 lb | 9 x 6 x 0.75 in | Reinforced box", output)
        self.assertIn("A101 - Rare First Edition | 5.50 lb | 9 x 6 x 0.75 in | Reinforced box", output)
        self.assertNotIn("Computer Engineering Fundamentals", output)
        self.assertIn("That order is not awaiting inspection.", output)
        self.assertEqual(self.store.get_saved("R001"), saved)

        output = self.run_station("2", "A100", "Maybe", "Fail", "", "Lee", "3", "A100")
        self.assertIn("Fail saved. The book stays blocked", output)
        self.assertEqual(output.count("Inspection: Failed"), 2)
        failed = self.store.get_saved("R001")
        self.assertEqual((failed["shipping_status"], failed["inspector"]), ("Blocked", "Lee"))
        self.assertFalse(is_ready_to_ship(failed["inspection_status"]))
        self.assertTrue(failed["needs_repackaging"])

        output = self.run_station("2", "A101", "Pass", "Lee", "2")
        self.assertNotIn("A100 -", output)
        self.assertIn("Pass saved. The book is ready to ship.", output)
        self.assertIn("No books are awaiting inspection.", output)
        passed = self.store.get_saved("R002")
        self.assertEqual((passed["inspection_status"], passed["shipping_status"]),
                         ("Passed", "Ready to ship"))

        output = self.pack("A100", "4")
        self.assertIn("Inspection: Awaiting inspection", output)
        self.assertNotIn("Inspection: Not required", output)
        self.assertEqual(self.store.get_saved("R001")["shipping_status"], "Blocked")
        self.run_station("2", "A100", "Pass", "Lee")
        self.assertEqual(self.store.get_saved("R001")["shipping_status"], "Ready to ship")

    def test_overweight_repack_requires_a_fresh_pass(self):
        self.pack("A100", "6")
        self.run_station("2", "A100", "Pass", "Lee")
        self.assertEqual(self.store.get_saved("R001")["shipping_status"], "Ready to ship")

        self.pack("A100", "6.1")
        saved = self.store.get_saved("R001")
        self.assertEqual((saved["inspection_status"], saved["shipping_status"]),
                         ("Awaiting inspection", "Blocked"))
        self.assertFalse(is_ready_to_ship(saved["inspection_status"]))
        self.run_station("2", "A100", "Pass", "Lee")
        self.assertEqual(self.store.get_saved("R001")["shipping_status"], "Ready to ship")
