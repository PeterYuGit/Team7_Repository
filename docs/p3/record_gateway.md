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

## Not built

- `RecordQuery` (FR-15) and the methods the Inspection Workflow would need
  (`list_awaiting`, `record_result`). They are not in the agreed contract.
- Timeouts and saves with an unknown result (KD-03). The in-memory backend
  cannot produce them.
- A real client for the shipping record system (Q5).
- `RecordStoreError` still lives in `src/packing_workflow.py`, not
  `src/models.py` (declared in report section 3.3).

## Tests

```sh
python -m unittest tests.test_record_gateway -v   # 21 tests
```

Run from the repository root. Each test names its oracle in a comment. Some
tests run the real Packing Workflow, Classification Rules and Scale Reader
(over `SimulatedScale`) on top of the gateway. The data is invented, so
these tests cannot show how the real shipping system formats its fields.
