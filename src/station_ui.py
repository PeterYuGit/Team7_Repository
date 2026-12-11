"""Station UI: terminal interface for the BookPack packing station.

Owner: Lucas


Presentation layer for packing, inspection and saved-record review.
Classification, measurement validation and record saving stay in the backend.

Entries are kept on screen/in memory when something goes wrong:
- a failed preview lets the employee correct the measurements, with the
  earlier values offered as defaults;
- a failed save (UC-01 A7 / UC-02 A4) retries confirm() with the same draft,
  selected packaging and override reason, so nothing is typed twice.

Run the demo from the repository root:

    python -m src.main              # simulated scale
    python -m src.main --no-scale   # manual weight entry
"""
#(created with coding assisstance from Claude)
from __future__ import annotations

import math
from typing import Callable, Optional

from src.inspection_workflow import (
    AwaitingBook, InspectionWorkflow, FAIL, PASS, RESULT_SAVED,
    SAVE_FAILED as INSPECTION_SAVE_FAILED,
)
from src.packing_workflow import (
    PackingWorkflow, Measurements, PackingDraft, RecordStoreError,
    PACKAGING_TYPES,
    FOUND,
    SCALE_OK,
    READY,
    SAVED, REASON_REQUIRED, UNKNOWN_PACKAGING, SAVE_FAILED,
)
from src.record_gateway import RecordView

CANCEL_WORD = "q"


class _Cancelled(Exception):
    """The employee cancelled the current flow."""


class StationUI:
    """Terminal interface for the packing station."""

    def __init__(self, packing_service: PackingWorkflow,
                 inspection_service: InspectionWorkflow,
                 record_query: Callable[[str], Optional[RecordView]],
                 input_fn: Callable[[str], str] = input,
                 output_fn: Callable[..., None] = print):
        self.packing = packing_service
        self.inspection = inspection_service
        self._record_query = record_query
        self._in = input_fn
        self._out = output_fn

    # ------------------------------------------------------------------
    # Main menu (requirement 7: always return here)
    # ------------------------------------------------------------------

    def run(self) -> None:
        actions = {"1": self._pack_flow, "2": self._inspect_flow,
                   "3": self._review_flow}
        while True:
            self._out("\n=== BookPack Station ===")
            self._out("1. Pack a book")
            self._out("2. Inspect a book")
            self._out("3. Review a shipping record")
            self._out("4. Exit")
            try:
                choice = self._in("Select an option: ").strip()
                if choice == "4":
                    self._out("Goodbye.")
                    return
                action = actions.get(choice)
                if action is None:
                    self._out("Invalid choice. Please enter 1 to 4.")
                else:
                    action()
            except _Cancelled:
                self._out("\nCancelled. Returning to the main menu.")
            except (EOFError, KeyboardInterrupt):
                self._out("\nGoodbye.")
                return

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
                self._show_saved_record(draft.order_number)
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
    # Inspection and record review (UC-03, UC-04)
    # ------------------------------------------------------------------

    def _inspect_flow(self) -> None:
        self._out("\n--- Inspect a Book ---")
        awaiting = self.inspection.list_awaiting()
        self._out(awaiting.message)
        if not awaiting.books:
            return
        for book in awaiting.books:
            self._show_awaiting_book(book)

        order_number = self._read("Enter an awaiting order number (blank to go back): ")
        if not order_number:
            return
        for book in awaiting.books:
            if book.order_number == order_number:
                break
        else:
            self._out("That order is not awaiting inspection.")
            return

        selected = self.inspection.select_book(book.record_id)
        self._out(selected.message)
        if selected.book is None:
            return
        self._show_awaiting_book(selected.book)

        result = self._read("Result (Pass/Fail, q to cancel): ").capitalize()
        while result not in (PASS, FAIL):
            result = self._read("Enter Pass or Fail (q to cancel): ").capitalize()
        inspector = self._read("Inspector name (q to cancel): ")
        while not inspector:
            inspector = self._read("Enter the inspector's name (q to cancel): ")

        while True:
            outcome = self.inspection.record_result(book.record_id, result, inspector)
            self._out(outcome.message)
            if outcome.status == RESULT_SAVED:
                self._show_saved_record(order_number)
                return
            if outcome.status != INSPECTION_SAVE_FAILED:
                return
            if self._read("Try saving the result again? (y/n): ").lower() != "y":
                return

    def _show_awaiting_book(self, book: AwaitingBook) -> None:
        self._out(
            f"{book.order_number} - {book.title} | {book.weight_lb:.2f} lb | "
            f"{book.length_in:g} x {book.width_in:g} x {book.thickness_in:g} in | "
            f"{book.packaging_type}"
        )

    def _review_flow(self) -> None:
        self._out("\n--- Review a Shipping Record ---")
        order_number = self._read("Enter order number (blank to go back): ")
        if order_number:
            self._show_saved_record(order_number)

    def _show_saved_record(self, order_number: str) -> None:
        try:
            record = self._record_query(order_number)
        except RecordStoreError as exc:
            self._out(f"[Error] Could not read the shipping record: {exc}")
            return
        if record is None:
            self._out(f"No shipping record found for order {order_number}.")
            return
        self._out(f"Order: {record.order_number} - {record.title}")
        if record.weight_lb is None:
            self._out("This record has no saved packing information.")
            return
        self._out(f"Weight: {record.weight_lb:.2f} lb")
        self._out(f"Packaging: {record.packaging_type}")
        self._out(f"Inspection: {record.inspection_status}")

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


if __name__ == "__main__":
    from src.main import main

    raise SystemExit(main())
