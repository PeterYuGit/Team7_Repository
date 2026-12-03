# BookPack P3 interface proposal

The flat `src/` layout is approved for Phase 1. The planned component filenames, Python signatures, data shapes, and error handling below are proposals for team review. The behavior baseline comes from [P2 requirements](../p2/section-3-requirements.md) and the [P2 architecture](../p2/section-6-architecture.md).

## Component locations and provisional P3 ownership

The P3 assignments below are provisional and pending confirmation by Patrick Paul.

| File or directory | Layer and responsibility | Provisional P3 owner |
| --- | --- | --- |
| `src/main.py`, `README.md`, `requirements.txt` | Entry point, repository setup, documentation, dependency list, and component integration. | Patrick Paul |
| `src/station_ui.py` | Presentation. Collect input and display workflow results. | Lucas Pham |
| `src/packing_workflow.py` | Application. Coordinate weighing, recommendation, confirmation, and override. | Afeef Zarraf |
| `src/inspection_workflow.py` | Application. List flagged books and record inspection outcomes. | Ahmet Keles |
| `src/classification_rules.py`, root `rules.json` | Rules. Validate thresholds at startup, validate measurements, classify, recommend packaging, and flag for inspection. | Peter Yu |
| `src/scale_reader.py` | Integration. Read the scale and report device unavailability. | Nicholas Suther |
| `src/record_gateway.py` | Integration. Query and update existing shipping records. | Jasmine Tran |
| `src/models.py` | Shared data types exchanged across components. The types and fields are pending agreement. | Jasmine Tran |
| `tests/`, `docs/p3/` | Component tests and P3 documentation. | Everyone |

### P2 ownership references

The P2 roles and use-case ownership provide historical traceability for the proposed P3 assignments. [P2 project plan](../p2/section-10-project-plan.md#101-roles-and-working-agreement) · [UC-02](../p2/uc-02-override-packaging.md)

- Patrick Paul handled project planning and repository documentation.
- Lucas Pham covered packing-employee and inspector workflows and interface review.
- Nicholas Suther owned UC-02 and covered functional requirements, classification and acceptance criteria, and scale integration investigation.
- Ahmet Keles covered inspection flow and architecture.
- Jasmine Tran covered measurement validation, quality requirements, traceability, and design review.
- Peter Yu covered team coordination and stakeholder confirmation of classification thresholds.
- Afeef Zarraf covered shipping-record integration and interfaces.

## Dependency boundaries

`main` will construct the concrete components and pass them to their consumers. Each component boundary remains an in-process call on the station, per [ADR-01](../p2/adr-01-layered-style.md).

- Station UI calls `PackingService`, `InspectionService`, and the read-only `RecordQuery` interface.
- Packing Workflow calls `WeightSource`, `ClassificationRules`, and `RecordStore`. Inspection Workflow calls `RecordStore`. Workflows receive those dependencies from `main`.
- Classification Rules owns the `rules.json` schema and startup validation. Scale Reader owns the device transport and parser. Record Gateway owns the external protocol, credentials handling, and translation between external and BookPack data.

## Proposed Python contracts

Parameter and return names describe the data exchanged. The team can agree on concrete Python types and error representations before wiring the components.

| Interface | Proposed operations and behavior |
| --- | --- |
| Station UI | `run(packing_service, inspection_service, record_query)` starts the station interface with the services supplied by `main`. |
| `PackingService` | `start(order_number)` loads the existing record. `capture_weight()` obtains a scale reading or reports that manual entry is needed. `preview(record, measurements)` returns a packing draft with the record ID, measurements, recommendation, and inspection flag. `confirm(draft, chosen_packaging=None, override_reason=None)` saves after confirmation. Return validation and save outcomes so the UI can retain entries on failure. |
| `InspectionService` | `list_awaiting()` returns records with order number, title, measurements, and packaging type. `record_result(record_id, result)` saves Pass or Fail and returns the save outcome. |
| `ClassificationRules` | `classify(measurements, valuable)` returns size class, recommended packaging, and inspection flag, or reports invalid measurements. Measurements carry weight in pounds, length, width, and thickness in inches, and weight source (`scale` or `manual`). |
| `WeightSource` | `read_weight()` returns a stable weight in pounds or reports scale unavailability. Confirm the timeout contract against QAS-02 and agree how the unavailable outcome reaches the UI. |
| `RecordStore` | `find_by_order(order_number)`, `list_awaiting()`, `save_packing(record_id, update)`, and `save_inspection(record_id, result)`. The packing lookup provides a record ID, title, and valuable flag. Separate a missing record from a failed read or write. Packing updates carry measurements, selected packaging, inspection status, and an override reason when applicable. |
| `RecordQuery` | `find_by_order(order_number)` exposes a read-only record view for UC-04, including weight, packaging type, and inspection status when recorded. |

### Interface decisions pending team agreement

- **Shared data types.** Agree which types belong in `src/models.py` and define their fields and status values, including measurements, packing decisions, shipping-record views, and inspection outcomes.
- **Concrete parameter and return types.** Agree on method signatures, including record identifiers, order-number lookup behavior, optional values, and collection types.
- **Error representation.** Agree how interfaces report invalid input, missing records, unavailable dependencies, and failed writes. Define retry behavior when a write outcome is unknown.
- **Component constructor signatures.** Agree on the dependencies and configuration each component accepts from `main`.
- **Rules configuration loading.** Agree how `rules.json` is located or supplied, who invokes the loader, and how startup validation failures reach the entry point. Startup validation remains part of [ADR-03](../p2/adr-03-configurable-rules.md).
- **Inspection identity and timestamps.** Agree where the inspector identity comes from, when and where the timestamp is captured, and how both values pass through the inspection workflow to the record gateway. [UC-03](../p2/uc-03-inspect-flagged-book.md#522-object-interaction-model)

Until Q5 is resolved, the proposed integration approach is to exercise `RecordStore` and `RecordQuery` with a test double.

## P2 baseline and open decisions

- FR-01/02 and [ADR-02](../p2/adr-02-scale-integration.md) call for stable scale readings and manual fallback. S-01 is simulator evidence. The actual hardware and message format remain open under Q3.
- FR-04/08/09/16 and [ADR-03](../p2/adr-03-configurable-rules.md) govern classification, invalid weights, inspection flags, and valuable books. Load the approved Table 3.1 thresholds from `rules.json` and keep the 70 lb upper limit and valuable-book exception in code. Treat an absent valuable flag as false. Apply the existing FR-08 criteria for manual and scale weights. The exact behavior in the allowed tolerance band and the flag threshold remain open under Q7 and Q9.
- FR-10 through FR-15 govern updates to existing records, overrides, inspection, and record review. Pass clears the inspection hold. Fail keeps the book blocked. The repackaging procedure (Q4), shipping-system interface and account (Q5), inspector arrangements (Q2/Q6), and approval for a valuable-book override (Q8) remain open. [P2 open questions](../p2/section-11-open-questions.md)
