# BookPack P3 integration test plan

Status: proposed; all cases NOT RUN. Ownership and interfaces remain provisional.

## Scope and oracle

Verify interactions between components, not their internal algorithms. Expected outcomes are derived independently from [P2 requirements, section 3 and Table 3.1](../p2/section-3-requirements.md), not from application output or production rule code. Use isolated synthetic shipping records and controlled scale inputs; inspect saved state independently of the UI. Reset fixtures between cases. Never write to live shipping records during automated tests.

## Planned cases

Unless specified, use a nonvaluable existing record, dimensions 9 × 6 × 0.75 inches, manual weight, and confirm the recommendation. Each case starts with a fresh record. H = high risk; M = medium risk.

| ID | Risk | Inputs / action | Independent expected outcome | P2 oracle |
|---|---|---|---|---|
| IT-01 | H | 0.8 lb; preview then confirm | Small, cardboard mailer, not flagged; no packing update before confirmation; after confirmation all measurements, packaging and inspection status saved to correct record | Table 3.1; FR-03/05/08/10; proposed confirmation contract |
| IT-02 | H | Simulate unavailable scale; enter 1.5 lb manually | Manual entry available; Medium, padded mailer; 1.5 lb saved | FR-02/06/10; Table 3.1 |
| IT-03 | H | Independently enter -1, 0, 71 lb; also test 70 and 70.01 lb | Invalid values rejected, no packing update; 70 lb accepted and flagged | FR-09; CON-01; FR-08 |
| IT-04 | H | Weight/thickness pairs: (0.99,1), (1,1), (1.01,1), (1,0.99), (1,1.01), (2.99,1), (3,1), (3.01,1), (0.5,2) | Classes respectively Small, Small, Medium, Small, Medium, Medium, Medium, Large, Medium; packaging cardboard/padded/reinforced respectively by class | Table 3.1; FR-04–07 |
| IT-05 | H | Valuable flag true at 0.5 lb/0.5 in and 2 lb/0.75 in; repeat false and absent | True: reinforced box with original size class and measurements retained; false/absent: ordinary class packaging | FR-16; Table 3.1 |
| IT-06 | H | Manual 4.99, 5.0, 5.1 lb; simulated scale 4.90, 5.0, 5.05, 5.06 lb | Manual: no, no, yes; scale: 4.90 not flagged, 5.06 flagged; 5.0 and 5.05 recorded as policy-dependent, not strict pass/fail until Q7/Q9 resolved | FR-08; Q7/Q9 |
| IT-07 | M | Nonvaluable 0.8 lb; override cardboard to padded, first empty reason then valid reason | Empty reason rejected with no override saved; valid reason and selected packaging saved | FR-11/12/10 |
| IT-08 | H | Process 6 lb book; attempt ready-to-ship before inspection; record Pass | Blocked before Pass; inspection hold cleared after Pass | FR-13; UC-03 |
| IT-09 | H | Process 6 lb book; record Fail | Fail persisted; shipping hold retained | FR-13; UC-03; Q4 repackaging unresolved |
| IT-10 | M | Seed two awaiting records and one unflagged record | Exactly the two awaiting records displayed, with correct weight, dimensions and packaging | FR-14 |
| IT-11 | M | Process a known record; reopen by order number | Previously saved weight, packaging and inspection status displayed for correct record | FR-15 |
| IT-12 | H | Simulate record lookup failure and definite write failure separately | Failure not presented as successful processing; distinguish missing record from failed lookup; preserve input for recovery. Unknown write outcome requires agreed policy before retry testing | Proposed interface failure contract; FR-10 |
| IT-13 | H | Physical scale with independently known 2.00 lb test weight | Recorded weight within 1.95–2.05 lb; record actual device and environment | FR-01; CON-03; Q3 |
| IT-14 | M | Process equal weight/thickness with different length/width; inspect stored values | Same class and packaging; distinct dimensions correctly stored in inches, weight in pounds | Table 3.1; FR-03/10; CON-02 |

## Execution and evidence

- Automated workflow tests should use real integrated workflow/rules components and controlled adapters where feasible. UI-level tests or manual walkthroughs are needed to verify displayed errors and lists. Test doubles do not establish physical scale or live shipping compatibility.
- For each execution record case ID, commit SHA, environment, fixture/input, expected and actual results, pass/fail/blocked, and evidence path. Keep failures and retest results; do not replace failed history with passing results.
- Verify both positive outcomes and absence of unintended writes. For inspection, observe the actual shipping eligibility state or explicitly mark that assertion blocked if no such interface exists.
- Component owners retain responsibility for unit tests. Integration owner coordinates cross-component tests and release verification. No ownership assignment is finalized by this plan.

## Open dependencies and coverage limits

Q3 physical scale and Q5 shipping interface remain unresolved. Q7/Q9 inspection tolerance and threshold require confirmation. Q2/Q6 inspector arrangements, Q4 repackaging and Q8 valuable override approval are not resolved by these cases. Valuable overrides are excluded pending policy. Unknown write outcomes require a retry/reconciliation agreement. The plan does not claim full quality requirement verification: QR-01 one-week latency trial, QR-02 200-book accuracy set, QR-03 30-day availability and QR-04 ten-user usability trial require separate evidence. No test execution, coverage percentage or mutation score is claimed.
