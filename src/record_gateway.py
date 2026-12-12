"""Record Gateway: finds and saves shipping records for BookPack.
Owner: Jasmine Tran

Implements the RecordStore contract described in docs/p3/packing-workflow.md.
There is no live shipping system to connect to (open question Q5), so this
version keeps synthetic records in memory. Nothing is saved between runs.

What the two public methods promise:
- find_by_order returns a ShippingRecord, or None if no order matches.
- 'valuable' is always returned as a real True/False (KD-02). A missing or
  None value means not valuable (FR-16). Text like "false" or "N" is
  translated here. Text we don't recognize raises RecordStoreError.
- save_packing checks the update before writing and raises RecordStoreError
  on any definite failure.

Inspection calls (added by Ahmet Keles for the Inspection Workflow, UC-03;
contract in docs/p3/inspection-workflow.md):
- list_awaiting returns the records whose status is "Awaiting inspection",
  with the fields FR-14 needs.
- save_inspection writes an inspection result to a record that is still
  awaiting inspection, and raises RecordStoreError otherwise.
- save_packing preserves unresolved inspection holds across repeated
  repacking, regardless of the new weight, until save_inspection
  records a Pass (KD-08). Shipment is blocked whenever the saved
  inspection status is "Awaiting inspection".

Record view (added by Ahmet Keles for FR-15, UC-04):
- view_by_order returns a read-only RecordView with the weight, packaging
  type and inspection status, or None if no order matches.

Not handled: timeouts or saves with an unknown result (KD-03).
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional

from src.inspection_workflow import (
    BLOCKED, FAIL, FAILED, PASS, PASSED, READY_TO_SHIP,
)
from src.packing_workflow import AWAITING_INSPECTION, RecordStoreError  # move to src/models.py when agreed

INSPECTION_STATUSES = ("Awaiting inspection", "Not required")
PACKAGING_TYPES = ("Cardboard mailer", "Padded mailer", "Reinforced box")
REQUIRED_UPDATE_KEYS = ("weight_lb", "length_in", "width_in", "thickness_in",
                        "packaging_type", "inspection_status", "override_reason")

# What list_awaiting returns for each record, besides record_id (FR-14).
AWAITING_FIELDS = ("order_number", "title", "weight_lb", "length_in", "width_in",
                   "thickness_in", "packaging_type", "inspection_status")
# What save_inspection requires (UC-03 scenario steps 7 and 8, A2).
REQUIRED_INSPECTION_KEYS = ("inspection_result", "inspector", "inspection_time",
                            "inspection_status", "shipping_status",
                            "needs_repackaging")
# The only two combinations an inspection result may be saved with.
_INSPECTION_OUTCOMES = {
    PASS: (PASSED, READY_TO_SHIP, False),
    FAIL: (FAILED, BLOCKED, True),
}

_TRUE_TEXT = {"true", "t", "yes", "y", "1"}
_FALSE_TEXT = {"false", "f", "no", "n", "0", ""}


@dataclass(frozen=True)
class ShippingRecord:
    record_id: str
    order_number: str
    title: str
    valuable: bool = False


@dataclass(frozen=True)
class RecordView:
    """Read-only view of a shipping record for UC-04 (FR-15).

    The last three fields are None until the book has been processed.
    """
    order_number: str
    title: str
    weight_lb: Optional[float] = None
    packaging_type: Optional[str] = None
    inspection_status: Optional[str] = None


def to_bool(value: Any) -> bool:
    """Translate an external 'valuable' value to a real bool (KD-02, FR-16)."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _TRUE_TEXT:
            return True
        if text in _FALSE_TEXT:
            return False
    raise RecordStoreError(f"Unrecognized valuable flag: {value!r}")


class RecordGateway:
    """RecordStore backed by a dict of external-format rows (synthetic data)."""

    def __init__(self, rows: Optional[Dict[str, dict]] = None):
        # record_id -> external-format row (valuable may be bool/text/absent)
        self._rows: Dict[str, dict] = {k: dict(v) for k, v in (rows or {}).items()}

    def _match_order(self, order_number: str):
        """(record_id, row) for the order, None if absent; raises on duplicates."""
        matches = [(rid, row) for rid, row in self._rows.items()
                   if row.get("order_number") == order_number]
        if not matches:
            return None
        if len(matches) > 1:
            raise RecordStoreError(f"More than one record for order {order_number}.")
        return matches[0]

    def find_by_order(self, order_number: str) -> Optional[ShippingRecord]:
        match = self._match_order(order_number)
        if match is None:
            return None
        rid, row = match
        try:
            return ShippingRecord(record_id=rid,
                                  order_number=row["order_number"],
                                  title=row["title"],
                                  valuable=to_bool(row.get("valuable")))
        except KeyError as exc:
            raise RecordStoreError(f"Record {rid} is missing field {exc}.") from exc

    def save_packing(self, record_id: str, update: dict) -> None:
        if record_id not in self._rows:
            raise RecordStoreError(f"No record {record_id} to update.")
        missing = [k for k in REQUIRED_UPDATE_KEYS if k not in update]
        if missing:
            raise RecordStoreError(f"Update is missing: {', '.join(missing)}.")
        if update["inspection_status"] not in INSPECTION_STATUSES:
            raise RecordStoreError(
                f"Invalid inspection_status {update['inspection_status']!r}.")
        if update["packaging_type"] not in PACKAGING_TYPES:
            raise RecordStoreError(
                f"Invalid packaging_type {update['packaging_type']!r}.")
        # Validate everything first, then write once, so a bad update changes nothing.
        changes = {k: update[k] for k in REQUIRED_UPDATE_KEYS}
        row = self._rows[record_id]
        # Preserve unresolved inspection holds across repeated repacking,
        # regardless of the new weight (FR-13; UC-03; KD-08).
        if (row.get("inspection_status") in (AWAITING_INSPECTION, FAILED)
                or row.get("shipping_status") == BLOCKED):
            # Repacking a held book sends it to inspection even at a lower weight.
            changes["inspection_status"] = AWAITING_INSPECTION
            changes["needs_repackaging"] = False
        if changes["inspection_status"] == AWAITING_INSPECTION:
            # A new inspection hold supersedes any previous shipping clearance.
            changes["shipping_status"] = BLOCKED
        row.update(changes)

    # ---------------------------------------------- inspection (UC-03)

    def list_awaiting(self) -> list:
        """Records awaiting inspection, one dict each with record_id (FR-14)."""
        awaiting = []
        for rid, row in self._rows.items():
            if row.get("inspection_status") != AWAITING_INSPECTION:
                continue
            missing = [k for k in AWAITING_FIELDS if row.get(k) is None]
            if missing:
                raise RecordStoreError(
                    f"Record {rid} is missing: {', '.join(missing)}.")
            entry = {"record_id": rid}
            entry.update({k: row[k] for k in AWAITING_FIELDS})
            awaiting.append(entry)
        return awaiting

    def save_inspection(self, record_id: str, update: dict) -> None:
        if record_id not in self._rows:
            raise RecordStoreError(f"No record {record_id} to update.")
        missing = [k for k in REQUIRED_INSPECTION_KEYS if k not in update]
        if missing:
            raise RecordStoreError(f"Update is missing: {', '.join(missing)}.")
        result = update["inspection_result"]
        if result not in _INSPECTION_OUTCOMES:
            raise RecordStoreError(f"Invalid inspection_result {result!r}.")
        given = (update["inspection_status"], update["shipping_status"],
                 update["needs_repackaging"])
        if given != _INSPECTION_OUTCOMES[result]:
            raise RecordStoreError(
                f"A {result} result cannot be saved with {given!r}.")
        for key in ("inspector", "inspection_time"):
            if not isinstance(update[key], str) or not update[key].strip():
                raise RecordStoreError(f"Update needs a non-empty {key}.")
        # A result is saved only while the book is still awaiting inspection
        # (FR-13). This also refuses a second result for the same book.
        current = self._rows[record_id].get("inspection_status")
        if current != AWAITING_INSPECTION:
            raise RecordStoreError(
                f"Record {record_id} is not awaiting inspection.")
        # Validate everything first, then write once, as save_packing does.
        self._rows[record_id].update({k: update[k] for k in REQUIRED_INSPECTION_KEYS})

    # ------------------------------------------- record view (UC-04, FR-15)

    def view_by_order(self, order_number: str) -> Optional[RecordView]:
        """Read-only view of a record; changes nothing in the store."""
        match = self._match_order(order_number)
        if match is None:
            return None
        rid, row = match
        try:
            return RecordView(order_number=row["order_number"],
                              title=row["title"],
                              weight_lb=row.get("weight_lb"),
                              packaging_type=row.get("packaging_type"),
                              inspection_status=row.get("inspection_status"))
        except KeyError as exc:
            raise RecordStoreError(f"Record {rid} is missing field {exc}.") from exc

    def get_saved(self, record_id: str) -> dict:
        """Test/demo helper: the stored row, as the Inspection side would see it."""
        return dict(self._rows[record_id])
