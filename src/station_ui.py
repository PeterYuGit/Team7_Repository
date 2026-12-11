"""Station UI: terminal interface for the BookPack packing station.

Owner: Lucas


Presentation layer only. It shows menus, gathers and checks input, calls the
Packing Workflow (start, capture_weight, preview, confirm) and displays the
outcome messages it returns. Classification, validation of measurements and
record saving all stay in the backend (UC-01, UC-02).

Entries are kept on screen/in memory when something goes wrong:
- a failed preview lets the employee correct the measurements, with the
  earlier values offered as defaults;
- a failed save (UC-01 A7 / UC-02 A4) retries confirm() with the same draft,
  selected packaging and override reason, so nothing is typed twice.

Run the demo from the repository root:

    python -m src.station_ui              # simulated scale
    python -m src.station_ui --no-scale   # scale unplugged: manual weight
"""
#(created with coding assisstance from Claude)
from __future__ import annotations

import math
import sys
from typing import Callable, Optional

from src.packing_workflow import (
    PackingWorkflow, Measurements, PackingDraft,
    PACKAGING_TYPES,
    FOUND,
    SCALE_OK,
    READY,
    SAVED, REASON_REQUIRED, UNKNOWN_PACKAGING, SAVE_FAILED,
)

CANCEL_WORD = "q"


class _Cancelled(Exception):
    """The employee cancelled the current packing flow."""


class StationUI:
    """Terminal interface for the packing station."""

    def __init__(self, packing_service: PackingWorkflow,
                 input_fn: Callable[[str], str] = input,
                 output_fn: Callable[..., None] = print):
        self.packing = packing_service
        self._in = input_fn
        self._out = output_fn

    # ------------------------------------------------------------------
    # Main menu (requirement 7: always return here)
    # ------------------------------------------------------------------

    def run(self) -> None:
        while True:
            self._out("\n=== BookPack Station ===")
            self._out("1. Pack a book")
            self._out("2. Exit")
            try:
                choice = self._in("Select an option: ").strip()
            except (EOFError, KeyboardInterrupt):
                self._out("\nGoodbye.")
                return

            if choice == "1":
                try:
                    self._pack_flow()
                except _Cancelled:
                    self._out("\nPacking cancelled. Nothing was saved.")
                except (EOFError, KeyboardInterrupt):
                    self._out("\nPacking cancelled. Nothing was saved.")
            elif choice == "2":
                self._out("Goodbye.")
                return
            else:
                self._out("Invalid choice. Please enter 1 or 2.")

    # ------------------------------------------------------------------
    # Packing flow (UC-01, UC-02)
    # ------------------------------------------------------------------

    def _pack_flow(self) -> None:
        self._out("\n--- Pack a Book ---")
        self._out(f"(Type '{CANCEL_WORD}' at any prompt to cancel and return to the menu.)")

        record = self._lookup_order()
        if record is None:
            return

        measurements, draft = self._collect_and_preview(record)
        chosen, reason = self._select_packaging(draft)
        self._confirm_and_save(draft, chosen, reason)

    # 1. Order number lookup ------------------------------------------

    def _lookup_order(self):
        """Ask for an order number until one is found. Blank returns to menu."""
        while True:
            order_number = self._read("Enter order number (blank to go back): ")
            if not order_number:
                return None

            outcome = self.packing.start(order_number)
            if outcome.status == FOUND:
                record = outcome.record
                self._out(f"Found: {record.title} (Order {record.order_number})")
                if getattr(record, "valuable", False):
                    self._out("(Note: this is a valuable book.)")
                return record

            # NOT_FOUND or LOOKUP_FAILED: show the backend message, ask again.
            self._out(f"\n[Error] {outcome.message}")

    # 2-3. Weight, dimensions, preview --------------------------------

    def _collect_and_preview(self, record) -> tuple[Measurements, PackingDraft]:
        scale_weight = self._capture_weight()
        defaults: dict[str, Optional[float]] = {
            "weight": scale_weight, "length": None, "width": None, "thickness": None,
        }

        while True:
            weight = self._ask_number("Weight (lb)", defaults["weight"])
            # A weight typed or changed by hand is no longer a scale reading.
            from_scale = scale_weight is not None and weight == scale_weight
            length = self._ask_number("Length (in)", defaults["length"])
            width = self._ask_number("Width (in)", defaults["width"])
            thickness = self._ask_number("Thickness (in)", defaults["thickness"])

            measurements = Measurements(
                weight_lb=weight, length_in=length, width_in=width,
                thickness_in=thickness,
                weight_source="scale" if from_scale else "manual",
            )

            outcome = self.packing.preview(record, measurements)
            if outcome.status == READY:
                draft = outcome.draft
                self._show_recommendation(draft)
                return measurements, draft

            # INVALID: keep what was typed as defaults so only the bad value
            # needs to change.
            self._out(f"\n[Error] {outcome.message}")
            self._out("Please correct the measurements (press Enter to keep a value).")
            defaults = {"weight": weight, "length": length,
                        "width": width, "thickness": thickness}

    def _capture_weight(self) -> Optional[float]:
        """Try the scale. Returns the scale weight, or None for manual entry."""
        self._out("\nReading the scale...")
        outcome = self.packing.capture_weight()
        if outcome.status == SCALE_OK:
            self._out(f"Scale reads: {outcome.weight_lb:.2f} lb")
            return outcome.weight_lb
        self._out(f"\n[Notice] {outcome.message}")
        return None

    def _show_recommendation(self, draft: PackingDraft) -> None:
        m = draft.measurements
        self._out("\n--- Recommendation ---")
        self._out(f"Book:        {draft.title} (Order {draft.order_number})")
        self._out(f"Weight:      {m.weight_lb:.2f} lb ({m.weight_source})")
        self._out(f"Size (L x W x T): {m.length_in:g} x {m.width_in:g} x {m.thickness_in:g} in")
        self._out(f"Size class:  {draft.size_class}")
        self._out(f"Packaging:   {draft.recommended_packaging}")
        if draft.valuable:
            self._out("Valuable:    yes")
        if draft.requires_inspection:
            self._out("(Note: this book will require inspection before it can ship.)")

    # 4-5. Packaging choice and override ------------------------------

    def _select_packaging(self, draft: PackingDraft) -> tuple[Optional[str], Optional[str]]:
        """Return (chosen_packaging, override_reason).

        (None, None) means "use the recommendation". Choosing the recommended
        type from the list is treated the same way, since it is not an
        override (UC-02 A2).
        """
        while True:
            self._out(f"\nRecommended packaging: {draft.recommended_packaging}")
            self._out("  1. Use recommendation")
            for i, pkg in enumerate(PACKAGING_TYPES, start=2):
                self._out(f"  {i}. {pkg}")

            choice = self._read("Select packaging (1-4, Enter = recommendation): ")
            if choice in ("", "1"):
                return None, None
            if choice not in {str(i) for i in range(2, 2 + len(PACKAGING_TYPES))}:
                self._out("Invalid choice. Please enter a number from 1 to 4.")
                continue

            chosen = PACKAGING_TYPES[int(choice) - 2]
            if chosen == draft.recommended_packaging:
                return None, None

            reason = self._ask_override_reason(chosen)
            if reason is None:
                continue  # blank reason: back to the packaging list
            return chosen, reason

    def _ask_override_reason(self, chosen: str) -> Optional[str]:
        self._out(f"\nOverriding the recommendation with '{chosen}' needs a reason.")
        reason = self._read("Reason (blank to choose again): ")
        return reason or None

    # 6. Confirm and save ---------------------------------------------

    def _confirm_and_save(self, draft: PackingDraft,
                          chosen: Optional[str], reason: Optional[str]) -> None:
        self._show_summary(draft, chosen, reason)
        if self._read("Save this packing record? (y/n): ").lower() != "y":
            self._out("Not saved. Returning to the main menu.")
            return

        while True:
            outcome = self.packing.confirm(
                draft, chosen_packaging=chosen, override_reason=reason)

            if outcome.status == SAVED:
                self._out(f"\n[Success] {outcome.message}")
                update = outcome.saved_update or {}
                self._out(f"Packaging: {update.get('packaging_type', draft.recommended_packaging)}")
                self._out(f"Inspection: {update.get('inspection_status', '')}")
                return

            self._out(f"\n[Error] {outcome.message}")

            if outcome.status in (REASON_REQUIRED, UNKNOWN_PACKAGING):
                # The UI already checks both, but the backend is the authority.
                chosen, reason = self._select_packaging(draft)
                continue

            if outcome.status == SAVE_FAILED:
                # Draft, packaging choice and reason are all still held in
                # this method, so a retry re-sends exactly the same entries.
                self._out("Your entries have been kept.")
                if self._read("Try saving again? (y/n): ").lower() != "y":
                    self._out("Not saved. Returning to the main menu.")
                    return
                continue

            # Unexpected status: do not loop forever.
            self._out("The record could not be saved. Returning to the main menu.")
            return

    def _show_summary(self, draft: PackingDraft,
                      chosen: Optional[str], reason: Optional[str]) -> None:
        m = draft.measurements
        packaging = chosen or draft.recommended_packaging
        self._out("\n--- Confirm ---")
        self._out(f"Order:       {draft.order_number} - {draft.title}")
        self._out(f"Weight:      {m.weight_lb:.2f} lb")
        self._out(f"Size (L x W x T): {m.length_in:g} x {m.width_in:g} x {m.thickness_in:g} in")
        self._out(f"Packaging:   {packaging}")
        if chosen:
            self._out(f"Override:    yes (recommended was {draft.recommended_packaging})")
            self._out(f"Reason:      {reason}")
        if draft.requires_inspection:
            self._out("Inspection:  required")

    # ------------------------------------------------------------------
    # Input helpers
    # ------------------------------------------------------------------

    def _read(self, prompt: str) -> str:
        """Read a line. The cancel word raises _Cancelled."""
        text = self._in(prompt).strip()
        if text.lower() == CANCEL_WORD:
            raise _Cancelled()
        return text

    def _ask_number(self, label: str, default: Optional[float] = None) -> float:
        """Ask for a finite number above 0. Enter accepts the default, if any."""
        hint = f" [{default:g}]" if default is not None else ""
        while True:
            text = self._read(f"Enter {label}{hint}: ")
            if not text:
                if default is not None:
                    return default
                self._out("A value is required.")
                continue
            try:
                value = float(text)
            except ValueError:
                self._out("Invalid number.")
                continue
            if not math.isfinite(value) or value <= 0:
                self._out("Value must be a number greater than 0.")
                continue
            return value


# ----------------------------------------------------------------------
# Standalone demo (main.py will do the real wiring)
# ----------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    from src.classification_rules import ClassificationRules
    from src.record_gateway import RecordGateway
    from src.scale_reader import (
        ScaleReader, ScaleUnavailable, SimulatedScale,
    )

    parser = argparse.ArgumentParser(description="BookPack station UI demo")
    parser.add_argument("--no-scale", action="store_true",
                        help="simulate an unplugged scale (manual weight entry)")
    args = parser.parse_args()

    demo_rows = {
        "rec_1": {"order_number": "123", "title": "The Great Gatsby", "valuable": "yes"},
        "rec_2": {"order_number": "456", "title": "Dune", "valuable": False},
    }

    class _UnpluggedScale:
        def read_weight(self) -> float:
            raise ScaleUnavailable(ScaleUnavailable.SILENT, "demo")

    scale = _UnpluggedScale() if args.no_scale else ScaleReader(SimulatedScale(2.0))

    try:
        workflow = PackingWorkflow(scale=scale, rules=ClassificationRules(),
                                   store=RecordGateway(demo_rows))
        StationUI(workflow).run()
    except KeyboardInterrupt:
        print("\nExiting.")
        sys.exit(0)