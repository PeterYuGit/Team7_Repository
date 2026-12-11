# Inspection Workflow (`src/inspection_workflow.py`)

Owner: Ahmet Keles. Implements the Inspection Workflow component from
[P2 section 6.3](../p2/section-6-architecture.md) and runs
[UC-03 Inspect Flagged Book](../p2/uc-03-inspect-flagged-book.md)
(FR-13, FR-14).

## Status

Tested against a fake record store only. The Record Gateway does not provide
the two calls this component needs yet (see "What the store must provide"),
and there is no live shipping record system to connect to (open question Q5).
It is not wired into `src/main.py` and the Station UI does not call it yet.

## Wiring

```python
from src.inspection_workflow import InspectionWorkflow

inspection = InspectionWorkflow(store)          # store: see below
# tests pass a fixed clock: InspectionWorkflow(store, clock=lambda: some_datetime)
```

`main` builds the store and passes it in (ADR-01). The workflow never opens
the shipping record system itself.

## What the UI calls

Every method returns an outcome object and never raises for bad input or a
failed read or write, the same way the Packing Workflow does. The UI switches
on `outcome.status` and can show `outcome.message` as it is.

| Call | UC-03 step | Outcome | Statuses |
| --- | --- | --- | --- |
| `list_awaiting()` | (0) to (2), A1 | `ListOutcome(status, books, count, message)` | `LISTED`, `NONE_AWAITING`, `LIST_FAILED` |
| `select_book(record_id)` | (3) to (4) | `SelectOutcome(status, book, message)` | `SELECTED`, `NOT_AWAITING`, `LIST_FAILED` |
| `record_result(record_id, result, inspector)` | (5) to (6), A2, A3 | `ResultOutcome(status, record_id, ready_to_ship, saved_update, remaining, message)` | `RESULT_SAVED`, `INVALID_RESULT`, `INSPECTOR_REQUIRED`, `NOT_AWAITING`, `SAVE_FAILED`, `LIST_FAILED` |
| `is_ready_to_ship(inspection_status)` | FR-13 | `bool` | module-level function |

Each book in `books` and `remaining` is an `AwaitingBook` with `record_id`,
`order_number`, `title`, `weight_lb`, `length_in`, `width_in`, `thickness_in`
and `packaging_type` (FR-14). `remaining` is the awaiting list after the
call, so the UI can show the updated list with the confirmation (UC-03
scenario step 9).

What each status means for the inspector:

| Status | Meaning | Anything written? |
| --- | --- | --- |
| `LISTED` | One or more books are awaiting inspection | No |
| `NONE_AWAITING` | No book is awaiting inspection (A1) | No |
| `LIST_FAILED` | The records could not be read, or an awaiting record is missing a field. This is not the same as an empty list | No |
| `SELECTED` | The book is awaiting inspection; ask for Pass or Fail | No |
| `NOT_AWAITING` | The record is not flagged, does not exist, or already has a result | No |
| `INVALID_RESULT` | The result was not Pass or Fail | No |
| `INSPECTOR_REQUIRED` | The inspector name was blank | No |
| `RESULT_SAVED` | The result is in the record and the book has left the list | Yes, once |
| `SAVE_FAILED` | The result was not saved; the book stays on the list and the inspector can record it again (A3) | No |

`result` is accepted as `"Pass"` or `"Fail"` in any letter case, with spaces
around it ignored. It is saved as exactly `"Pass"` or `"Fail"`.

## What the store must provide

The workflow depends on the `InspectionStore` protocol defined in
`src/inspection_workflow.py`. These two calls are the ones
[interface-proposal.md](interface-proposal.md) lists under `RecordStore`.

| Call | Must return or do | Raises `RecordStoreError` when |
| --- | --- | --- |
| `list_awaiting()` | A list with one dict per record whose inspection status is `"Awaiting inspection"`. Keys: `record_id`, `order_number`, `title`, `weight_lb`, `length_in`, `width_in`, `thickness_in`, `packaging_type`, `inspection_status` | the records cannot be read |
| `save_inspection(record_id, update)` | Write the update to that record, all of it or none of it | the record does not exist or the write definitely failed |

The `update` passed to `save_inspection` always has these six keys:

| Key | Pass | Fail | Comes from |
| --- | --- | --- | --- |
| `inspection_result` | `"Pass"` | `"Fail"` | FR-13; P2 5.1 Inspection.result |
| `inspector` | name, trimmed | name, trimmed | P2 5.2.2 step 7; 5.1 Inspection.inspector |
| `inspection_time` | ISO 8601 text, UTC | same | P2 5.2.2 step 7; 5.1 Inspection.inspectionTime |
| `inspection_status` | `"Passed"` | `"Failed"` | UC-03 postcondition: the book leaves the awaiting list |
| `shipping_status` | `"Ready to ship"` | `"Blocked"` | P2 5.2.2 step 8; 5.1 ShippingRecord.shippingStatus |
| `needs_repackaging` | `False` | `True` | UC-03 A2 (assumed, Q4) |

`RecordStoreError` is imported from `src/packing_workflow.py`, where it lives
until the team moves shared types to `src/models.py`.

To support this component the Record Gateway would need to add
`list_awaiting()` and `save_inspection()`, and accept `"Passed"` and
`"Failed"` as inspection statuses. Its `save_packing` currently allows only
`"Awaiting inspection"` and `"Not required"`.

## Decisions and where they come from

| Decision | Basis |
| --- | --- |
| `record_result` takes an inspector name. `interface-proposal.md` listed `record_result(record_id, result)` | P2 5.2.2 step 7 records "the result, inspector and time". P2 6.5 says actor identity comes from the Station UI login, so the UI passes it in |
| The time is stamped by the workflow from an injected clock | Same step 7. A fixed clock in tests makes the expected value exact |
| The status after a result is `"Passed"` or `"Failed"`, with a separate `shipping_status` | P2 5.1 keeps `inspectionStatus` and `shippingStatus` as separate attributes of ShippingRecord |
| A result is refused for a record that is not awaiting inspection | FR-13 covers flagged books. This also stops a later Pass releasing a book that already failed |
| A failed read is reported as `LIST_FAILED`, never as an empty list | UC-03 A1 applies only when no book is awaiting |
| The workflow filters on `"Awaiting inspection"` itself as well as trusting the store | FR-14: the list shows "exactly" the flagged books |

## Not built

- The Record Gateway side of `list_awaiting` and `save_inspection`. Until it
  exists, IT-08, IT-09 and IT-10 are covered at component level only, against
  a fake store.
- Wiring in `src/main.py` and any Station UI screen for the inspector.
- A login or role check. Any caller can record a result; the inspector name is
  whatever the UI passes in (Q2, Q6).
- What happens to a failed book after it is blocked. It is marked
  `needs_repackaging` and nothing more (Q4).
- Timeouts and saves with an unknown result. Only `RecordStoreError` is
  handled, the same limit as the Packing Workflow (report KD-03).
- Two inspectors recording a result for the same book at the same moment. The
  not-awaiting check and the save are two separate calls to the store.
- `RecordQuery` and FR-15 (viewing a record) belong to the Record Gateway and
  Station UI, not to this component.

## Tests

```sh
python -m unittest tests.test_inspection_workflow -v   # 24 tests
python -m unittest discover -s tests -v                # whole suite
python tools/mutate_inspection.py                      # mutation check, about 2 minutes
```

Each test names the requirement or UC-03 step its expected result comes from.
Test IDs T-IW-01 to T-IW-18 are in the test method names; some IDs cover more
than one method, which is why there are 24 methods.

| What is covered | Tests | Oracle source |
| --- | --- | --- |
| Exactly the flagged books are listed, with weight, dimensions and packaging | T-IW-01, 02 | FR-14 acceptance criterion; UC-03 step (2) |
| Count of books awaiting | T-IW-03 | UC-03 step (0) |
| Empty list, failed read, record missing a field | T-IW-04, 05, 06 | UC-03 A1; FR-14 |
| Selecting a book | T-IW-06a, 06b | UC-03 steps (3) to (4); FR-13 |
| Pass: saved, ready to ship, leaves the list | T-IW-07, 09 | FR-13; UC-03 step (6); 5.2.2 steps 8 and 9 |
| Not ready to ship until Pass | T-IW-08 | FR-13 acceptance criterion |
| Fail: saved, blocked, marked for repackaging, leaves the list | T-IW-10, 11 | UC-03 A2 and postcondition |
| Save failure and retry | T-IW-12, 13 | UC-03 A3 |
| Only Pass or Fail accepted; case and spaces ignored | T-IW-14, 15 | FR-13 |
| Result refused for a book not awaiting, or inspected already | T-IW-16 | FR-13; UC-03 postcondition |
| Inspector name required; inspector and time saved | T-IW-17, 18 | 5.2.2 step 7; 5.1 Inspection |

Results on Ahmet's machine (macOS, Python 3.13.5, 10 Dec 2026), branch
`p3/ahmet-inspection-workflow` cut from `382fe9d`:

- Whole suite: 119 of 119 passed in 5.125 s. 24 are the Inspection Workflow
  tests; the other 95 are the existing tests, unchanged.
- Mutation check: 22 of 22 planted bugs detected, none skipped, broken or
  timed out. The bugs are hand-written in `tools/mutate_inspection.py`. The
  runner counts a test that errors as a detection as well as a failed
  assertion, so this is a detection count, not an assertion-only score.

Coverage has not been measured for this component.

## How this was produced

Drafted with Claude (Anthropic) and reviewed and run by Ahmet Keles. See the
AI-use log in the P3 report, section 9.
