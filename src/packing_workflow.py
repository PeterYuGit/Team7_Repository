"""Packing Workflow (application layer). Owner: Afeef Zarraf.

Coordinates UC-01 Process Book for Shipment and UC-02 Override Packaging
Recommendation (P2 section 4) between the station UI and three components that
main passes in (P2 section 6.3, ADR-01):

- ``WeightSource`` (Scale Reader): ``read_weight()`` returns pounds or raises
  ``ScaleUnavailable``.
- ``ClassificationRules``: ``evaluate(weight, thickness, valuable,
  weight_source)`` returns the size class, recommended packaging and
  inspection flag, or raises ``ValueError`` for an invalid measurement.
- ``RecordStore`` (Record Gateway): looks up and saves shipping records. The
  contract below is provisional until Jasmine's Record Gateway is merged.

Every method returns an outcome object instead of raising, so the UI can show
a message and keep the employee's entries on screen (UC-01 A7, UC-02 A4).
Nothing is written to the shipping record before ``confirm()`` succeeds its
checks.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Optional, Protocol

from src.scale_reader import ScaleUnavailable, WeightSource


# Packaging names exactly as Classification Rules returns them (FR-05/06/07).
PACKAGING_TYPES = ("Cardboard mailer", "Padded mailer", "Reinforced box")

# Inspection status values saved to the record (FR-10, FR-13/14).
AWAITING_INSPECTION = "Awaiting inspection"
NOT_REQUIRED = "Not required"

# Outcome status values the UI switches on.
FOUND = "found"
NOT_FOUND = "not_found"
LOOKUP_FAILED = "lookup_failed"
SCALE_OK = "scale_ok"
MANUAL_ENTRY_NEEDED = "manual_entry_needed"
READY = "ready"
INVALID = "invalid"
SAVED = "saved"
REASON_REQUIRED = "reason_required"
UNKNOWN_PACKAGING = "unknown_packaging"
SAVE_FAILED = "save_failed"


# ------------------------------------------------------------ record store

class RecordStoreError(Exception):
    """A definite read or write failure in the shipping record system.

    Provisional: the Record Gateway should raise this (or a subclass) so the
    workflow can tell a failure apart from a missing record. Move to
    src/models.py once the shared types are agreed.
    """


class RecordStore(Protocol):
    """Provisional contract, from docs/p3/interface-proposal.md.

    ``find_by_order`` returns a record with ``record_id``, ``order_number``,
    ``title`` and optionally ``valuable``, or ``None`` when no record matches.
    Both methods raise ``RecordStoreError`` on a definite failure.
    """

    def find_by_order(self, order_number: str) -> Optional[Any]: ...

    def save_packing(self, record_id: str, update: dict) -> None: ...


# ------------------------------------------------------------- data shapes

@dataclass(frozen=True)
class Measurements:
    """What the employee measured. Weight in pounds, sizes in inches (CON-02)."""

    weight_lb: float
    length_in: float
    width_in: float
    thickness_in: float
    weight_source: str  # "scale" or "manual"


@dataclass(frozen=True)
class PackingDraft:
    """The recommendation shown to the employee before anything is saved."""

    record_id: str
    order_number: str
    title: str
    valuable: bool
    measurements: Measurements
    size_class: str
    recommended_packaging: str
    requires_inspection: bool


@dataclass(frozen=True)
class StartOutcome:
    status: str  # FOUND, NOT_FOUND, LOOKUP_FAILED
    record: Optional[Any] = None
    message: str = ""


@dataclass(frozen=True)
class WeightOutcome:
    status: str  # SCALE_OK, MANUAL_ENTRY_NEEDED
    weight_lb: Optional[float] = None
    message: str = ""


@dataclass(frozen=True)
class PreviewOutcome:
    status: str  # READY, INVALID
    draft: Optional[PackingDraft] = None
    message: str = ""


@dataclass(frozen=True)
class ConfirmOutcome:
    status: str  # SAVED, REASON_REQUIRED, UNKNOWN_PACKAGING, SAVE_FAILED
    draft: PackingDraft
    saved_update: Optional[dict] = None
    message: str = ""
    # On SAVE_FAILED after an override, the packaging the employee chose and
    # their reason, so the UI can keep them and confirm again (UC-02 A4).
    # Both are None when no override was attempted.
    chosen_packaging: Optional[str] = None
    override_reason: Optional[str] = None


# ----------------------------------------------------------------- workflow

class PackingWorkflow:
    """Implements the PackingService interface for the station UI."""

    def __init__(self, scale: WeightSource, rules: Any, store: RecordStore):
        self._scale = scale
        self._rules = rules
        self._store = store

    # UC-01 steps (1)-(2), A1
    def start(self, order_number: str) -> StartOutcome:
        order_number = (order_number or "").strip()
        if not order_number:
            return StartOutcome(NOT_FOUND, message="Enter an order number.")
        try:
            record = self._store.find_by_order(order_number)
        except RecordStoreError as exc:
            return StartOutcome(LOOKUP_FAILED,
                                message=f"Could not read shipping records: {exc}")
        if record is None:
            return StartOutcome(NOT_FOUND,
                                message=f"No shipping record for order {order_number}.")
        return StartOutcome(FOUND, record=record)

    # UC-01 steps (3)-(4), A2 (FR-01, FR-02)
    def capture_weight(self) -> WeightOutcome:
        try:
            weight = self._scale.read_weight()
        except ScaleUnavailable as exc:
            return WeightOutcome(MANUAL_ENTRY_NEEDED,
                                 message=f"Scale unavailable ({exc.reason}). "
                                         "Enter the weight by hand.")
        return WeightOutcome(SCALE_OK, weight_lb=weight)

    # UC-01 steps (5)-(8), A3, A4, A5
    def preview(self, record: Any, measurements: Measurements) -> PreviewOutcome:
        for name, value in (("length", measurements.length_in),
                            ("width", measurements.width_in)):
            if not _positive_number(value):
                return PreviewOutcome(INVALID,
                                      message=f"The {name} must be a number above 0 inches.")

        # FR-16: an absent valuable flag means not valuable.
        valuable = bool(getattr(record, "valuable", False))
        try:
            result = self._rules.evaluate(
                measurements.weight_lb,
                measurements.thickness_in,
                valuable=valuable,
                weight_source=measurements.weight_source,
            )
        except (ValueError, TypeError) as exc:
            # FR-09 / CON-01 and invalid thickness: nothing is saved.
            return PreviewOutcome(INVALID, message=f"Invalid measurement: {exc}.")

        draft = PackingDraft(
            record_id=record.record_id,
            order_number=record.order_number,
            title=record.title,
            valuable=valuable,
            measurements=measurements,
            size_class=result["sizeClass"],
            recommended_packaging=result["recommendedType"],
            requires_inspection=result["requiresInspection"],
        )
        return PreviewOutcome(READY, draft=draft)

    # UC-01 steps (9)-(10), A7; UC-02 steps (3)-(6), A1, A2, A4
    def confirm(self, draft: PackingDraft, chosen_packaging: Optional[str] = None,
                override_reason: Optional[str] = None) -> ConfirmOutcome:
        packaging = draft.recommended_packaging
        reason = None

        # UC-02 A2: choosing the recommended type is not an override.
        if chosen_packaging is not None and chosen_packaging != draft.recommended_packaging:
            if chosen_packaging not in PACKAGING_TYPES:
                return ConfirmOutcome(UNKNOWN_PACKAGING, draft,
                                      message=f"Unknown packaging type: {chosen_packaging}.")
            reason = (override_reason or "").strip()
            if not reason:  # FR-12, UC-02 A1
                return ConfirmOutcome(REASON_REQUIRED, draft,
                                      message="A reason is required to override "
                                              "the recommendation.")
            packaging = chosen_packaging

        m = draft.measurements
        update = {  # FR-10
            "weight_lb": m.weight_lb,
            "length_in": m.length_in,
            "width_in": m.width_in,
            "thickness_in": m.thickness_in,
            "packaging_type": packaging,
            "inspection_status": (AWAITING_INSPECTION if draft.requires_inspection
                                  else NOT_REQUIRED),
            "override_reason": reason,
        }
        try:
            self._store.save_packing(draft.record_id, update)
        except RecordStoreError as exc:
            # UC-01 A7 / UC-02 A4: no success message, the draft is returned
            # so the UI can keep the entries on screen.
            return ConfirmOutcome(SAVE_FAILED, draft,
                                  message=f"The record was not saved: {exc}",
                                  chosen_packaging=packaging if reason else None,
                                  override_reason=reason)
        return ConfirmOutcome(SAVED, draft, saved_update=update,
                              message=f"Order {draft.order_number} processed.")


def _positive_number(value: Any) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and value > 0)
