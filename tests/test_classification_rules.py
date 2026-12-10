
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
            (0.99, 0.9, "Small"),
            (1.0, 0.9, "Small"),
            (1.01, 0.9, "Medium"),
            (1.1, 0.9, "Medium"),

            (0.9, 0.99, "Small"),
            (0.9, 1.0, "Small"),
            (0.9, 1.01, "Medium"),
            (0.9, 1.1, "Medium"),

            (1.0, 1.0, "Small"),

            (2.9, 1.0, "Medium"),
            (2.99, 1.0, "Medium"),
            (3.0, 1.0, "Medium"),
            (3.01, 1.0, "Large"),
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
        cases = [
            0, -1, "1.0", None, True, False,
            float("nan"), float("inf"), float("-inf")
        ]

        for thickness in cases:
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
        cases = [
            0, -1, 70.01, 71,
            "2.0", None, True, False,
            float("nan"), float("inf"), float("-inf"),
            10**400
        ]

        for weight in cases:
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

    # ADR-03: verify invalid configurations are rejected
    def assert_invalid_configuration(self, modified_rules):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "rules.json"

            with open(path, "w") as file:
                json.dump(modified_rules, file)

            with self.assertRaises(ValueError):
                ClassificationRules(path)

    # ADR-03: missing required configuration keys
    def test_missing_configuration_keys(self):
        for key in self.rules.rules:
            with self.subTest(key=key):
                modified_rules = self.rules.rules.copy()
                del modified_rules[key]

                self.assert_invalid_configuration(modified_rules)

    # ADR-03: incorrect types and non-finite values
    def test_invalid_configuration_values(self):
        invalid_values = [
            "1.0", None, True, False,
            float("nan"), float("inf"), float("-inf")
        ]

        for key in self.rules.rules:
            for value in invalid_values:
                with self.subTest(key=key, value=value):
                    modified_rules = self.rules.rules.copy()
                    modified_rules[key] = value

                    self.assert_invalid_configuration(modified_rules)

    # ADR-03: invalid threshold ranges
    def test_invalid_threshold_ranges(self):
        cases = [
            ("smallWeightLimit", -1.0),
            ("smallWeightLimit", 0),
            ("smallWeightLimit", 71.0),
            ("smallThicknessLimit", -1.0),
            ("smallThicknessLimit", 0),
            ("mediumWeightLimit", -1.0),
            ("mediumWeightLimit", 0),
            ("mediumWeightLimit", 71.0),
            ("inspectionWeightLimit", -1.0),
            ("inspectionWeightLimit", 0),
            ("inspectionWeightLimit", 71.0),
            ("scaleTolerance", -0.05),
            ("smallWeightLimit", 10**400),
            ("mediumWeightLimit", 10**400),
            ("inspectionWeightLimit", 10**400),
            ("scaleTolerance", 10**400)
        ]

        for key, value in cases:
            with self.subTest(key=key, value=value):
                modified_rules = self.rules.rules.copy()
                modified_rules[key] = value

                self.assert_invalid_configuration(modified_rules)

    # ADR-03: inconsistent classification thresholds
    def test_inconsistent_classification_thresholds(self):
        modified_rules = self.rules.rules.copy()
        modified_rules["smallWeightLimit"] = 4.0
        modified_rules["mediumWeightLimit"] = 3.0

        self.assert_invalid_configuration(modified_rules)

    # ADR-03: excessive scale tolerance
    def test_excessive_scale_tolerance(self):
        modified_rules = self.rules.rules.copy()
        modified_rules["scaleTolerance"] = 6.0

        self.assert_invalid_configuration(modified_rules)

    # ADR-03: configuration must be a JSON object
    def test_invalid_configuration_structure(self):
        for value in [[], None, "invalid", 5]:
            with self.subTest(value=value):
                self.assert_invalid_configuration(value)


if __name__ == "__main__":
    unittest.main()
