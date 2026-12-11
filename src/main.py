"""Entry point for the BookPack packing station."""

from argparse import ArgumentParser
import sys

from src.classification_rules import ClassificationRules
from src.scale_reader import ScaleReader, SimulatedScale
from src.record_gateway import RecordGateway
from src.packing_workflow import PackingWorkflow
from src.inspection_workflow import InspectionWorkflow


def build_demo_components() -> tuple[
    PackingWorkflow, InspectionWorkflow, RecordGateway
]:
    """Construct the packing station with synthetic demonstration data."""

    rows = {
        "R001": {
            "order_number": "A100",
            "title": "Introduction to Engineering",
            "valuable": False,
        },
        "R002": {
            "order_number": "A101",
            "title": "Rare First Edition",
            "valuable": True,
        },
        "R003": {
            "order_number": "A102",
            "title": "Computer Engineering Fundamentals",
            "valuable": False,
        },
    }

    rules = ClassificationRules()

    scale = ScaleReader(
        SimulatedScale(2.0, garble_rate=0, seed=1)
    )

    store = RecordGateway(rows)

    packing = PackingWorkflow(
        scale=scale,
        rules=rules,
        store=store,
    )

    inspection = InspectionWorkflow(store)

    return packing, inspection, store


def main() -> int:
    """Initialize the BookPack packing station."""

    parser = ArgumentParser(
        description="BookPack packing station"
    )
    parser.parse_args()

    try:
        packing, inspection, store = build_demo_components()
    except (OSError, ValueError) as exc:
        print(
            f"BookPack startup failed: {exc}",
            file=sys.stderr,
        )
        return 1

    print("BookPack packing station initialized.")
    print("Demo mode: simulated scale and synthetic records.")
    print("Station UI pending integration.")

    return 0


if __name__ == "__main__":
    sys.exit(main())