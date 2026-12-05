# BookPack P3 integration test plan

This plan is proposed. All IT cases are planned and unexecuted. Ownership and interfaces remain provisional.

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
| IT-15 | H | Look up an order absent from an otherwise working synthetic store | Report no matching record and return to order entry. No record is created or changed, verified against the fixture's stored state and write log. | UC-01 A1; P2 assumption A5 |
| IT-16 | H | Start with the Table 3.1 configuration, then a valid test-only threshold change. Separately try missing and malformed configuration files. | The approved thresholds produce the Table 3.1 result. The valid fixture changes the selected boundary result without changing Python code. Invalid startup configuration is reported and the station cannot process orders. | ADR-03; QAS-04; Table 3.1 |

## Execution and evidence

- Automated workflow tests should use real integrated workflow/rules components and controlled adapters where feasible. UI-level tests or manual walkthroughs are needed to verify displayed errors and lists. Test doubles do not establish physical scale or live shipping compatibility.
- For each execution record case ID, commit SHA, environment, fixture/input, expected and actual results, pass/fail/blocked, and evidence path. Keep failures and retest results; do not replace failed history with passing results.
- Verify both positive outcomes and absence of unintended writes. For inspection, observe the actual shipping eligibility state or explicitly mark that assertion blocked if no such interface exists.
- Component owners retain responsibility for unit tests. Integration owner coordinates cross-component tests and release verification. No ownership assignment is finalized by this plan.

## Open dependencies and coverage limits

Q3 physical scale and Q5 shipping interface remain unresolved. Q7/Q9 inspection tolerance and threshold require confirmation. Q2/Q6 inspector arrangements, Q4 repackaging and Q8 valuable override approval are not resolved by these cases. Valuable overrides are excluded pending policy. Unknown write outcomes require a retry/reconciliation agreement. Full quality requirement verification requires separate evidence for the QR-01 one-week latency trial, QR-02 200-book accuracy set, QR-03 30-day availability, and QR-04 ten-user usability trial.

## Phase 2C integration strategy

The sequence is proposed for Patrick's review. Teams can develop in parallel against agreed boundaries. Confirm the provisional owners and the contract for each boundary before wiring it. Record decisions in the interface proposal, including the shared types, constructor and operation signatures, error outcomes, configuration loading, and inspection identity and timestamps. Use the P2 components and keep concrete construction in `main`. [P2 architecture](../p2/section-6-architecture.md#63-component-view) · [Pending interface decisions](interface-proposal.md#interface-decisions-pending-team-agreement)

| Order | Components and dependencies | Acceptance evidence before advancing |
| --- | --- | --- |
| 1 | Agree shared types and the startup configuration boundary. Integrate Classification Rules with its configuration. Prepare a controlled `WeightSource` and a synthetic `RecordStore`/`RecordQuery` after their contracts are agreed. | Check units, weight source, classification and validation against the oracles in IT-03/04/05/06. Exercise the rules loader with valid and invalid fixtures from IT-16. Confirm provider outcomes for stable/unavailable weight, existing/missing records, and definite read/write failures. |
| 2 | Integrate Packing Workflow with real Classification Rules and controlled weight and record providers. Integrate Inspection Workflow in parallel against the agreed record boundary. | Verify previews and confirmation with read-back, saved measurements, override reasons, manual fallback, inspection list and Pass/Fail, missing records, and failed writes. Use the applicable assertions in IT-01–12 and IT-14/15. Verify that a rejected or cancelled operation leaves stored data intact where applicable. |
| 3 | Connect Station UI to Packing, Inspection, and Record Query. Wire the concrete components in `main` for the approved test setup. | Launch through `python -m src.main` and run the full IT-16 startup check. Repeat UC-01 to UC-04 scenarios through the station UI, checking displayed errors, retained input, and stored state independently. Confirm that the UI uses the agreed services and the workflow can run with the controlled adapters. |
| 4 | Verify the physical Scale Reader and the real Record Gateway independently when Q3 and Q5 permit. Exercise the integrated station on approved test equipment and records. | Run IT-13 with a known weight and check unplug/recovery on the target station OS. Verify gateway lookup, write/read-back, and recovery in an authorized test environment. Record this evidence separately from simulation. |

- Use deterministic inputs and fresh fixtures. A scale double should produce stable readings and the approved unavailable outcome on demand. A record double should expose seeded state, capture writes, and inject definite failures. Test doubles belong in the test setup and require no hardware, bookstore credentials, or network. Use real rule and workflow code for the integrated cases and compare against Section 3 and Table 3.1. [P2 requirements](../p2/section-3-requirements.md)
- To isolate a failure, rerun the provider and caller checks separately, substitute only the suspect dependency, then rerun the affected IT case and the full suite. Capture the first failure and retest separately. Scale loss must leave manual entry available with inputs intact. A missing record must produce no write. For a definite save failure, preserve input and withhold success or shipment clearance. Treat unknown write outcomes as blocked for retry verification until reconciliation semantics are approved.
- For each integration change, run focused tests, run the full `unittest` suite, and check the relevant CI jobs. Record the exact revision, OS/Python, test mode, fixture, expected and observed results, and evidence link. Update the traceability matrix only to the level supported by executed evidence. [P3 traceability](requirements-traceability.md)

## Phase 2D pull request acceptance checklist

- [ ] Scope matches the stated contribution and provisional ownership. Changes to a P2 boundary or requirement have a recorded decision and linked review.
- [ ] Provider and caller agree on the affected contracts, including units, data shapes, configuration, and failures. Update callers and test doubles together when an approved contract changes.
- [ ] Link affected FR/QR/CON, use case or ADR, and test IDs. Record missing and blocked evidence in the P3 traceability matrix.
- [ ] State the commands, platforms, results, and test count. Cover happy paths, boundaries, and applicable failure paths. Derive expected outcomes from the P2 baseline or an approved decision and verify persisted state independently of the app output.
- [ ] Review the Windows, Ubuntu, and macOS CI results for the PR revision. Keep paths, UTF-8 file handling, and dependencies portable. State any platform checks still pending.
- [ ] Use synthetic records and fixtures. Keep credentials, live bookstore data, and private configuration out of Git, logs, and screenshots.
- [ ] Update setup, usage, or interface documentation as needed. Disclose any AI tool used, the affected work, and what the author independently checked. Include unresolved review findings and their dispositions.

## Phase 2E repository verification

- The README shows how to confirm the active interpreter and recognize an executed smoke test. Capture the count and named smoke result when reviewing CI or a local run.
- The smoke test runs the documented entry point in a subprocess with a 15-second timeout so a launch that stalls fails promptly. This limit is for the scaffold check. Revisit the startup check when `main` starts an interactive station UI.
- The existing CI workflow already installs `requirements.txt` and discovers the suite over the six target combinations. Use the job output for the exact revision to verify execution. The smoke test covers launch. Functional IT cases, hardware, the shipping system, and the QR trials require their own evidence.

## Phase 2F release and demonstration

### Clean-clone verification

Use a new directory on the target OS with Git and the Python version to be verified. Replace `APPROVED_CANDIDATE_SHA` with the full SHA selected for release. These Git commands work from PowerShell and the documented Unix shells.

```sh
git clone https://github.com/PeterYuGit/Team7_Repository.git BookPack-release
cd BookPack-release
git switch --detach APPROVED_CANDIDATE_SHA
git rev-parse HEAD
git status --short
```

1. Confirm the full SHA and an empty status. In the clone, create a fresh virtual environment and use the README commands to record the Python version, install requirements, launch the app, and run the suite. Check the exit status, test count, and named smoke result. [Setup commands](../../README.md#run-locally)
2. Repeat the applicable integrated tests and demonstration cases from fresh synthetic fixtures with the approved setup. Record which dependencies were simulated. Execute physical and gateway checks separately when authorized equipment and test records are available.
3. Save the local test output, applicable CI links for the candidate SHA, and independent reviewer notes. A local clone of the Phase 2B baseline with an uncommitted patch can reproduce preparation checks. Release evidence requires the exact selected candidate SHA.

### Independent teammate verification template

```text
Reviewer and date/time zone:
Candidate full SHA, PR, and CI run/job links:
OS and version, Python version, shell:
Clean clone and fresh environment confirmed:
Commands, exit status, and number of tests discovered:
Case ID, mode (synthetic/physical/authorized gateway), and fixture or device:
Independent oracle or approved source, expected result, observed result:
State (planned, executed, passed, failed, blocked) and evidence link:
Failure or blocker, follow-up owner, and retest evidence:
Reviewer disposition and remaining limitations:
```

Record **planned** before execution. Use **executed** after running and capturing observations while assessment is pending. Use **passed** or **failed** after comparing with the oracle. Use **blocked** with the missing prerequisite and the assertion that could not be made. Preserve failed and blocked records alongside later retests.

### Proposed demonstration scenarios

| Scenario | Operator action and visible evidence | Planned evidence |
| --- | --- | --- |
| Packing and lookup | Use a synthetic ordinary order, preview the recommendation, confirm it, then reopen the record and compare the saved result with the fixture. | IT-01/11 |
| Fallback and validation | Simulate an unavailable scale, enter a valid manual weight, and show an invalid-weight attempt on a separate order with no update. | IT-02/03 |
| Override and valuable book | Show that a nonvaluable override requires a reason, then process a separate valuable book and show its reinforced-box recommendation. | IT-05/07 |
| Inspection | Use distinct flagged records for Pass and Fail. Show the awaiting queue, the hold before Pass, the cleared hold after Pass, and the retained hold after Fail. | IT-08/09/10 |
| Record failure | Present a missing order and a definite save failure. Show the message, retained input on save failure, and the unchanged synthetic store. | IT-12/15 |

These demonstrations are planned. Start with labeled synthetic data and reset it between runs. Show physical scale or external gateway evidence only after the relevant verification is performed. Record observable shipping eligibility as blocked if its interface is unavailable.

### Proposed release acceptance and submission checklist

- [ ] Patrick confirms scope, ownership, interface decisions, release candidate SHA, and the scope of a simulated demonstration. Record open dependencies and decisions. Approval of a demo scope leaves the P2 acceptance baseline in force.
- [ ] The exact candidate passes clean-clone setup, entry point, and the existing suite with a nonzero count. Verify applicable CI jobs for the same SHA and have a teammate independently reproduce the setup and core demo cases.
- [ ] In-scope integration assertions pass against the independent oracle. Failed required checks or missing required evidence block release. Record dispositions and owners for open issues. Keep Q3 device checks, Q5 real gateway checks, and any unmeasured QR criteria explicit in the evidence and release notes.
- [ ] Review report, diagrams, source, evidence, open gaps, actual contribution/PR/review records, and verified AI-use disclosures against the candidate. Check the exported PDF and required submission artifacts against the course instructions.
- [ ] Confirm the milestone tag name and designated Canvas submitter. At submission, verify the tag resolves to the reviewed submission commit, the required artifacts are accessible to the instructor, and the designated submitter records one upload and its receipt. [P2 plan to P3](../p2/section-10-project-plan.md#102-plan-to-p3)
