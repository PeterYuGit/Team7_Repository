"""Inspection Workflow (application layer). Owner: Ahmet Keles.

Runs UC-03 Inspect Flagged Book (P2 sections 4.2 and 5.2.2) between the
station UI and the record store that main passes in (P2 section 6.3, ADR-01):

- ``list_awaiting()`` lists the books awaiting inspection with weight,
  dimensions and packaging type (FR-14; UC-03 steps 0 to 2, A1).
- ``select_book(record_id)`` shows one awaiting book (UC-03 steps 3 to 4).
- ``record_result(record_id, result, inspector)`` saves Pass or Fail
  (FR-13; UC-03 steps 5 to 6, A2, A3). Pass makes the book ready to ship.
  Fail keeps it blocked and marks it for repackaging (assumed, Q4). Either
  way the book leaves the awaiting list.

A flagged book is never ready to ship until Pass is recorded (FR-13).

Every method returns an outcome object instead of raising, the same way the
Packing Workflow does, so the UI can show a message and let the inspector
try again.

The store contract (``InspectionStore``) is provisional: the Record Gateway
does not provide these two calls yet, and there is no live shipping record
system to connect to (Q5).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional, Protocol

from src.packing_workflow import AWAITING_INSPECTION, NOT_REQUIRED, RecordStoreError

# What the inspector records (FR-13).
PASS = "Pass"
FAIL = "Fail"

# Inspection status after a result. The Packing Workflow sets the two
# earlier values, "Awaiting inspection" and "Not required".
PASSED = "Passed"
FAILED = "Failed"

# Shipping status set with the result (P2 section 5.1 ShippingRecord;
# UC-03 scenario step 8).
READY_TO_SHIP = "Ready to ship"
BLOCKED = "Blocked"

# Outcome status values the UI switches on.
LISTED = "listed"
NONE_AWAITING = "none_awaiting"
LIST_FAILED = "list_failed"
SELECTED = "selected"
NOT_AWAITING = "not_awaiting"
RESULT_SAVED = "result_saved"
INVALID_RESULT = "invalid_result"
INSPECTOR_REQUIRED = "inspector_required"
SAVE_FAILED = "save_failed"

# What FR-14 and UC-03 step (2) require on every listed book.
_BOOK_FIELDS = ("record_id", "order_number", "title", "weight_lb", "length_in",
                "width_in", "thickness_in", "packaging_type")


# ------------------------------------------------------------ record store

class InspectionStore(Protocol):
    """What the Inspection Workflow needs from the Record Gateway.

    ``list_awaiting`` returns one dict per record with the keys
    ``record_id``, ``order_number``, ``title``, ``weight_lb``, ``length_in``,
    ``width_in``, ``thickness_in``, ``packaging_type`` and
    ``inspection_status``. ``save_inspection`` writes the inspection result
    to one record. Both raise ``RecordStoreError`` on a definite failure.
    """

    def list_awaiting(self) -> list: ...

    def save_inspection(self, record_id: str, update: dict) -> None: ...


# ------------------------------------------------------------- data shapes

@dataclass(frozen=True)
class AwaitingBook:
    """One row of the inspector's list (FR-14). Pounds and inches (CON-02)."""

    record_id: str
    order_number: str
    title: str
    weight_lb: float
    length_in: float
    width_in: float
    thickness_in: float
    packaging_type: str


@dataclass(frozen=True)
class ListOutcome:
    status: str  # LISTED, NONE_AWAITING, LIST_FAILED
    books: tuple = ()
    count: int = 0
    message: str = ""


@dataclass(frozen=True)
class SelectOutcome:
    status: str  # SELECTED, NOT_AWAITING, LIST_FAILED
    book: Optional[AwaitingBook] = None
    message: str = ""


@dataclass(frozen=True)
class ResultOutcome:
    # RESULT_SAVED, INVALID_RESULT, INSPECTOR_REQUIRED, NOT_AWAITING,
    # SAVE_FAILED, LIST_FAILED
    status: str
    record_id: Any
    ready_to_ship: bool = False
    saved_update: Optional[dict] = None
    remaining: tuple = ()  # the updated awaiting list (scenario step 9)
    message: str = ""


def is_ready_to_ship(inspection_status: Any) -> bool:
    """FR-13: a flagged book is not ready to ship until Pass is recorded."""
    return inspection_status in (NOT_REQUIRED, PASSED)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


# ----------------------------------------------------------------- workflow

class InspectionWorkflow:
    """Implements the InspectionService interface for the station UI."""

    def __init__(self, store: InspectionStore,
                 clock: Callable[[], datetime] = _utc_now):
        self._store = store
        self._clock = clock

    # UC-03 steps (0)-(2), A1 (FR-14)
    def list_awaiting(self) -> ListOutcome:
        try:
            rows = self._store.list_awaiting()
        except RecordStoreError as exc:
            return ListOutcome(LIST_FAILED,
                               message=f"Could not read shipping records: {exc}")

        books = []
        for row in rows:
            # Checked here as well as in the store, so an unflagged book can
            # never appear on the inspector's list (FR-14).
            if row.get("inspection_status") != AWAITING_INSPECTION:
                continue
            missing = [name for name in _BOOK_FIELDS if row.get(name) is None]
            if missing:
                return ListOutcome(
                    LIST_FAILED,
                    message=f"Record {row.get('record_id', '?')} is missing "
                            f"{', '.join(missing)}.")
            books.append(AwaitingBook(**{name: row[name] for name in _BOOK_FIELDS}))

        if not books:
            return ListOutcome(NONE_AWAITING,
                               message="No books are awaiting inspection.")
        return ListOutcome(LISTED, books=tuple(books), count=len(books),
                           message=f"{len(books)} book(s) awaiting inspection.")

    # UC-03 steps (3)-(4)
    def select_book(self, record_id: Any) -> SelectOutcome:
        listed = self.list_awaiting()
        if listed.status == LIST_FAILED:
            return SelectOutcome(LIST_FAILED, message=listed.message)
        for book in listed.books:
            if book.record_id == record_id:
                return SelectOutcome(SELECTED, book=book,
                                     message="Record Pass or Fail for this book.")
        return SelectOutcome(NOT_AWAITING,
                             message="That book is not awaiting inspection.")

    # UC-03 steps (5)-(6), A2, A3 (FR-13)
    def record_result(self, record_id: Any, result: Any,
                      inspector: Any) -> ResultOutcome:
        normalized = result.strip().capitalize() if isinstance(result, str) else None
        if normalized not in (PASS, FAIL):
            return ResultOutcome(INVALID_RESULT, record_id,
                                 message="Record Pass or Fail.")

        # Scenario step 7 records who inspected the book.
        name = inspector.strip() if isinstance(inspector, str) else ""
        if not name:
            return ResultOutcome(INSPECTOR_REQUIRED, record_id,
                                 message="Enter the inspector's name.")

        listed = self.list_awaiting()
        if listed.status == LIST_FAILED:
            return ResultOutcome(LIST_FAILED, record_id, message=listed.message)
        if all(book.record_id != record_id for book in listed.books):
            # FR-13 covers flagged books only. This also stops a second
            # result being recorded for a book already inspected.
            return ResultOutcome(NOT_AWAITING, record_id, remaining=listed.books,
                                 message="That book is not awaiting inspection.")

        passed = normalized == PASS
        update = {
            "inspection_result": normalized,
            "inspector": name,
            "inspection_time": self._clock().isoformat(),
            "inspection_status": PASSED if passed else FAILED,
            "shipping_status": READY_TO_SHIP if passed else BLOCKED,
            "needs_repackaging": not passed,  # UC-03 A2 (assumed, Q4)
        }
        try:
            self._store.save_inspection(record_id, update)
        except RecordStoreError as exc:
            # UC-03 A3: no success message; the book stays on the list.
            return ResultOutcome(SAVE_FAILED, record_id, remaining=listed.books,
                                 message=f"The result was not saved: {exc}")

        after = self.list_awaiting()
        if after.status == LIST_FAILED:
            # The result is saved; only the refreshed list is unavailable.
            remaining = tuple(b for b in listed.books if b.record_id != record_id)
        else:
            remaining = after.books
        if passed:
            message = "Pass saved. The book is ready to ship."
        else:
            message = ("Fail saved. The book stays blocked and is marked "
                       "for repackaging.")
        return ResultOutcome(RESULT_SAVED, record_id, ready_to_ship=passed,
                             saved_update=update, remaining=remaining,
                             message=message)
