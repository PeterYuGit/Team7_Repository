"""Record Gateway inspection calls and record view, T-GI-01 to T-GI-19.

Owner: Ahmet Keles.

These run the real chain end to end over synthetic records: the Packing
Workflow (with the real Classification Rules) saves a book through the Record
Gateway, and the Inspection Workflow lists it and records Pass or Fail through
the same gateway. They cover integration cases IT-08, IT-09, IT-10 and IT-11
from docs/p3/integration-test-plan.md.

Oracles: FR-13, FR-14 and FR-15 (docs/p2/section-3-requirements.md), UC-03 and its
alternate flows (docs/p2/uc-03-inspect-flagged-book.md), and the store
contract in docs/p3/inspection-workflow.md.
"""

import unittest
from datetime import datetime, timezone

from src.classification_rules import ClassificationRules
from src.inspection_workflow import (
    LIST_FAILED, NONE_AWAITING, NOT_AWAITING, RESULT_SAVED, SAVE_FAILED,
    InspectionWorkflow, is_ready_to_ship,
)
from src.packing_workflow import Measurements, PackingWorkflow, RecordStoreError
from src.record_gateway import RecordGateway, RecordView
from src.scale_reader import ScaleReader, SimulatedScale

FIXED_TIME = datetime(2026, 12, 10, 15, 30, tzinfo=timezone.utc)


def rows():
    return {"r1": {"order_number": "A1", "title": "Atlas"},
            "r2": {"order_number": "A2", "title": "Dictionary"},
            "r3": {"order_number": "A3", "title": "Novel"}}


def station():
    """One gateway shared by both workflows, as main would wire it (ADR-01)."""
    gateway = RecordGateway(rows())
    packing = PackingWorkflow(ScaleReader(SimulatedScale(2.0)),
                              ClassificationRules(), gateway)
    inspection = InspectionWorkflow(gateway, clock=lambda: FIXED_TIME)
    return gateway, packing, inspection


def pack(packing, order_number, weight_lb, length=12.0, width=9.0, thickness=2.5):
    """UC-01 with a manually entered weight; returns the confirm outcome."""
    record = packing.start(order_number).record
    draft = packing.preview(
        record, Measurements(weight_lb, length, width, thickness, "manual")).draft
    return packing.confirm(draft)


def inspection_update(**changes):
    update = {"inspection_result": "Pass", "inspector": "R. Inspector",
              "inspection_time": "2026-12-10T15:30:00+00:00",
              "inspection_status": "Passed", "shipping_status": "Ready to ship",
              "needs_repackaging": False}
    update.update(changes)
    return update


class AwaitingListThroughGatewayTests(unittest.TestCase):

    def test_gi01_exactly_the_flagged_books_are_listed(self):
        # Oracle: FR-14 acceptance criterion, two flagged books and one
        # unflagged; FR-08 (over 5.0 lb is flagged). IT-10.
        _, packing, inspection = station()
        pack(packing, "A1", 6.0)
        pack(packing, "A2", 5.5, length=10.0, width=7.0, thickness=3.0)
        pack(packing, "A3", 0.8, length=8.0, width=5.0, thickness=0.9)
        out = inspection.list_awaiting()
        self.assertEqual(sorted(b.order_number for b in out.books), ["A1", "A2"])
        self.assertEqual(out.count, 2)

    def test_gi02_listed_book_carries_what_packing_saved(self):
        # Oracle: FR-14 (weight, dimensions, packaging type); FR-10 (the
        # values saved at packing); FR-07 (over 3.0 lb gets a reinforced box).
        _, packing, inspection = station()
        pack(packing, "A2", 5.5, length=10.0, width=7.0, thickness=3.0)
        book = inspection.list_awaiting().books[0]
        self.assertEqual(
            (book.record_id, book.order_number, book.title, book.weight_lb,
             book.length_in, book.width_in, book.thickness_in, book.packaging_type),
            ("r2", "A2", "Dictionary", 5.5, 10.0, 7.0, 3.0, "Reinforced box"))

    def test_gi03_nothing_packed_means_nothing_awaiting(self):
        # Oracle: UC-03 A1. A record that was never packed is not awaiting.
        _, _, inspection = station()
        self.assertEqual(inspection.list_awaiting().status, NONE_AWAITING)

    def test_gi04_awaiting_record_with_a_missing_field_is_a_read_failure(self):
        # Oracle: contract in docs/p3/inspection-workflow.md, list_awaiting
        # raises RecordStoreError when a record cannot be read in full; FR-14.
        broken = {"r1": {"order_number": "A1", "title": "Atlas",
                         "inspection_status": "Awaiting inspection"}}
        gateway = RecordGateway(broken)
        with self.assertRaises(RecordStoreError):
            gateway.list_awaiting()
        self.assertEqual(InspectionWorkflow(gateway).list_awaiting().status, LIST_FAILED)


class InspectionResultThroughGatewayTests(unittest.TestCase):

    def test_gi05_flagged_book_is_held_until_pass(self):
        # Oracle: FR-13 acceptance criterion, "a flagged book cannot be marked
        # ready to ship until Pass is recorded"; UC-03 step (6). IT-08.
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        self.assertEqual(gateway.get_saved("r1")["inspection_status"],
                         "Awaiting inspection")
        self.assertFalse(is_ready_to_ship(gateway.get_saved("r1")["inspection_status"]))

        out = inspection.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, RESULT_SAVED)
        self.assertTrue(out.ready_to_ship)
        saved = gateway.get_saved("r1")
        self.assertEqual(saved["inspection_status"], "Passed")
        self.assertEqual(saved["shipping_status"], "Ready to ship")
        self.assertTrue(is_ready_to_ship(saved["inspection_status"]))
        self.assertEqual(out.remaining, ())

    def test_gi06_pass_keeps_the_packing_values_and_adds_the_inspection(self):
        # Oracle: FR-10 (packing values stay in the record); UC-03 scenario
        # step 7 (result, inspector and time recorded).
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Pass", "R. Inspector")
        saved = gateway.get_saved("r1")
        self.assertEqual((saved["weight_lb"], saved["packaging_type"]),
                         (6.0, "Reinforced box"))
        self.assertEqual((saved["inspection_result"], saved["inspector"],
                          saved["inspection_time"]),
                         ("Pass", "R. Inspector", "2026-12-10T15:30:00+00:00"))

    def test_gi07_fail_keeps_the_hold(self):
        # Oracle: UC-03 A2, "saves Fail, keeps the book blocked and marks it
        # for repackaging" (assumed, Q4); postcondition: leaves the list. IT-09.
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        out = inspection.record_result("r1", "Fail", "R. Inspector")
        self.assertEqual(out.status, RESULT_SAVED)
        self.assertFalse(out.ready_to_ship)
        saved = gateway.get_saved("r1")
        self.assertEqual(saved["inspection_status"], "Failed")
        self.assertEqual(saved["shipping_status"], "Blocked")
        self.assertIs(saved["needs_repackaging"], True)
        self.assertFalse(is_ready_to_ship(saved["inspection_status"]))
        self.assertEqual(inspection.list_awaiting().status, NONE_AWAITING)

    def test_gi08_second_result_for_the_same_book_is_refused(self):
        # Oracle: UC-03 postcondition, a failed book "stays blocked".
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Fail", "R. Inspector")
        out = inspection.record_result("r1", "Pass", "R. Inspector")
        self.assertEqual(out.status, NOT_AWAITING)
        self.assertEqual(gateway.get_saved("r1")["shipping_status"], "Blocked")


class SaveInspectionContractTests(unittest.TestCase):

    def packed(self):
        gateway, packing, _ = station()
        pack(packing, "A1", 6.0)
        return gateway

    def test_gi09_unknown_record_raises(self):
        # Oracle: contract, save_inspection raises when the record does not exist.
        with self.assertRaises(RecordStoreError):
            self.packed().save_inspection("nope", inspection_update())

    def test_gi10_incomplete_or_invalid_update_writes_nothing(self):
        # Oracle: contract, "write the update, all of it or none of it";
        # FR-13 (Pass or Fail only); UC-03 step (6) and A2 (Pass goes with
        # ready to ship, Fail with blocked).
        bad_updates = []
        missing = inspection_update(); del missing["inspector"]
        bad_updates.append(missing)
        bad_updates.append(inspection_update(inspection_result="Maybe"))
        bad_updates.append(inspection_update(inspector="   "))
        bad_updates.append(inspection_update(inspection_time=""))
        bad_updates.append(inspection_update(inspection_result="Fail"))  # Fail but ready to ship
        bad_updates.append(inspection_update(shipping_status="Blocked"))  # Pass but blocked
        bad_updates.append(inspection_update(needs_repackaging=True))     # Pass but repackage
        for update in bad_updates:
            with self.subTest(update=update):
                gateway = self.packed()
                before = gateway.get_saved("r1")
                with self.assertRaises(RecordStoreError):
                    gateway.save_inspection("r1", update)
                self.assertEqual(gateway.get_saved("r1"), before)

    def test_gi11_result_is_saved_only_while_the_book_is_awaiting(self):
        # Oracle: FR-13 (a result is recorded for a flagged book); UC-03
        # postcondition. Refusing here closes the gap between the workflow's
        # check and its save when two inspectors act on one book (KD-07).
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        pack(packing, "A3", 0.8, thickness=0.9)
        gateway.save_inspection("r1", inspection_update())
        after_first = gateway.get_saved("r1")
        second = inspection_update(inspection_result="Fail", inspection_status="Failed",
                                   shipping_status="Blocked", needs_repackaging=True)
        with self.assertRaises(RecordStoreError):
            gateway.save_inspection("r1", second)          # already inspected
        self.assertEqual(gateway.get_saved("r1"), after_first)
        with self.assertRaises(RecordStoreError):
            gateway.save_inspection("r3", inspection_update())  # never flagged
        with self.assertRaises(RecordStoreError):
            gateway.save_inspection("r2", inspection_update())  # never packed

    def test_gi12_packing_cannot_write_an_inspection_result(self):
        # Oracle: FR-13, only an inspector's Pass releases a flagged book; the
        # packing save accepts "Awaiting inspection" and "Not required" only.
        gateway = self.packed()
        update = {"weight_lb": 6.0, "length_in": 12.0, "width_in": 9.0,
                  "thickness_in": 2.5, "packaging_type": "Reinforced box",
                  "inspection_status": "Passed", "override_reason": None}
        with self.assertRaises(RecordStoreError):
            gateway.save_packing("r1", update)
        self.assertEqual(gateway.get_saved("r1")["inspection_status"],
                         "Awaiting inspection")

    def test_gi12_workflow_reports_a_refused_save(self):
        # Oracle: UC-03 A3, the system says the result was not saved. Here the
        # gateway refuses because another inspector got there first.
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)

        class RacingGateway:
            """Lets the list call through, then another inspector saves first."""
            def list_awaiting(self_inner):
                return gateway.list_awaiting()
            def save_inspection(self_inner, record_id, update):
                if gateway.get_saved(record_id)["inspection_status"] == "Awaiting inspection" \
                        and not getattr(self_inner, "raced", False):
                    self_inner.raced = True
                    gateway.save_inspection(record_id, inspection_update(
                        inspection_result="Fail", inspection_status="Failed",
                        shipping_status="Blocked", needs_repackaging=True))
                gateway.save_inspection(record_id, update)

        out = InspectionWorkflow(RacingGateway(), clock=lambda: FIXED_TIME) \
            .record_result("r1", "Pass", "Second Inspector")
        self.assertEqual(out.status, SAVE_FAILED)
        self.assertFalse(out.ready_to_ship)
        self.assertEqual(gateway.get_saved("r1")["shipping_status"], "Blocked")


class RecordViewTests(unittest.TestCase):

    def test_gi13_processed_book_shows_weight_packaging_and_status(self):
        # Oracle: FR-15 acceptance criterion, "after a book is processed,
        # opening its record shows weight, packaging type, and inspection
        # status"; Table 3.1 and FR-05 (0.8 lb, 0.9 in is Small, cardboard
        # mailer); FR-08 (not over 5.0 lb, so not flagged). IT-11.
        gateway, packing, _ = station()
        pack(packing, "A3", 0.8, length=8.0, width=5.0, thickness=0.9)
        view = gateway.view_by_order("A3")
        self.assertIsInstance(view, RecordView)
        self.assertEqual(
            (view.order_number, view.title, view.weight_lb, view.packaging_type,
             view.inspection_status),
            ("A3", "Novel", 0.8, "Cardboard mailer", "Not required"))

    def test_gi14_view_follows_the_inspection_status(self):
        # Oracle: FR-15 (inspection status shown); FR-13 and UC-03 step (6).
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        self.assertEqual(gateway.view_by_order("A1").inspection_status,
                         "Awaiting inspection")
        inspection.record_result("r1", "Pass", "R. Inspector")
        view = gateway.view_by_order("A1")
        self.assertEqual((view.weight_lb, view.packaging_type, view.inspection_status),
                         (6.0, "Reinforced box", "Passed"))

    def test_gi15_unknown_order_and_unprocessed_record(self):
        # Oracle: interface-proposal.md RecordQuery, a record view "including
        # weight, packaging type, and inspection status when recorded"; a
        # missing record is reported as missing, not as an error.
        gateway, _, _ = station()
        self.assertIsNone(gateway.view_by_order("ZZ"))
        view = gateway.view_by_order("A2")
        self.assertEqual((view.order_number, view.title), ("A2", "Dictionary"))
        self.assertEqual((view.weight_lb, view.packaging_type, view.inspection_status),
                         (None, None, None))

    def test_gi16_view_is_read_only(self):
        # Oracle: P2 6.3, RecordQuery is the read-only interface for UC-04.
        gateway, packing, _ = station()
        pack(packing, "A1", 6.0)
        before = gateway.get_saved("r1")
        view = gateway.view_by_order("A1")
        with self.assertRaises(Exception):
            view.inspection_status = "Passed"   # frozen: cannot be edited
        self.assertEqual(gateway.get_saved("r1"), before)

    def test_gi16_duplicate_order_number_is_an_error(self):
        # Oracle: same rule as find_by_order in docs/p3/record-gateway.md.
        duplicated = rows()
        duplicated["r9"] = {"order_number": "A1", "title": "Copy"}
        with self.assertRaises(RecordStoreError):
            RecordGateway(duplicated).view_by_order("A1")


class RepackAfterFailedInspectionTests(unittest.TestCase):
    """Regression tests for report KD-08 (found in the PR #27 review)."""

    def test_gi17_failed_book_repacked_lighter_still_needs_a_pass(self):
        # Oracle: FR-13 acceptance criterion, "a flagged book cannot be marked
        # ready to ship until Pass is recorded"; UC-03 postcondition, "a failed
        # book stays blocked"; Q4 assumption, a failed book is returned for
        # repackaging through UC-01.
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Fail", "R. Inspector")

        pack(packing, "A1", 4.0)      # repacked at 5.0 lb or under
        saved = gateway.get_saved("r1")
        self.assertEqual(saved["weight_lb"], 4.0)
        self.assertEqual(saved["inspection_status"], "Awaiting inspection")
        self.assertEqual(saved["shipping_status"], "Blocked")
        self.assertIs(saved["needs_repackaging"], False)
        self.assertFalse(is_ready_to_ship(saved["inspection_status"]))
        self.assertEqual([b.record_id for b in inspection.list_awaiting().books], ["r1"])
        self.assertEqual(gateway.view_by_order("A1").inspection_status,
                         "Awaiting inspection")

    def test_gi18_repacked_book_is_released_by_a_new_pass(self):
        # Oracle: FR-13; UC-03 step (6), Pass marks the book ready to ship.
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Fail", "First Inspector")
        pack(packing, "A1", 4.0)
        out = inspection.record_result("r1", "Pass", "Second Inspector")
        self.assertEqual(out.status, RESULT_SAVED)
        self.assertTrue(out.ready_to_ship)
        saved = gateway.get_saved("r1")
        self.assertEqual((saved["inspection_status"], saved["shipping_status"],
                          saved["inspection_result"], saved["inspector"]),
                         ("Passed", "Ready to ship", "Pass", "Second Inspector"))

    def test_gi18_repacked_book_that_fails_again_stays_blocked(self):
        # Oracle: UC-03 A2 and postcondition.
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Fail", "R. Inspector")
        pack(packing, "A1", 4.0)
        inspection.record_result("r1", "Fail", "R. Inspector")
        saved = gateway.get_saved("r1")
        self.assertEqual((saved["inspection_status"], saved["shipping_status"]),
                         ("Failed", "Blocked"))
        self.assertIs(saved["needs_repackaging"], True)

    def test_gi18_hold_survives_repeated_repacking(self):
        # Oracle: FR-13, the hold lasts "until Pass is recorded"; UC-03
        # postcondition. Packing the book a second or third time at 5.0 lb or
        # under must not clear a hold that only a Pass may clear (requested in
        # the PR #27 review).
        gateway, packing, inspection = station()
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Fail", "R. Inspector")
        for weight in (4.0, 4.0, 3.5):
            pack(packing, "A1", weight)
            saved = gateway.get_saved("r1")
            with self.subTest(weight=weight):
                self.assertEqual(saved["inspection_status"], "Awaiting inspection")
                self.assertEqual(saved["shipping_status"], "Blocked")
                self.assertFalse(is_ready_to_ship(saved["inspection_status"]))
        self.assertEqual([b.record_id for b in inspection.list_awaiting().books], ["r1"])
        self.assertEqual(inspection.list_awaiting().books[0].weight_lb, 3.5)

        out = inspection.record_result("r1", "Pass", "R. Inspector")
        self.assertTrue(out.ready_to_ship)
        pack(packing, "A1", 4.0)      # after the Pass the hold is gone
        self.assertEqual(gateway.get_saved("r1")["inspection_status"], "Not required")

    def test_gi19_only_unresolved_holds_survive_lighter_repacking(self):
        # FR-08 governs new flags. FR-13 keeps every existing hold until Pass.
        gateway, packing, inspection = station()
        pack(packing, "A3", 4.0)                       # never flagged
        self.assertEqual(gateway.get_saved("r3")["inspection_status"], "Not required")
        pack(packing, "A2", 6.0)                       # flagged, not yet inspected
        pack(packing, "A2", 4.0)                       # re-weighed before inspection
        saved = gateway.get_saved("r2")
        self.assertEqual(saved["inspection_status"], "Awaiting inspection")
        self.assertEqual(saved["shipping_status"], "Blocked")
        self.assertFalse(is_ready_to_ship(saved["inspection_status"]))
        self.assertTrue(inspection.record_result("r2", "Pass", "R. Inspector").ready_to_ship)
        pack(packing, "A1", 6.0)
        inspection.record_result("r1", "Pass", "R. Inspector")
        pack(packing, "A1", 4.0)                       # repacked after a Pass
        self.assertEqual(gateway.get_saved("r1")["inspection_status"], "Not required")


if __name__ == "__main__":
    unittest.main()
