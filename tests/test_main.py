import subprocess
import sys
import unittest
from pathlib import Path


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
