"""Inspection Workflow tests, T-IW-01 to T-IW-18. Owner: Ahmet Keles.

Every expected result comes from the P2 baseline, named beside each test:
FR-13 and FR-14 (docs/p2/section-3-requirements.md), the UC-03 steps and
alternate flows (docs/p2/uc-03-inspect-flagged-book.md, section 4.2), the
UC-03 scenario table (section 5.2.2) and the domain model (section 5.1).

The store is a fake with a write log, because the shipping record system
interface is still unknown (Q5).
"""

import unittest
from datetime import datetime, timezone

from src.inspection_workflow import (
    INSPECTOR_REQUIRED, INVALID_RESULT, LIST_FAILED, LISTED, NONE_AWAITING,
    NOT_AWAITING, RESULT_SAVED, SAVE_FAILED, SELECTED,
    InspectionWorkflow, is_ready_to_ship,
)
from src.packing_workflow import RecordStoreError

FIXED_TIME = datetime(2026, 12, 10, 15, 30, tzinfo=timezone.utc)


def fixed_clock():
    return FIXED_TIME


def rows():
    """FR-14 acceptance fixture: two flagged books and one unflagged book."""
    return {
        "r1": {"order_number": "A1", "title": "Atlas", "weight_lb": 6.0,
               "length_in": 12.0, "width_in": 9.0, "thickness_in": 2.5,
               "packaging_type": "Reinforced box",
               "inspection_status": "Awaiting inspection"},
        "r2": {"order_number": "A2", "title": "Dictionary", "weight_lb": 5.5,
               "length_in": 10.0, "width_in": 7.0, "thickness_in": 3.0,
               "packaging_type": "Reinforced box",
               "inspection_status": "Awaiting inspection"},
        "r3": {"order_number": "A3", "title": "Novel", "weight_lb": 0.8,
               "length_in": 8.0, "width_in": 5.0, "thickness_in": 0.9,
               "packaging_type": "Cardboard mailer",
               "inspection_status": "Not required"},
    }


class FakeStore:
    """In-memory InspectionStore with a write log and failure switches."""

    def __init__(self, data=None):
        self.rows = {k: dict(v) for k, v in (data if data is not None else rows()).items()}
        self.writes = []          # (record_id, update) for every successful save
        self.fail_list = False    # list_awaiting raises RecordStoreError
        self.fail_save = False    # save_inspection raises RecordStoreError
        self.leak_unflagged = False  # list_awaiting wrongly returns every row

    def list_awaiting(self):
        if self.fail_list:
            raise RecordStoreError("shipping records unreachable")
        return [dict(row, record_id=rid) for rid, row in self.rows.items()
                if self.leak_unflagged
                or row.get("inspection_status") == "Awaiting inspection"]

    def save_inspection(self, record_id, update):
        if self.fail_save:
            raise RecordStoreError("write refused")
        self.rows[record_id].update(update)
        self.writes.append((record_id, dict(update)))


def workflow(store=None):
    store = store if store is not None else FakeStore()
    return InspectionWorkflow(store, clock=fixed_clock), store


class ListAwaitingTests(unittest.TestCase):

    def test_iw01_lists_exactly_the_flagged_books(self):
        # Oracle: FR-14 acceptance criterion (two flagged, one unflagged).
        wf, _ = workflow()
        out = wf.list_awaiting()
        self.assertEqual(out.status, LISTED)
        self.assertEqual(sorted(b.order_number for b in out.books), ["A1", "A2"])

    def test_iw01_unflagged_book_never_listed_even_if_store_returns_it(self):
        # Oracle: FR-14, "exactly the two flagged books".
        wf, store = workflow()
        store.leak_unflagged = True
        out = wf.list_awaiting()
        self.assertEqual(sorted(b.order_number for b in out.books), ["A1", "A2"])
        self.assertEqual(out.count, 2)

    def test_iw02_each_book_has_weight_dimensions_and_packaging(self):
        # Oracle: FR-14; UC-03 step (2) lists order number, title, weight,
        # length, width, thickness and packaging type.
        wf, _ = workflow()
        book = {b.record_id: b for b in wf.list_awaiting().books}["r1"]
        self.assertEqual(
            (book.order_number, book.title, book.weight_lb, book.length_in,
             book.width_in, book.thickness_in, book.packaging_type),
            ("A1", "Atlas", 6.0, 12.0, 9.0, 2.5, "Reinforced box"))

    def test_iw03_count_of_books_awaiting(self):
        # Oracle: UC-03 step (0), "shows how many books are awaiting inspection".
        wf, _ = workflow()
        self.assertEqual(wf.list_awaiting().count, 2)

    def test_iw04_no_books_awaiting(self):
        # Oracle: UC-03 A1, "the system says no books are awaiting inspection".
        only_unflagged = {"r3": rows()["r3"]}
        wf, _ = workflow(FakeStore(only_unflagged))
        out = wf.list_awaiting()
        self.assertEqual(out.status, NONE_AWAITING)
        self.assertEqual(out.books, ())
        self.assertEqual(out.count, 0)
        self.assertTrue(out.message)

    def test_iw05_list_failure_is_not_reported_as_empty(self):
        # Oracle: UC-03 A1 applies only when no book is awaiting; a failed
        # read must not tell the inspector there is nothing to inspect.
        wf, store = workflow()
        store.fail_list = True
        out = wf.list_awaiting()
        self.assertEqual(out.status, LIST_FAILED)
        self.assertEqual(out.books, ())
        self.assertTrue(out.message)

    def test_iw06_awaiting_record_missing_weight(self):
        # Oracle: FR-14 requires weight on every listed book, so a record
        # without one cannot be shown as a complete entry.
        data = rows()
        del data["r2"]["weight_lb"]
        wf, _ = workflow(FakeStore(data))
        out = wf.list_awaiting()
        self.assertEqual(out.status, LIST_FAILED)
        self.assertIn("r2", out.message)


class SelectBookTests(unittest.TestCase):

    def test_iw06a_select_an_awaiting_book_shows_its_details(self):
        # Oracle: UC-03 steps (3)-(4), "shows that book's details".
        wf, _ = workflow()
        out = wf.select_book("r2")
        self.assertEqual(out.status, SELECTED)
        self.assertEqual((out.book.order_number, out.book.weight_lb,
                          out.book.packaging_type),
                         ("A2", 5.5, "Reinforced box"))

    def test_iw06b_select_unflagged_or_unknown_book(self):
        # Oracle: FR-13, Pass or Fail is recorded "for a flagged book".
        wf, _ = workflow()
        for record_id in ("r3", "nope", "", None):
            with self.subTest(record_id=record_id):
                out = wf.select_book(record_id)
                self.assertEqual(out.status, NOT_AWAITING)
                self.assertIsNone(out.book)

    def test_iw06b_select_when_list_fails(self):
        # Oracle: same as T-IW-05; a failed read is reported as a failure.
        wf, store = workflow()
        store.fail_list = True
        self.assertEqual(wf.select_book("r1").status, LIST_FAILED)


class RecordResultTests(unittest.TestCase):

    def test_iw07_pass_saves_result_and_marks_ready_to_ship(self):
        # Oracle: FR-13; UC-03 step (6) "saves Pass, marks the book ready to
        # ship"; scenario step 8 "sets the record to ready to ship".
        wf, store = workflow()
        out = wf.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, RESULT_SAVED)
        self.assertTrue(out.ready_to_ship)
        self.assertEqual(len(store.writes), 1)
        record_id, saved = store.writes[0]
        self.assertEqual(record_id, "r1")
        self.assertEqual(saved["inspection_result"], "Pass")
        self.assertEqual(saved["inspection_status"], "Passed")
        self.assertEqual(saved["shipping_status"], "Ready to ship")
        self.assertIs(saved["needs_repackaging"], False)
        self.assertEqual(out.saved_update, saved)
        self.assertTrue(out.message)

    def test_iw08_flagged_book_is_not_ready_until_pass(self):
        # Oracle: FR-13 acceptance criterion, "a flagged book cannot be
        # marked ready to ship until Pass is recorded".
        self.assertFalse(is_ready_to_ship("Awaiting inspection"))
        self.assertFalse(is_ready_to_ship("Failed"))
        self.assertTrue(is_ready_to_ship("Passed"))
        # UC-01 postcondition (P1): an unflagged book is ready to ship.
        self.assertTrue(is_ready_to_ship("Not required"))
        self.assertFalse(is_ready_to_ship(None))
        self.assertFalse(is_ready_to_ship("anything else"))

    def test_iw09_passed_book_leaves_the_list(self):
        # Oracle: UC-03 step (6) "removes it from the list"; scenario
        # step 9 "confirms the result and shows the updated list".
        wf, _ = workflow()
        out = wf.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual([b.record_id for b in out.remaining], ["r2"])
        self.assertEqual([b.record_id for b in wf.list_awaiting().books], ["r2"])

    def test_iw10_fail_keeps_the_book_blocked(self):
        # Oracle: UC-03 A2 "saves Fail, keeps the book blocked and marks it
        # for repackaging" (repackaging is an assumption under Q4).
        wf, store = workflow()
        out = wf.record_result("r2", "Fail", "R. Inspector")
        self.assertEqual(out.status, RESULT_SAVED)
        self.assertFalse(out.ready_to_ship)
        self.assertEqual(len(store.writes), 1)
        saved = store.writes[0][1]
        self.assertEqual(saved["inspection_result"], "Fail")
        self.assertEqual(saved["inspection_status"], "Failed")
        self.assertEqual(saved["shipping_status"], "Blocked")
        self.assertIs(saved["needs_repackaging"], True)

    def test_iw11_failed_book_leaves_the_list(self):
        # Oracle: UC-03 postcondition, "the book leaves the awaiting list"
        # for a failed book as well as a passed one.
        wf, _ = workflow()
        out = wf.record_result("r2", "Fail", "R. Inspector")
        self.assertEqual([b.record_id for b in out.remaining], ["r1"])

    def test_iw12_failed_save_changes_nothing(self):
        # Oracle: UC-03 A3, "the system says the result was not saved; the
        # book stays on the list".
        wf, store = workflow()
        before = dict(store.rows["r1"])
        store.fail_save = True
        out = wf.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, SAVE_FAILED)
        self.assertFalse(out.ready_to_ship)
        self.assertIsNone(out.saved_update)
        self.assertIn("not saved", out.message)
        self.assertEqual(store.writes, [])
        self.assertEqual(store.rows["r1"], before)
        self.assertEqual(sorted(b.record_id for b in out.remaining), ["r1", "r2"])

    def test_iw13_retry_after_a_failed_save(self):
        # Oracle: UC-03 A3 "rejoins (5)": the inspector records the result again.
        wf, store = workflow()
        store.fail_save = True
        wf.record_result("r1", "Pass", "R. Inspector")
        store.fail_save = False
        out = wf.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, RESULT_SAVED)
        self.assertEqual(len(store.writes), 1)

    def test_iw14_only_pass_or_fail_is_accepted(self):
        # Oracle: FR-13, "record Pass or Fail".
        wf, store = workflow()
        for result in ("Maybe", "", "   ", None, "Passed", 1, True):
            with self.subTest(result=result):
                out = wf.record_result("r1", result, "R. Inspector")
                self.assertEqual(out.status, INVALID_RESULT)
                self.assertFalse(out.ready_to_ship)
        self.assertEqual(store.writes, [])

    def test_iw15_pass_and_fail_ignore_case_and_spaces(self):
        # Oracle: FR-13; the saved value is exactly "Pass" or "Fail".
        wf, store = workflow()
        self.assertEqual(wf.record_result("r1", " pass ", "R. Inspector").status,
                         RESULT_SAVED)
        self.assertEqual(wf.record_result("r2", "FAIL", "R. Inspector").status,
                         RESULT_SAVED)
        self.assertEqual([w[1]["inspection_result"] for w in store.writes],
                         ["Pass", "Fail"])

    def test_iw16_result_refused_for_a_book_not_awaiting(self):
        # Oracle: FR-13, Pass or Fail is recorded "for a flagged book";
        # UC-03 postcondition: an inspected book has left the list.
        wf, store = workflow()
        for record_id in ("r3", "nope"):
            with self.subTest(record_id=record_id):
                out = wf.record_result(record_id, "Pass", "R. Inspector")
                self.assertEqual(out.status, NOT_AWAITING)
                self.assertFalse(out.ready_to_ship)
        self.assertEqual(store.writes, [])

    def test_iw16_second_result_for_the_same_book_is_refused(self):
        # Oracle: UC-03 postcondition; a failed book "stays blocked", so a
        # later Pass on the same record must not release it.
        wf, store = workflow()
        wf.record_result("r1", "Fail", "R. Inspector")
        out = wf.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, NOT_AWAITING)
        self.assertEqual(len(store.writes), 1)
        self.assertEqual(store.rows["r1"]["shipping_status"], "Blocked")

    def test_iw17_inspector_name_is_required(self):
        # Oracle: UC-03 scenario step 7, "records the result, inspector and time".
        wf, store = workflow()
        for inspector in ("", "   ", None):
            with self.subTest(inspector=inspector):
                out = wf.record_result("r1", "Pass", inspector)
                self.assertEqual(out.status, INSPECTOR_REQUIRED)
        self.assertEqual(store.writes, [])

    def test_iw18_inspector_and_time_are_saved(self):
        # Oracle: UC-03 scenario step 7; domain model 5.1 Inspection
        # (result, inspector, inspectionTime).
        wf, store = workflow()
        wf.record_result("r1", "Pass", "  R. Inspector ")
        saved = store.writes[0][1]
        self.assertEqual(saved["inspector"], "R. Inspector")
        self.assertEqual(saved["inspection_time"], "2026-12-10T15:30:00+00:00")

    def test_iw18_list_failure_while_recording(self):
        # Oracle: same as T-IW-05; no result is written on a failed read.
        wf, store = workflow()
        store.fail_list = True
        out = wf.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, LIST_FAILED)
        self.assertEqual(store.writes, [])


if __name__ == "__main__":
    unittest.main()
