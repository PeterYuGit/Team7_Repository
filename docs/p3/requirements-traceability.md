# BookPack P3 requirements traceability

Status: draft for team review. Baseline: [P2 requirements](../p2/section-3-requirements.md), [P2 traceability](../p2/section-9-traceability.md), [interface proposal](interface-proposal.md), and [integration test plan](integration-test-plan.md), commit 30ed438. This is a working extension of P2, not a replacement. No ownership is finalized.

## Functional requirements

All code locations below are proposed, not evidence that files exist. NI = NOT IMPLEMENTED in the reviewed integration scaffold; individual branches have not been assessed. All IT cases are NOT RUN. P2 simulator evidence is historical and does not verify the P3 application.

| ID | Requirement | P2 design / use case | Proposed code under src/ | Planned evidence | Status |
|---|---|---|---|---|---|
| FR-01 | Read connected scale | UC-01; Scale Reader, Packing Workflow; ADR-02 | scale_reader.py, packing_workflow.py | IT-13; P2 S-01 simulated reads only | NI; Q3 |
| FR-02 | Manual fallback | UC-01 A2; Station UI, Packing Workflow; ADR-02 | station_ui.py, packing_workflow.py | IT-02; P2 S-01 simulated fallback only | NI |
| FR-03 | Enter dimensions in inches | UC-01; UI, Packing Workflow, Record Gateway | station_ui.py, packing_workflow.py, record_gateway.py | IT-01, IT-14 | NI |
| FR-04 | Classify by Table 3.1 | UC-01; Classification Rules; ADR-03 | classification_rules.py | IT-04, IT-14 | NI |
| FR-05 | Small: cardboard unless valuable | UC-01; Classification Rules | classification_rules.py | IT-01, IT-04, IT-05 | NI |
| FR-06 | Medium: padded unless valuable | UC-01; Classification Rules | classification_rules.py | IT-02, IT-04, IT-05 | NI |
| FR-07 | Large: reinforced | UC-01; Classification Rules | classification_rules.py | IT-04 | NI |
| FR-08 | Flag overweight books | UC-01 A4, UC-03; Rules, Packing Workflow; ADR-02/03 | classification_rules.py, packing_workflow.py | IT-03, IT-06 | NI; Q7/Q9 |
| FR-09 | Reject weight <=0 or >70 lb | UC-01 A3; Rules, Scale Reader; ADR-02/03 | classification_rules.py, scale_reader.py | IT-03 | NI |
| FR-10 | Save measurements, packaging, status and override reason | UC-01/02/03; Packing/Inspection Workflow, Record Gateway | packing_workflow.py, inspection_workflow.py, record_gateway.py | IT-01/02/05/07/08/09/12/14 | NI; Q5 |
| FR-11 | Allow packaging override | UC-02; Packing Workflow, UI | packing_workflow.py, station_ui.py | IT-07 | NI; valuable override Q8 excluded |
| FR-12 | Require written override reason | UC-02 A1; Packing Workflow, UI | packing_workflow.py, station_ui.py | IT-07 | NI |
| FR-13 | Record Pass/Fail; hold until Pass | UC-03; Inspection Workflow, Record Gateway | inspection_workflow.py, record_gateway.py | IT-08/09 | NI; eligibility observation pending |
| FR-14 | List awaiting books with details | UC-03; Inspection Workflow, Record Gateway | inspection_workflow.py, record_gateway.py | IT-10 | NI |
| FR-15 | Review shipping record | UC-04 (not analyzed in P2); Record Gateway, UI | record_gateway.py, station_ui.py | IT-11 | NI |
| FR-16 | Valuable flag exception; absent means false | UC-01 A5; Record Gateway, Packing Workflow, Rules | record_gateway.py, packing_workflow.py, classification_rules.py | IT-05 | NI |

## Quality and constraints

| ID | Baseline | Design | Planned evidence / gap | Status |
|---|---|---|---|---|
| QR-01 | 95% recommendations within 3 s over one week, up to 20 concurrent employees | Packing Workflow, Rules; QAS-01 | NONE for full trial; P2 S-01 latency is simulator evidence, not full recommendation latency | Not verified |
| QR-02 | >=98% correct packaging on 200-book set | Classification Rules; QAS-03/04 | IT-04/05 are limited cases; NONE for full 200-book set | Not verified |
| QR-03 | 99% business-hours availability over 30 days | Scale Reader; QAS-02 | NONE for uptime trial; simulator recovery is not uptime evidence | Not verified |
| QR-04 | >=90% of 10 new users succeed first attempt after 5 min training | Station UI | NONE for moderated usability trial | Not verified |
| CON-01 | No save above 70 lb | Rules, Scale Reader | IT-03 | NI |
| CON-02 | Pounds and inches | UI, Packing Workflow, Record Gateway | IT-14 | NI |
| CON-03 | Existing station and scale, no new hardware | All six components; ADR-01/02 | IT-13 partial; actual station compatibility and Q3 pending; scaffold CI is not hardware verification | Not verified |

## Architecture decisions and integration evidence

| Decision | Intended realization | Evidence and status |
|---|---|---|
| ADR-01 layered style | main.py constructs components; in-process calls across P2 boundaries | Interface proposal and scaffold exist; actual dependency wiring NOT IMPLEMENTED |
| ADR-02 scale integration | Scale Reader and manual fallback through Packing Workflow | P2 S-01 simulator; IT-02/13 NOT RUN; physical hardware unresolved |
| ADR-03 configurable rules | classification_rules.py and root rules.json; startup validation | NOT IMPLEMENTED; IT-04/05/06 cover behavior only; NONE for configuration loading and invalid configuration startup |

## Gap analysis and update procedure

- Q3/Q5: hardware and external shipping protocol unresolved. Controlled adapters permit workflow tests but not live compatibility claims.
- Q7/Q9: scale tolerance and inspection threshold policy unresolved; ambiguous cases cannot receive strict pass/fail until agreed.
- Q2/Q6, Q4, Q8: inspector arrangements, repackaging and valuable override approval remain open. No claim of verification.
- Missing record, definite failed write and unknown write outcome: IT-12 covers planned failure handling only; unknown outcome/retry policy pending. Missing-record case needs an explicit fixture and assertion.
- QR-01 through QR-04 full verification remains absent. Do not substitute smoke tests or boundary cases for the specified trials.
- For each accepted contribution, replace proposed paths with actual file/symbol references and record commit SHA, test IDs, results and evidence paths. Mark PARTIAL, NOT VERIFIED, VERIFIED or DRIFTS only when supported; document deviations in P3 §3.3 and gaps in §5. Never treat a planned test as a passing test.
- Keep P2 baseline unchanged. Update the P3 report from this matrix after review and execution. Current scaffold smoke test verifies launch only, not functional requirements.
