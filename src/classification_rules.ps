import json
import math
from pathlib import Path


class ClassificationRules:

    # FR-09, CON-01: max shipping weight allowed
    MAX_WEIGHT = 70.0

    def __init__(self, rules_file=None):
        if rules_file is None:
            rules_file = Path(__file__).with_name("rules.json")

        with open(rules_file, "r") as file:
            self.rules = json.load(file)

    # FR-09, CON-01: validate weight
    def validate_weight(self, weight):
        return math.isfinite(weight) and 0 < weight <= self.MAX_WEIGHT

    # FR-04: determine size class
    def classify(self, weight, thickness):
        if not self.validate_weight(weight):
            raise ValueError("Invalid book weight")

        if not math.isfinite(thickness) or thickness <= 0:
            raise ValueError("Invalid book thickness")

        if (weight <= self.rules["smallWeightLimit"]
                and thickness <= self.rules["smallThicknessLimit"]):
            return "Small"

        elif weight <= self.rules["mediumWeightLimit"]:
            return "Medium"

        else:
            return "Large"

    # FR-05, FR-06, FR-07, FR-16: recommend packaging
    def recommend_packaging(self, size_class, valuable=False):
        if valuable:
            return "Reinforced box"

        if size_class == "Small":
            return "Cardboard mailer"

        elif size_class == "Medium":
            return "Padded mailer"

        elif size_class == "Large":
            return "Reinforced box"

        else:
            raise ValueError("Invalid size class")

    # FR-08: determine whether inspection is required
    def requires_inspection(self, weight, weight_source="manual"):
        if not self.validate_weight(weight):
            raise ValueError("Invalid book weight")

        limit = self.rules["inspectionWeightLimit"]
        tolerance = self.rules["scaleTolerance"]

        if weight_source == "scale":
            return weight >= limit - tolerance

        elif weight_source == "manual":
            return weight > limit

        else:
            raise ValueError("Invalid weight source")

    # Combine classification results for packing workflow
    def evaluate(self, weight, thickness,
                 valuable=False, weight_source="manual"):

        size_class = self.classify(weight, thickness)

        packaging = self.recommend_packaging(
            size_class, valuable
        )

        inspection = self.requires_inspection(
            weight, weight_source
        )

        return {
            "sizeClass": size_class,
            "recommendedType": packaging,
            "requiresInspection": inspection
        }
