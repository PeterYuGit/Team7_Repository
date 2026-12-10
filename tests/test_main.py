import subprocess
import sys
import unittest
from pathlib import Path

from unittest.mock import patch

from src.main import build_demo_components, main
from src.packing_workflow import Measurements


class EntryPointTests(unittest.TestCase):
    def test_module_launches_from_repository_root(self):
        result = subprocess.run(
            [sys.executable, "-m", "src.main"],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("BookPack", result.stdout)

class ComponentWiringTests(unittest.TestCase):
    def test_demo_records_are_available(self):
        packing, store = build_demo_components()

        result = packing.start("A100")

        self.assertEqual(result.status, "found")
        self.assertEqual(result.record.record_id, "R001")
        self.assertFalse(result.record.valuable)

    def test_simulated_scale_is_connected(self):
        packing, _ = build_demo_components()

        result = packing.capture_weight()

        self.assertEqual(result.status, "scale_ok")
        self.assertAlmostEqual(
            result.weight_lb, 2.0, delta=0.05
        )

    def test_packing_updates_shared_gateway(self):
        packing, store = build_demo_components()

        record = packing.start("A100").record
        measurements = Measurements(
            0.8, 9.0, 6.0, 1.0, "manual"
        )

        preview = packing.preview(record, measurements)

        self.assertEqual(preview.status, "ready")
        self.assertEqual(
            preview.draft.recommended_packaging,
            "Cardboard mailer",
        )

        self.assertNotIn(
            "packaging_type", store.get_saved("R001")
        )

        result = packing.confirm(preview.draft)

        self.assertEqual(result.status, "saved")

        saved = store.get_saved("R001")

        self.assertEqual(saved["weight_lb"], 0.8)
        self.assertEqual(saved["length_in"], 9.0)
        self.assertEqual(saved["width_in"], 6.0)
        self.assertEqual(saved["thickness_in"], 1.0)
        self.assertEqual(
            saved["packaging_type"], "Cardboard mailer"
        )
        self.assertEqual(
            saved["inspection_status"], "Not required"
        )
        self.assertIsNone(saved["override_reason"])

    def test_startup_failure_returns_nonzero(self):
        with patch("sys.argv", ["BookPack"]):
            with patch(
                "src.main.build_demo_components",
                side_effect=ValueError("Invalid configuration"),
            ):
                self.assertEqual(main(), 1)
