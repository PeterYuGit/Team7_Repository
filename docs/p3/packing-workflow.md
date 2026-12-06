# Packing Workflow (`src/packing_workflow.py`)

Owner: Afeef Zarraf. Implements the Packing Workflow component from
[P2 section 6.3](../p2/section-6-architecture.md) for
[UC-01](../p2/uc-01-process-book-for-shipment.md) and
[UC-02](../p2/uc-02-override-packaging.md). Implements the `PackingService`
interface in [interface-proposal.md](interface-proposal.md).

## Wiring (for `main` and the Station UI)

```python
from src.classification_rules import ClassificationRules
from src.scale_reader import ScaleReader, SimulatedScale
from src.packing_workflow import PackingWorkflow, Measurements

packing = PackingWorkflow(
    scale=ScaleReader(SimulatedScale(2.0)),   # any WeightSource
    rules=ClassificationRules(),               # loads src/rules.json
    store=record_store,                        # Record Gateway (RecordStore)
)
```

## Calls, in UC-01 order

| Call | Returns `.status` | UC step |
|---|---|---|
| `start(order_number)` | `found` (with `.record`), `not_found`, `lookup_failed` | (1)-(2), A1 |
| `capture_weight()` | `scale_ok` (with `.weight_lb`), `manual_entry_needed` | (3)-(4), A2 |
| `preview(record, Measurements(weight_lb, length_in, width_in, thickness_in, "scale" or "manual"))` | `ready` (with `.draft`), `invalid` | (5)-(8), A3-A5 |
| `confirm(draft)` | `saved`, `save_failed` | (9)-(10), A7 |
| `confirm(draft, chosen_packaging, override_reason)` | `saved`, `reason_required`, `unknown_packaging`, `save_failed` | UC-02 (3)-(6), A1, A2, A4 |

Every outcome has a `.message` the UI can show as-is. Nothing is written to the
shipping record until `confirm()` passes its checks. On `save_failed` the same
`draft` is returned so the UI can keep the entries on screen and let the
employee confirm again.

The UI must parse typed numbers into `float` before calling `preview`. A
non-number is reported as `invalid`, not a crash.

## Contract needed from the Record Gateway (provisional)

- `find_by_order(order_number)` returns an object with `record_id`,
  `order_number`, `title` and optionally `valuable` (absent means not
  valuable, FR-16), or `None` if no record matches.
- `save_packing(record_id, update)` takes a dict with `weight_lb`,
  `length_in`, `width_in`, `thickness_in`, `packaging_type`,
  `inspection_status` (`"Awaiting inspection"` or `"Not required"`) and
  `override_reason` (`None` unless overridden).
- Both raise `RecordStoreError` (in `packing_workflow.py` for now; move to
  `src/models.py` once shared types are agreed) on a definite failure. Any
  other exception is not caught and will crash the station.

## Tests

```sh
python -m unittest tests.test_packing_workflow -v   # T-PW-01 to T-PW-27
python tools/mutate_packing.py                      # 20 planted bugs
```

The tests use the real Classification Rules and the real Scale Reader
(over `SimulatedScale`). Only the record store is a test double. Each test's
docstring names its oracle source.
