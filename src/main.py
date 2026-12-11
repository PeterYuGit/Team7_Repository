"""Entry point for the BookPack packing station."""

from argparse import ArgumentParser
import sys

from src.classification_rules import ClassificationRules
from src.scale_reader import ScaleReader, ScaleUnavailable, SimulatedScale
from src.record_gateway import RecordGateway
from src.packing_workflow import PackingWorkflow
from src.inspection_workflow import InspectionWorkflow
from src.station_ui import StationUI


class _UnavailableDemoScale:
    def read_weight(self) -> float:
        raise ScaleUnavailable(ScaleUnavailable.SILENT, "demo")


def build_demo_components(*, no_scale: bool = False) -> tuple[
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

    scale = (
        _UnavailableDemoScale() if no_scale else
        ScaleReader(SimulatedScale(2.0, garble_rate=0, seed=1))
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
    """Run the BookPack packing station."""

    parser = ArgumentParser(
        description="BookPack packing station"
    )
    parser.add_argument(
        "--no-scale", action="store_true",
        help="simulate an unavailable scale and enter weights manually",
    )
    args = parser.parse_args()

    try:
        packing, inspection, store = build_demo_components(no_scale=args.no_scale)
    except (OSError, ValueError) as exc:
        print(
            f"BookPack startup failed: {exc}",
            file=sys.stderr,
        )
        return 1

    scale_mode = "manual weight entry" if args.no_scale else "simulated scale"
    print(f"Demo mode: {scale_mode} and synthetic records.")
    StationUI(packing, inspection, store.view_by_order).run()

    return 0


if __name__ == "__main__":
    sys.exit(main())
