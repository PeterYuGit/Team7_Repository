# Record Gateway (`src/record_gateway.py`)

Owner: Jasmine Tran. Implements the Record Gateway component from
[P2 section 6.3](../p2/section-6-architecture.md) and the `RecordStore`
contract described in [packing-workflow.md](packing-workflow.md).

## Status

Synthetic backend only. Records are held in memory and nothing is saved
between runs. There is no live shipping system to connect to (open
question Q5), so no live compatibility is claimed.

## Wiring

```python
from src.record_gateway import RecordGateway

store = RecordGateway(rows)   # rows: {record_id: {order_number, title, valuable?}}
packing = PackingWorkflow(scale=..., rules=..., store=store)
```

`rows` is a dict of external-format rows. The `valuable` value may be
missing, `None`, a bool, 0/1, or text such as `"true"` or `"N"`.

## Behavior

| Call                              | Returns                                                                                           | Raises `RecordStoreError` when                                                                                                                                                                                                       |
| --------------------------------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `find_by_order(order_number)`     | `ShippingRecord` (`record_id`, `order_number`, `title`, `valuable`) or `None` if no order matches | more than one record has the order number, a field (such as `title`) is missing, or `valuable` is not recognized                                                                                                                     |
| `save_packing(record_id, update)` | nothing                                                                                           | the record does not exist, any of the seven update keys is missing, `inspection_status` is not `"Awaiting inspection"` or `"Not required"`, or `packaging_type` is not `"Cardboard mailer"`, `"Padded mailer"` or `"Reinforced box"` |

Rules the gateway enforces:

- `valuable` is always returned as a real `True` or `False` (KD-02). Missing
  or `None` means not valuable (FR-16). `"false"`, `"no"`, `"n"`, `"f"`, `"0"`
  and an empty string become `False`; `"true"`, `"yes"`, `"y"`, `"t"` and
  `"1"` become `True`. Anything else raises `RecordStoreError` instead of
  being guessed.
- A save is checked first and written once, so a rejected update changes
  nothing.
- Order number matching is exact (case-sensitive).
- Saving the same record twice overwrites the earlier values.
- Only `RecordStoreError` is raised for bad input, so the Packing Workflow
  never crashes on it.

## Inspection calls and record view

Added by Ahmet Keles for the Inspection Workflow (UC-03) and FR-15. The
contract these calls meet is in [inspection-workflow.md](inspection-workflow.md).
`find_by_order` and `save_packing` behave as described above.

```python
inspection = InspectionWorkflow(store)   # the same RecordGateway instance as packing
view = store.view_by_order("A1")         # read-only RecordView, or None
```

| Call | Returns | Raises `RecordStoreError` when |
| --- | --- | --- |
| `list_awaiting()` | a list with one dict per record whose `inspection_status` is `"Awaiting inspection"`: `record_id`, `order_number`, `title`, `weight_lb`, `length_in`, `width_in`, `thickness_in`, `packaging_type`, `inspection_status` | an awaiting record is missing one of those fields |
| `save_inspection(record_id, update)` | nothing | the record does not exist; any of the six update keys is missing; `inspection_result` is not `"Pass"` or `"Fail"`; the status, shipping status and repackaging flag do not match the result; `inspector` or `inspection_time` is blank; or the record is not awaiting inspection |
| `view_by_order(order_number)` | `RecordView` (`order_number`, `title`, `weight_lb`, `packaging_type`, `inspection_status`) or `None` if no order matches. The last three are `None` until the book has been processed | more than one record has the order number, or a field (such as `title`) is missing |

Rules for these calls:

- A Pass is saved only as `"Passed"`, `"Ready to ship"`, not for repackaging.
  A Fail is saved only as `"Failed"`, `"Blocked"`, for repackaging. Any other
  combination is refused and nothing is written.
- An inspection result is saved only while the record is still awaiting
  inspection, so a second result for the same book is refused (FR-13).
- `"Passed"` and `"Failed"` can only be written by `save_inspection`.
  `save_packing` still accepts `"Awaiting inspection"` and `"Not required"`
  only.
- `view_by_order` changes nothing in the store, and a `RecordView` cannot be
  edited.
- `view_by_order` is the read-only call the interface proposal lists under
  `RecordQuery` as `find_by_order`. It has its own name because
  `find_by_order` is already the packing lookup and returns a different
  shape.

Hold after a failed inspection (report KD-08, found and reproduced in the
PR #27 review): once a Fail is saved, the record's shipping status is
`"Blocked"`. While it is blocked, `save_packing` stores `"Awaiting inspection"`
whatever status the update carries and clears the repackaging flag, so the
book goes back on the inspector's list however many times it is packed and
whatever its new weight. Only `save_inspection` with a Pass clears the hold
(FR-13; UC-03 postcondition). This is the one change to `save_packing`; a
record that never failed is saved exactly as before.

Because of that hold, the status in the Packing Workflow's `confirm()` outcome
can differ from what is stored: for a failed book repacked at 4 lb the outcome
says `"Not required"` and the record says `"Awaiting inspection"`. Show the
stored status from `view_by_order` after a save.

## Not built

- A screen that shows the record view to an employee (FR-15 needs the
  Station UI).
- Timeouts and saves with an unknown result (KD-03). The in-memory backend
  cannot produce them.
- A real client for the shipping record system (Q5).
- `RecordStoreError` still lives in `src/packing_workflow.py`, not
  `src/models.py` (declared in report section 3.3).

## Tests

```sh
python -m unittest tests.test_record_gateway -v       # 21 tests
python -m unittest tests.test_gateway_inspection -v   # 23 tests, inspection calls, record view, hold after Fail
```

Run from the repository root. Each test names its oracle in a comment. Some
tests run the real Packing Workflow, Classification Rules and Scale Reader
(over `SimulatedScale`) on top of the gateway. The data is invented, so
these tests cannot show how the real shipping system formats its fields.
