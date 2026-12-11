# Complete automatic assignment redesign

11 December 2026 (IST). Starting worktree was clean at `2cd184b` (`Auto assign fix`). Scope: automatic assignment only. Validation uses synthetic identities and disposable loopback MongoDB processes.

## A. Investigation and baseline

Dependency map: Owner AutoAssignmentPage -> assignment_routes -> AutoAssignment settings facade -> saved ordered employee IDs. Lead create/capture/import -> LeadService.create_lead -> AutoAssignment.assign. Customer Portal/PIN/additional/secure-link/system creation -> CustomerService._create_application -> the same facade. Staff intake commits the canonical Draft before calling that facade. Partner release uses the canonical service inside PartnerSessionDB. Explicit preview/confirmed historical retry -> bulk_assignment -> the same facade. Manual bulk assignment shares event delivery only. Worker daily_operations calls recover. Transfers and manual ownership services remain separate and unchanged. The frontend reads persisted ownership; it does not calculate turns.

Searched assignment entry points, cursor reads/writes, ownership updates, linked ownership, pending recovery, destination classification, settings, eligibility and intake paths before editing. Existing destination classification and ordered pool continuation were reusable. No additional production selection engine was necessary.

Old execution: source lease/token -> cursor.pending reservation -> source ownership -> cursor publication -> audit/outbox delivery. These were separate writes. Eligibility/settings validation did not fence a concurrent settings save. A linked-history shortcut ran before checking auto_assignment_eligible and enabled. Submission/case reconciliation could manufacture automatic eligibility on old applications missing that field. Worker recovery could allocate arbitrary historical pending rows.

Baseline dummy-data proofs against unchanged production code:

- `test_assignment_opt_out_is_not_overridden_by_linked_history`: FAILED. Explicit opt-out application changed from unassigned/version 1 to historical owner A/version 2 with linked origin.
- `test_pool_change_during_ownership_write_cannot_assign_removed_employee`: FAILED. Removing A from the saved pool during ownership persistence still assigned A instead of the remaining selected B.
- Original independent rotation suite: 7 PASSED, including its real standalone race checks. Ordinary cycling passing did not disprove these two boundary failures. No production customer records were inspected or modified.

## B. Retired execution and compatibility

Removed the old Rotation state/settle/assign executor, 200-iteration reservation loop, lease claims and nontransactional source/cursor publication. Removed facade selection/inheritance shortcuts. Rotation now contains destination/order policy and a recovery compatibility forwarder only; it cannot select an employee. Exactly one selection executor exists: AssignmentEngine.allocate.

Retained saved settings/version/employee IDs/order, both existing cursor IDs, existing eligibility policy, signed source sequences, audit/notification collections and manual event delivery. No collection, index, dependency or schema-field migration was added.

Legacy reconciliation is transaction-bound: a source receipt proving a consumed old operation can publish its cursor, never lower an existing higher cursor, and never alter source ownership. An unfinished old token is fenced into `legacy_assignment_review_required`, without allocation. Unmarked historical unassigned records are never swept into the new worker. Their existing Owner preview/confirmation path remains available. This is compatibility handling, not a second allocator or a production backfill.

## C. New architecture

The stable AutoAssignment.assign facade delegates selection to AssignmentEngine. New recovery/idempotency markers use `atomic:` in the existing assignment_token field; they are not leases or employee reservations. A short snapshot-read, majority-write MongoDB transaction commits all of:

1. Current settings, ordered saved IDs and destination-specific eligibility evaluation.
2. Source CAS ownership and signed sequence receipt.
3. Exact linked unassigned mirrors, with identity/version guards.
4. The destination cursor and its next identity/order.
5. Settings-version write fence and matching diagnostic counter.
6. Idempotent audit, lead history and database notification, plus clearing the event marker.

All commit or all roll back. An enclosing PartnerSessionDB/TransactionDB owns its existing transaction and retries; the allocator does not open a competing transaction. A committed matching receipt resolves a lost acknowledgement authoritatively. Duplicate callers reuse the source marker; already-owned or opted-out records return preserved without consuming a turn. Concurrent allocations contend through MongoDB transaction write conflicts, not process-local production locks. Driver retries are bounded (120-second transaction retry window, 10-second individual commit limit). Both streams write the settings version fence, so concurrent streams can conflict and retry, while their logical positions remain independent.

Shared pool: settings.employee_ids. Cursors: `fresh_leads` and `document_collection`. Fresh receipts are +n; Document receipts are -n. Cursor positions themselves remain positive. Destination comes from actual collection/stage, not product category. Existing module/product/account eligibility is reused without granting permissions. Evaluate ordered candidates until the first eligible employee; no loading all employees or scanning source collections per allocation.

Pool continuation preserves the next employee identity if still selected. Otherwise resume at the first surviving successor in the previous order, then apply the saved new order. Settings saves and pause/resume never reset cursors. Empty/ineligible pools leave records unassigned with `no_eligible_employee`; disabled allocation consumes no turn.

Worker allocation scans only new atomic-prefixed pending markers, up to 100 records per collection, with fewer than three recorded attempts. Exhausted/unavailable operations remain in existing Owner review. Existing indexes and deterministic source/stream primary-key lookups are reused. Source creation and form/customer transactions are not wrapped in an additional long assignment transaction. Failures preserve the committed intake; diagnostic/Owner notification failures do not undo that intake.

**Operational prerequisite:** replica set or mongos. The configured production URI already specifies replicaSet and other CRM workflows already require transactions. An actual standalone MongoDB test verifies safe refusal (`transactions_required`), unchanged cursor and unassigned review; no standalone fallback selection engine exists. No production connection or topology change was performed. Parent-bound transactions retain their parent transaction options.

## D. Intake coverage

| Existing intake | Result |
|---|---|
| Owner/employee Fresh create, manual/external capture, bulk import | Canonical LeadService routes new eligible Fresh records to Fresh cursor |
| Customer Portal start, PIN registration start | Canonical application creation routes to Document cursor |
| Existing customer additional/direct/system application | Same canonical application path and Document cursor |
| Owner/employee/staff Add Customer with blank assignee | Saved pool, Document cursor after canonical Draft commit |
| Explicit employee selection / Assign to me | Existing manual owner; no automatic turn |
| Secure-link and released partner intake | Canonical application path, Document cursor; parent transaction respected |
| Document-stage Lead, including non-loan category | Document destination policy; existing product eligibility still applies |
| Exact authoritative linked existing owner | Canonical existing business rules preserve ownership; allocator never guesses from phone/product |
| Historical unassigned review | Owner preview then explicit confirmation only |
| Existing assignment, transfer, page read, move or submission reconciliation | Preserve ownership; no opportunistic historical opt-in |

Customer service changes remove assignment from repeated case reconciliation and invoke it only at a newly submitted/released referral event. The existing partner release caller adds one call to the same facade for an already-submitted referral entering AFS. Registration/auth/form validation/submission state transitions are unchanged. Staff intake, permission and transfer implementations required no production edits.

## E. Existing data protection

No existing production assignment was changed, no customer/application deleted, no ownership/history reset, no historical bulk retry/backfill performed. Synthetic assigned/manual/transferred records are snapshot-checked in regressions. Deactivating an employee creates review notification only; it does not reassign historical work. Permission definitions, IDs, mappings, grants, roles and access rules are unchanged in production code. Differing permission configurations exist only inside disposable test fixtures.

## F. Exact changed-file manifest

Every changed/new file is listed by its full path.

| File | Exact reason / requirement |
|---|---|
| D:/AFS crm project/backend/app/features/leads/assignment_engine.py | New sole transactional selection/persistence executor, idempotency and safe legacy compatibility |
| D:/AFS crm project/backend/app/features/leads/assignment_rotation.py | Retire old reservation executor; preserve destination/order helpers and recovery entry compatibility |
| D:/AFS crm project/backend/app/features/leads/auto_assignment.py | Keep facade/settings/manual events; delegate selection; restrict recovery to new marked operations; safe diagnostics |
| D:/AFS crm project/backend/app/features/customer/service.py | Remove historical case-reconciliation allocation; place partner intake at the actual newly submitted/released event |
| D:/AFS crm project/backend/app/features/referral_partner_management/portal_service.py | One centralized allocator call at release of an already-submitted referral, replacing the removed case-reconciliation side effect |
| D:/AFS crm project/tests/api/test_auto_assignment_redesign.py | Baseline reproductions, three-employee real API/database proof, transaction/commit/retry failures, legacy and standalone checks |
| D:/AFS crm project/tests/api/test_independent_assignment_rotation.py | Keep assertions on real transactions; move allocation races from standalone to disposable replica, assert stronger atomic rollback |
| D:/AFS crm project/tests/api/mongo_unit_transactions.py | Unit adapter supports with_transaction callbacks, serialized per mock client; explicitly does not emulate rollback or prove transactions |
| D:/AFS crm project/tests/api/test_unified_operations.py | Expect specific no_eligible_employee diagnostic; prefix existing unused unpacked employee name for scoped Ruff |
| D:/AFS crm project/tests/api/test_auto_assignment_rotation_fix.py | Extend real-browser dummy seed and database assertions for historical review and manual ownership |
| D:/AFS crm project/scripts/auto-assignment-rotation-fix-ui-check.mjs | Extend actual UI checks for saved order, manual intake and preview/cancel at all three widths |
| D:/AFS crm project/scripts/new-customer-registration-ui-check.mjs | Drain in-flight routed browser requests before closing contexts, allowing existing assignment/customer regression assertions to finish reliably; no assertion removed or error ignored |
| D:/AFS crm project/docs/AUTO_ASSIGNMENT_COMPLETE_REDESIGN_REPORT.md | Required investigation, evidence, validation and change-control report |

No production frontend code changed. Generated TypeScript build metadata is restored to the clean baseline after checking. Temporary local logs/runners are removed at the end.

## G. Required dummy-data scenarios

A/B/C/... below are real persisted selected dummy employee IDs, not frontend-computed positions.

| Test | Verified workload and expected persisted sequence |
|---|---|
| A/B | Two selected: seven Fresh and seven Documents, each A B A B A B A; next B |
| C | Three selected: nine each, independently A B C A B C A B C; next A |
| D | Seven selected: seven each, independently A B C D E F G; next A |
| E | Exact Fresh/Fresh/Doc/Fresh/Doc/Doc/Fresh interleave; with C ineligible only for Fresh, Fresh A B A B and Documents A B C. With uniform eligibility and pool A B C, Fresh correctly cycles A B C A; it cannot produce A B A B without an eligibility difference. Both cases tested |
| F | Eight Fresh: A B C A B C A B, next C; nine Documents: A B C A B C A B C, next A. Existing two-employee unequal scenario also retained |
| G | Only A/B selected, other fixture employees unselected: no unselected owner in seven each |
| H | Selected B inactive: each destination A C A C A C A; no eligible employees afterwards leaves ownership null and positions unchanged |
| I | Loan/insurance module eligibility and destination policy; insurance application takes Document turn with the eligible employee, not Fresh turn; grants unchanged by allocation |
| J | Disabled Fresh and Document intake unassigned, cursors unchanged; reenabling does not opportunistically assign disabled historical intake |
| K/L | Explicit employee and Assign to me preserve selected/self owner; no automatic receipt/turn; browser manual Add Customer included |
| M | Existing transfer history, destination visibility and ownership propagation; assignment cursor snapshots unchanged in intake/move/transfer regressions |
| N | Exact authoritative link preserves manual owner; unrelated phone/product history cannot hijack ownership; opt-out application byte-for-byte unchanged |
| O/P/Q | Fourteen simultaneous real API creations (seven per destination), seven concurrent staff intakes, plus 36-source/duplicate allocator races; unique contiguous turns and correct persisted IDs |
| R | Replay transport request keys and duplicate allocator calls: one source/turn/audit; preserve committed owner |
| S | Before allocation, source-created failure, ownership, cursor, audit, real session commit, lost commit acknowledgement and interrupted retry: rollback or one proven committed receipt; retry consumes exactly one turn |
| T | Add/remove/reorder/pause/resume and save, preserving each independent next identity and historical source snapshots; pool change during write must retry against the saved new pool |

## H. Database evidence

Real disposable-replica 9/9 run (not a production database):

- A = `6b1bb9bdc1651ad7f3ae663f`; B = `6b1bb9bdc1651ad7f3ae664c`; C = `6b1bb9bdc1651ad7f3ae6656`.
- Fresh source `6b1bb9c0c1651ad7f3ae666c` -> A, sequence +1, receipt `atomic:6b1bb9c0c1651ad7f3ae666f`.
- Fresh source `6b1bb9c0c1651ad7f3ae6678` -> B, sequence +2, receipt `atomic:6b1bb9c0c1651ad7f3ae667b`.
- Fresh source `6b1bb9c1c1651ad7f3ae6684` -> C, sequence +3, receipt `atomic:6b1bb9c1c1651ad7f3ae6687`.
- Document source `6b1bb9c0c1651ad7f3ae6675` -> A, sequence -1, receipt `atomic:6b1bb9c0c1651ad7f3ae6677`.
- Document source `6b1bb9c1c1651ad7f3ae6681` -> B, sequence -2, receipt `atomic:6b1bb9c1c1651ad7f3ae6683`.
- Document source `6b1bb9c1c1651ad7f3ae668d` -> C, sequence -3, receipt `atomic:6b1bb9c1c1651ad7f3ae668f`.
- Both cursor documents ended at sequence 9, next_employee_id A; neither retained pending reservation.

verify_records asserts actual source employee IDs, contiguous signed sequences, exactly one crm_auto_assigned audit/source, matching source/employee audit metadata, persisted cursor and real list/detail responses. Reads cannot mutate cursor or source snapshots. Browser displays actual employee names from those API-backed sources at 390/768/1366px and verifies source snapshots after refresh/settings actions.

## I. Failure/fix history

Baseline two failures above were fixed by early opt-out preservation and transactional settings fence. Initial focused post-redesign run: 14 passed, one failed solely because the test expected generic assignment_unavailable instead of the new specific no_eligible_employee diagnostic. Updated that diagnostic assertion; all ownership/cursor assertions retained.

Old fault tests expected partial ownership before cursor publication. They now require neither write to survive failure, then explicit retry of the same record with no skipped turn. Real replica allocation tests replace standalone allocation fixtures because this architecture requires transactions; a separate real standalone safe-refusal test remains. No integrity test was replaced with a mock and no failing test was deleted. The separate lost-commit and actual session-commit tests retain committed-outcome coverage as well as rollback coverage. The unit adapter proves only unit behavior.

Additional review found a stale legacy receipt could lower a higher cursor; added monotonic guard and real-replica regression. Parent-bound error propagation covers both existing database session wrappers. Unknown commit acknowledgement is resolved using the persisted source receipt. Diagnostic/notification errors are guarded so already committed intake survives.

The first extended browser run used an already-loaded old seed with a newly edited script (missing poolNames). Restarting the fixture resolved the harness mismatch. The next run passed all UI interactions but its new manual-record query expected assignment_origin=manual; canonical staff intake intentionally omits that field. Corrected the query to the actual existing metadata convention and retained owner/no-sequence/no-turn assertions. All three widths and the database postconditions then passed. The new interleaving test initially tried reading internal assignment_sequence from public API responses; receipt checks now read persisted source documents instead, retaining API owner checks. No production API was expanded to expose internal receipts.

First build invocation used repository root and failed to find index.html; rerun from frontend passed. Ruff found import ordering and one preexisting unused test variable in an already touched test; corrected locally without broad formatting.

Final review also found that eligible=True/pending=True historical records could still be allocated by repeated case reconciliation. Removed that execution path entirely, preserving partner allocation at actual release/submission events. Added real-replica historical reconciliation and both partner release-state regressions, then reran assignment and expanded affected-area suites.

## J. Validation

Final combined assignment suite: **44 passed, 0 failed, 0 skipped, 0 deselected**, including the enabled real-browser test, in 455.89 seconds. This run used the final production code and all three real-Mongo/browser opt-in flags. The complete expanded workflow suite also passed: **138 passed**, with its three browser cases run separately.

Completed checkpoints: unchanged baseline original rotation 7 passed; new baseline 2 expected failures; first replacement integration batch 26 passed / 1 browser deselected; expanded redesign batch 11 passed; frontend 34 tests across 6 files passed; TypeScript passed; production Vite build passed; scoped ESLint passed. Vite reports preexisting large-chunk and upstream zod annotation warnings. Pytest reports upstream anyio/asyncio deprecation warnings.

Broad affected-area regression command: `python -X utf8 .tmp-redesign-regressions.py`, a temporary orchestration runner starting an owned replica, setting AFS_PARTNER_MONGO_CHECK=1 and loopback AFS_PIN_TEST_MONGO_URI/AFS_INVOICE_TEST_MONGO_URI, then calling pytest with `-c backend/pyproject.toml -k "not browser" -q --tb=short` and the following files: test_unified_operations.py, test_assignment_enhancement.py, test_assignment_consistency.py, test_employee_action_permissions.py, test_customer.py, test_customer_pin_registration.py, test_pin_mongo_integration.py, test_document_collection_http.py, test_document_collection_intake_move.py, test_three_customer_document_fixes.py, test_new_customer_registration_flow.py, test_employee_transfers.py (all under tests/api). Initial result: **129 passed, 3 browser tests deselected**, no failed/skipped tests. The temporary runner is removed after validation; it does not add a production dependency.

After the final historical reconciliation change, reran that complete regression batch plus test_partner_referrals.py and test_partner_portal_security.py: **138 passed, 3 browser tests deselected, 0 failed/skipped**, in 442.99 seconds. Those three browser cases are separately enabled and run below.

Frontend commands (working directory frontend, repository-cached Node 22):

```text
node node_modules/vitest/vitest.mjs run src/features/system_settings/pages/AutoAssignmentPage.test.tsx src/features/customer/pages/StaffAddCustomer.test.tsx src/features/leads/pages --maxWorkers=2
# 6 files, 34 passed
node node_modules/typescript/bin/tsc -b --noEmit
# exit 0
node node_modules/vite/bin/vite.js build
# exit 0, 578 modules transformed
node node_modules/eslint/bin/eslint.js src/features/system_settings/pages/AutoAssignmentPage.tsx src/features/system_settings/pages/AutoAssignmentPage.test.tsx src/features/leads/pages src/features/customer/pages/StaffAddCustomer.test.tsx
# exit 0
```

Scoped Python Ruff check covers all changed Python files. Ruff format --check covers new/simplified engine, rotation, new acceptance tests and unit session adapter; unchanged legacy blocks are not broadly reformatted. `git diff --check` passes.

Standalone browser rerun: AFS_PARTNER_MONGO_CHECK=1, AFS_ROTATION_FIX_BROWSER=1, `pytest -c backend/pyproject.toml tests/api/test_auto_assignment_rotation_fix.py::test_real_rotation_browser -q -s --tb=short`: **1 passed** in 41.70 seconds. Local Vite production preview at 127.0.0.1:18792; fixture-owned local API at 18791. All 390/768/1366px interactions and final database assertions passed.

Backend command notation uses `backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml` from the repository root, with PYTHONPATH pointing at backend. All real-Mongo flags refer only to fixture-owned disposable local processes.

```text
# Old code baseline (new test file originally contained the two reproductions only):
python -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_redesign.py -q
# 2 expected failures
AFS_ROTATION_MONGO_CHECK=1 python -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py -q
# 7 passed

# Complete final assignment command (no tests excluded):
AFS_PARTNER_MONGO_CHECK=1 AFS_ROTATION_MONGO_CHECK=1 AFS_ROTATION_FIX_BROWSER=1
python -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py tests/api/test_auto_assignment_redesign.py tests/api/test_auto_assignment_rotation_fix.py -q --tb=short

# Focused historical reconciliation and parent-bound release verification:
AFS_PARTNER_MONGO_CHECK=1 python -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_redesign.py -k "partner_release or submitted_reconciliation" -q --tb=short
# 3 passed, 16 deselected
AFS_PARTNER_MONGO_CHECK=1 python -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_redesign.py::test_submitted_reconciliation_never_allocates_historical_pending tests/api/test_partner_referrals.py tests/api/test_partner_portal_security.py -q --tb=short
# 10 passed
```

Exploratory runs are not silently counted as final success: baseline 2 expected failures; first replacement unit batch 14 passed/1 diagnostic assertion failure; extended browser batch 38 passed/1 old-seed harness failure; browser 1 failed at the new manual metadata query after UI interactions passed; interleaving run 39 passed/1 public-receipt assertion failure/1 browser deselected. A focused run without AFS_ROTATION_MONGO_CHECK skipped the standalone fixture (14 passed/1 failed/1 skipped); that missing opt-in is enabled in the complete final run. After fixing receipt assertions and restarting matching browser seeds, an intermediate complete assignment run passed all 41 then-collected tests; the final expanded run also includes the three new historical/partner checks.

Static checks: `ruff check` on all 10 changed Python files; `ruff format --check` on assignment_engine.py, assignment_rotation.py, test_auto_assignment_redesign.py and mongo_unit_transactions.py; `node --check` on both changed browser scripts; `git diff --check`. All passed.

Additional real-Mongo policy verification: invoked the existing first four independent-rotation policy test functions with a fresh `partner_replica_db.__wrapped__()` database per function (rather than their normal mock fixture). All **4 passed**: six-employee independent examples; add/remove/reorder/pause/ineligible continuation; empty/no-eligible pool; legacy cursor adoption/ownership preservation. The real database session, indexes and transactions were not mocked. This supplements the 44-case final suite and gives actual-replica coverage of every settings-change operation.

The additional three-browser batch initially returned 1 passed/2 failed: intake/move passed at all widths; the three-issue journey closed a context with a routed GET still in flight; the registration-only journey inherited AFS_THREE_CUSTOMER_BROWSER_CHECK=1 and selected the other fixture's labels. Fixed the focused browser harness to drain routes with unrouteAll(behavior=wait) before closing contexts (no ignored errors and no weakened assertions), and reran the two modes in separate processes with matching flags. Three-issue mode passed all three widths and final database assertions (1 passed, 203.32 seconds). These are harness failures, not changes to registration or assignment behavior.

Final additional browser outcomes: **all 3 passed**, each exercising 390/768/1366px. Intake/move passed in the initial batch; the corrected three-issue journey passed in 203.32 seconds; the corrected registration-only journey passed in 205.99 seconds. All final source/cursor/customer/application-count assertions passed. Registration forms, OTP cooldown and product behavior were not changed to accelerate these checks.

Corrected browser commands from the repository root (PowerShell, with PYTHONPATH=backend and AFS_PARTNER_MONGO_CHECK=1):

```powershell
$env:AFS_THREE_CUSTOMER_BROWSER_CHECK='1'; $env:AFS_NEW_REGISTRATION_BROWSER_CHECK='0'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_three_customer_document_fixes.py::test_three_issue_browser_flow -q -s --tb=short
# 1 passed
$env:AFS_THREE_CUSTOMER_BROWSER_CHECK='0'; $env:AFS_NEW_REGISTRATION_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_new_customer_registration_flow.py::test_new_registration_browser_journey -q -s --tb=short
# 1 passed
```

Final status:

| Category | Actual result |
|---|---|
| Passed | 44 assignment checks; 138 workflow regressions; all 3 additional browser cases; 34 frontend tests; 4 supplemental real-Mongo policy scenarios; TypeScript, build, scoped lint/format and diff checks |
| Failed | 0 in final runs; exploratory failures and fixes are documented above |
| Skipped | 0 in final opt-in runs |
| Deselected | 3 browser cases in broad backend batch, all separately executed and passed; focused interim runs deselected unrelated cases as recorded |
| Blocked | None |
| Not run | Unrelated full-repository suites; production database tests/migrations/deployment/restarts (outside scope and explicitly prohibited) |

Final diff review: all 13 changed/new files match the manifest; no generated build metadata or temporary runner/log files remain. The owned local preview is stopped after browser verification. No application service was restarted.

## K. Change control

No unrelated production modules, employee permissions, existing production employee ownership or production data changed. No commit, push, deployment, production restart, production migration or backfill. Local preview and disposable test MongoDB processes only. This worktree is the reviewable deliverable.
