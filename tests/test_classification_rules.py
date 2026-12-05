import unittest
import json
import tempfile
from pathlib import Path
from src.classification_rules import ClassificationRules


class TestClassificationRules(unittest.TestCase):

    def setUp(self):
        self.rules = ClassificationRules()

    # FR-04: test classification boundaries
    def test_classification(self):
        cases = [
            (0.9, 0.9, "Small"),
            (1.0, 0.9, "Small"),
            (1.1, 0.9, "Medium"),
            (0.9, 1.0, "Small"),
            (0.9, 1.1, "Medium"),
            (1.0, 1.0, "Small"),
            (2.9, 1.0, "Medium"),
            (3.0, 1.0, "Medium"),
            (3.1, 1.0, "Large")
        ]

        for weight, thickness, expected in cases:
            with self.subTest(weight=weight, thickness=thickness):
                self.assertEqual(
                    self.rules.classify(weight, thickness),
                    expected
                )

    # Test invalid thickness
    def test_invalid_thickness(self):
        for thickness in [0, -1, float("nan"), float("inf")]:
            with self.subTest(thickness=thickness):
                with self.assertRaises(ValueError):
                    self.rules.classify(1.0, thickness)
    
    
    # FR-05: small book packaging
    def test_small_packaging(self):
        self.assertEqual(
            self.rules.recommend_packaging("Small"),
            "Cardboard mailer"
        )

    # FR-06: medium book packaging
    def test_medium_packaging(self):
        self.assertEqual(
            self.rules.recommend_packaging("Medium"),
            "Padded mailer"
        )

    # FR-07: large book packaging
    def test_large_packaging(self):
        self.assertEqual(
            self.rules.recommend_packaging("Large"),
            "Reinforced box"
        )

    # FR-08: manual inspection threshold
    def test_manual_inspection(self):
        self.assertFalse(
            self.rules.requires_inspection(4.9, "manual")
        )
        self.assertFalse(
            self.rules.requires_inspection(5.0, "manual")
        )
        self.assertTrue(
            self.rules.requires_inspection(5.1, "manual")
        )

    # FR-08, CH-01: scale tolerance
    def test_scale_inspection(self):
        self.assertFalse(
            self.rules.requires_inspection(4.94, "scale")
        )
        self.assertTrue(
            self.rules.requires_inspection(4.95, "scale")
        )
        self.assertTrue(
            self.rules.requires_inspection(5.0, "scale")
        )
        self.assertTrue(
            self.rules.requires_inspection(5.05, "scale")
        )
        self.assertTrue(
            self.rules.requires_inspection(5.06, "scale")
        )

    # FR-09, CON-01: invalid weights
    def test_invalid_weights(self):
        for weight in [0, -1, 70.01, 71]:
            with self.subTest(weight=weight):
                self.assertFalse(
                    self.rules.validate_weight(weight)
                )

                with self.assertRaises(ValueError):
                    self.rules.classify(weight, 1.0)

    # FR-09: valid weight boundaries
    def test_valid_weights(self):
        self.assertTrue(self.rules.validate_weight(0.01))
        self.assertTrue(self.rules.validate_weight(69.99))
        self.assertTrue(self.rules.validate_weight(70.0))

    # FR-16: valuable book exception
    def test_valuable_books(self):
        for size_class in ["Small", "Medium", "Large"]:
            with self.subTest(size_class=size_class):
                self.assertEqual(
                    self.rules.recommend_packaging(
                        size_class, valuable=True
                    ),
                    "Reinforced box"
                )

    # FR-16: missing valuable flag defaults to False
    def test_missing_valuable_flag(self):
        result = self.rules.evaluate(0.5, 0.5)

        self.assertEqual(
            result["recommendedType"],
            "Cardboard mailer"
        )

    # FR-16: valuable books retain their size class
    def test_valuable_classification(self):
        result = self.rules.evaluate(
            0.5, 0.5, valuable=True
        )

        self.assertEqual(result["sizeClass"], "Small")
        self.assertEqual(
            result["recommendedType"],
            "Reinforced box"
        )
        self.assertFalse(result["requiresInspection"])

    # UC-01: combined classification results
    def test_evaluate(self):
        result = self.rules.evaluate(6.0, 2.0)

        self.assertEqual(result["sizeClass"], "Large")
        self.assertEqual(
            result["recommendedType"],
            "Reinforced box"
        )
        self.assertTrue(result["requiresInspection"])

    # ADR-03, QAS-04: configurable thresholds
    def test_configuration_change(self):
        modified_rules = self.rules.rules.copy()
        modified_rules["smallWeightLimit"] = 1.5

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.json"

            with open(path, "w") as file:
                json.dump(modified_rules, file)

            updated_rules = ClassificationRules(path)

            self.assertEqual(
                self.rules.classify(1.2, 0.5),
                "Medium"
            )
            self.assertEqual(
                updated_rules.classify(1.2, 0.5),
                "Small"
            )


if __name__ == "__main__":
    unittest.main()
