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

Not handled: timeouts or saves with an unknown result (KD-03).
"""
from dataclasses import dataclass
from typing import Any, Dict, Optional

from src.packing_workflow import RecordStoreError  # move to src/models.py when agreed

INSPECTION_STATUSES = ("Awaiting inspection", "Not required")
PACKAGING_TYPES = ("Cardboard mailer", "Padded mailer", "Reinforced box")
REQUIRED_UPDATE_KEYS = ("weight_lb", "length_in", "width_in", "thickness_in",
                        "packaging_type", "inspection_status", "override_reason")

_TRUE_TEXT = {"true", "t", "yes", "y", "1"}
_FALSE_TEXT = {"false", "f", "no", "n", "0", ""}


@dataclass(frozen=True)
class ShippingRecord:
    record_id: str
    order_number: str
    title: str
    valuable: bool = False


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

    def find_by_order(self, order_number: str) -> Optional[ShippingRecord]:
        matches = [(rid, row) for rid, row in self._rows.items()
                   if row.get("order_number") == order_number]
        if not matches:
            return None
        if len(matches) > 1:
            raise RecordStoreError(f"More than one record for order {order_number}.")
        rid, row = matches[0]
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
        self._rows[record_id].update({k: update[k] for k in REQUIRED_UPDATE_KEYS})

    def get_saved(self, record_id: str) -> dict:
        """Test/demo helper: the stored row, as the Inspection side would see it."""
        return dict(self._rows[record_id])