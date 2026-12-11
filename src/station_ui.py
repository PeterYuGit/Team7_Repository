"""Station UI: Terminal interface for the BookPack packing station.

Owner: Lucas (per Patrick's integration message).

This module is purely a presentation layer. It handles menus, basic input
gathering, formatting, and displaying outcome messages. All business logic,
validation, and record manipulation is delegated to the PackingWorkflow.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from typing import Any

from src.packing_workflow import (
    PackingWorkflow, Measurements, PackingDraft,
    PACKAGING_TYPES,
    FOUND, NOT_FOUND, LOOKUP_FAILED,
    SCALE_OK, MANUAL_ENTRY_NEEDED,
    READY, INVALID,
    SAVED, REASON_REQUIRED, UNKNOWN_PACKAGING, SAVE_FAILED
)


class StationUI:
    """Terminal interface for the packing station."""

    def __init__(self, packing_service: PackingWorkflow):
        self.packing = packing_service

    def run(self) -> None:
        """Main menu loop."""
        while True:
            print("\n=== BookPack Station ===")
            print("1. Pack a book")
            print("2. Exit")
            choice = input("Select an option: ").strip()

            if choice == "1":
                self._pack_flow()
            elif choice == "2":
                print("Goodbye.")
                break
            else:
                print("Invalid choice. Please enter 1 or 2.")

    # ------------------------------------------------------------------
    # Packing Flow (UC-01, UC-02)
    # ------------------------------------------------------------------

    def _pack_flow(self) -> None:
        print("\n--- Pack a Book ---")
        order_number = input("Enter order number: ").strip()
        
        # 1. Lookup
        start_out = self.packing.start(order_number)
        if start_out.status != FOUND:
            print(f"\n[Error] {start_out.message}")
            return

        record = start_out.record
        print(f"Found: {record.title} (Order {record.order_number})")

        # 2. Capture Weight
        weight_out = self.packing.capture_weight()
        if weight_out.status == SCALE_OK:
            weight = weight_out.weight_lb
            print(f"Scale reads: {weight:.2f} lb")
            weight_source = "scale"
        else:
            print(f"\n[Notice] {weight_out.message}")
            weight = self._get_positive_float("Enter weight manually (lb): ")
            if weight is None:
                print("Packing cancelled.")
                return
            weight_source = "manual"

        # 3. Capture Dimensions
        length = self._get_positive_float("Enter length (in): ")
        if length is None: return
        width = self._get_positive_float("Enter width (in): ")
        if width is None: return
        thickness = self._get_positive_float("Enter thickness (in): ")
        if thickness is None: return

        measurements = Measurements(
            weight_lb=weight,
            length_in=length,
            width_in=width,
            thickness_in=thickness,
            weight_source=weight_source
        )

        # 4. Preview Recommendation
        preview_out = self.packing.preview(record, measurements)
        if preview_out.status != READY:
            print(f"\n[Error] {preview_out.message}")
            return
        
        draft = preview_out.draft
        print(f"\nRecommendation: {draft.recommended_packaging} "
              f"(Class: {draft.size_class})")
        if draft.requires_inspection:
            print("(Note: This book will require inspection)")

        # 5. Selection & Override
        chosen_pkg, reason = self._handle_packaging_selection(draft)
        
        # If they typed an invalid packaging, we still pass it to confirm()
        # so the backend can formally reject it and return UNKNOWN_PACKAGING.
        
        # 6. Save (with retry loop preserving state)
        current_draft = draft
        current_pkg = chosen_pkg
        current_reason = reason

        while True:
            confirm_out = self.packing.confirm(
                draft=current_draft,
                chosen_packaging=current_pkg,
                override_reason=current_reason
            )

            if confirm_out.status == SAVED:
                print(f"\n[Success] {confirm_out.message}")
                break
            elif confirm_out.status in (UNKNOWN_PACKAGING, REASON_REQUIRED):
                print(f"\n[Error] {confirm_out.message}")
                # Let them retry the selection without re-entering dimensions
                current_pkg, current_reason = self._handle_packaging_selection(current_draft)
            elif confirm_out.status == SAVE_FAILED:
                print(f"\n[Error] {confirm_out.message}")
                print("Your data has been kept.")
                retry = input("Try saving again? (y/n): ").strip().lower()
                if retry != "y":
                    print("Save aborted. Returning to main menu.")
                    break
                # Loop goes back to confirm() with the same current_draft, current_pkg, current_reason

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _handle_packaging_selection(self, draft: PackingDraft) -> tuple[str | None, str | None]:
        """Prompts for packaging. Returns (chosen_packaging, override_reason)."""
        print(f"\nDefault packaging is: {draft.recommended_packaging}")
        print("Options:")
        print("  1. Use recommendation")
        for i, pkg in enumerate(PACKAGING_TYPES, start=2):
            print(f"  {i}. {pkg}")
        
        choice = input("Select packaging (1-4) or type a custom value: ").strip()
        
        chosen = None
        reason = None

        if choice == "1" or choice == "":
            return None, None
        elif choice in ("2", "3", "4"):
            chosen = PACKAGING_TYPES[int(choice) - 2]
        else:
            # User typed a string. Let the backend validate it.
            chosen = choice

        if chosen != draft.recommended_packaging:
            reason = input(f"Reason for overriding to '{chosen}': ").strip()
            if not reason:
                print("[Notice] A reason is required. Please try again.")
                return self._handle_packaging_selection(draft)

        return chosen, reason

    def _get_positive_float(self, prompt: str) -> float | None:
        while True:
            val = input(prompt).strip()
            if not val:
                return None # User pressed Enter to cancel
            try:
                f_val = float(val)
                if f_val > 0:
                    return f_val
                print("Value must be greater than 0.")
            except ValueError:
                print("Invalid number.")


# ----------------------------------------------------------------------
# Scaffolding for local testing / integration
# ----------------------------------------------------------------------

if __name__ == "__main__":
    # This block allows testing the UI standalone using a mock gateway
    # until Patrick wires up main.py.
    from src.record_gateway import RecordGateway
    from src.classification_rules import ClassificationRules
    from src.scale_reader import SimulatedScale, ScaleReader, ScaleUnavailable
    
    # Fake data matching the gateway's expected synthetic format
    fake_db = {
        "rec_1": {
            "order_number": "123", "title": "The Great Gatsby", "valuable": "yes"
        },
        "rec_2": {
            "order_number": "456", "title": "Dune", "valuable": False
        }
    }
    
    try:
        rules = ClassificationRules()
        gateway = RecordGateway(fake_db)
        
        # For the UI, we use a fake scale that always fails so we can test
        # the manual entry fallback easily during UI development.
        class BrokenScale:
            def read_weight(self): raise ScaleUnavailable("silent", "testing")
            
        workflow = PackingWorkflow(scale=BrokenScale(), rules=rules, store=gateway)
        ui = StationUI(workflow)
        ui.run()
    except KeyboardInterrupt:
        print("\nExiting.")
        sys.exit(0)