# Auto-assignment final rebuild and operational verification

11 December 2026 (IST). Starting branch/worktree: clean at `4646b19` (`Auto assign fix 1`). Scope: automatic assignment and its Owner settings page. Previous reports/test counts were not used as evidence for this run.

Confirmed code-level fixes: reject duplicate persisted employee IDs; do not reuse an ambiguous legacy duplicate anchor without a matching receipt; expose invalid configuration/eligibility and actual independent cursor state in the Owner UI. The valid transactional core, permissions and existing ownership are preserved.

## 1. Evidence boundaries and the reported live issue

The provided screenshots show application references ending 378 and 377 assigned to Lucky Kumar, with Anand and Lucky selected in the settings editor. They do not establish saved settings, assignment origin, eligibility at assignment time, assignment sequence, creation/commit ordering, or deployed engine version.

**Live root cause: UNVERIFIED.** Following the user's explicit safety clarification, no production customer/application records, passwords, connection strings, or unrestricted database access were requested or used. No approved existing read-only production configuration connection was identified. The local environment file is not evidence of the live process configuration. The local findings below are confirmed with disposable real MongoDB and dummy employees only; they must not be attributed to the live records without additional approved metadata.

## 2. Investigation before production-code changes

Inspected the current engine, destination/order policy, eligibility, settings GET/PUT, source creation, source ownership updates, cursors, outbox/history, retries, customer/PIN/staff intake, partner release, manual assignment/transfer boundaries and Owner page. Searched all canonical LeadService.create_lead calls, AutoAssignment.assign calls and cursor writes. The baseline new test file ran before changing production code: **1 passed / 1 failed**. The successful test independently reproduced seven consecutive Lucky assignments; the failing regression proved that the Owner status endpoint did not exist (404).

### Confirmed baseline A: selected and active does not mean eligible

Saved ordered dummy pool and settings version 2:

| Dummy employee | Employee document ID | State |
|---|---|---|
| Anand (A) | 6b1bcfe7861ed887cd056435 | Selected #1; employee/login active; no customer:customers:view in this fixture |
| Lucky Kumar (B) | 6b1bcfe8861ed887cd056442 | Selected #2; active; all required application-intake access |

Created seven applications through the actual authenticated Customer application API. Persisted owners were **B B B B B B B**, with unique signed receipts **-1 through -7**. Document cursor advanced 0 -> 7; Fresh cursor remained 0. The stored Document next anchor was A, but the existing eligibility rule skipped A on every application. A subsequent Fresh request correctly assigned A and advanced Fresh alone to 1. Permissions were snapshot-checked after allocation: unchanged.

Actual source evidence (owned disposable database, not live records):

| Source ID | Persisted owner | Sequence | Receipt |
|---|---|---|---|
| 6b1bcfea861ed887cd056467 | B | -1 | atomic:6b1bcfea861ed887cd056469 |
| 6b1bcfea861ed887cd05646f | B | -2 | atomic:6b1bcfea861ed887cd056471 |
| 6b1bcfea861ed887cd056477 | B | -3 | atomic:6b1bcfea861ed887cd056479 |
| 6b1bcfea861ed887cd05647f | B | -4 | atomic:6b1bcfea861ed887cd056481 |
| 6b1bcfeb861ed887cd056487 | B | -5 | atomic:6b1bcfeb861ed887cd056489 |
| 6b1bcfeb861ed887cd05648f | B | -6 | atomic:6b1bcfeb861ed887cd056491 |
| 6b1bcfeb861ed887cd056497 | B | -7 | atomic:6b1bcfeb861ed887cd056499 |

This is not a stuck/reset cursor. It is a valid eligibility skip hidden behind an inadequate selected/active-only UI. Customer viewing access is an existing requirement, also used by application/form access routes. Removing that requirement or granting access to force alternation would violate the user's protection rules. With both employees eligible, the same real API tests persist **A B A B A B A**.

### Confirmed isolated case B: creation order differs from assignment turn order

A separate test creates seven real API applications, holds two requests after source insertion, and releases them in a controlled order. Both employees remain fully eligible and all grants remain unchanged. Allocation receipts alternate **A B A B A B A**, while the two newest-created references are both B:

| Newest reference | Actual dummy employee ID | Assignment turn |
|---|---|---|
| AFS-APP-000007 | 6b1bda9b5ea0ab5656a82915 (B) | -6 |
| AFS-APP-000006 | 6b1bda9b5ea0ab5656a82915 (B) | -4 |

The intervening A turns belong to earlier-created requests. Two adjacent creation-sorted rows therefore do not prove broken rotation. This is a second confirmed isolated explanation for the screenshot pattern, **not a claim about live timing**. Existing owners must never be changed to make creation-sorted rows appear balanced.

### Confirmed code defect C: duplicate saved identities and ambiguous legacy anchors

A further invariant review found a real allocation weakness, independently reproduced before adding its guards. The save API rejects duplicate employee IDs, but the allocator previously trusted stored legacy data without that validation. With raw saved pool **[A, B, B]**, both employees active/fully eligible, seven actual API requests produced **A B B B B B B**. The old checkbox-based page could show only two selected profiles (#1 A, #2 B), hiding the duplicate slot. Continuation used the first index of B, which pointed straight back to B.

Actual failing-case dummy IDs: A = 6b1be3769cc498a2667e1148; B = 6b1be3779cc498a2667e1155. Two existing assigned applications had already consumed turns 1/2. The seven new requests consumed -3 through -9, with B selected for the last six. The new regression initially FAILED with those actual persisted IDs/turns. This is a **confirmed malformed-legacy-settings code defect**, not a claim that production has duplicate IDs.

The fix validates stored pool uniqueness inside the authoritative decision, not only on save. Invalid pools leave new sources unassigned with invalid_saved_pool; no new ownership/audit turn/cursor advances. The same seven requests then persisted seven null owners/no sequences, preserving the existing cursor at 2 and both old assigned snapshots. Owner explicitly saves a distinct [A,B] pool; no silent deduplication/data migration occurs, and the next eligible request consumes turn 3 correctly.

A second failing real test reproduced a stale ambiguous B anchor left in a legacy duplicate order after the saved pool was corrected to [A,B]. Before compatibility handling, both diagnostics and the actual next request chose B again after the recorded last B. Now a unique old anchor is retained where valid; an ambiguous duplicate anchor continues only from a matching stored last-assignment receipt or existing audit at the exact signed stream sequence. Continue after that recorded owner in the new distinct order; if that owner was removed, start at the first saved entry. Unconsumed position zero starts at the first saved entry. The numeric sequence is never reset, source ownership/history is untouched, and the valid current pool is never silently rewritten. Missing evidence produces legacy_cursor_review_required instead of guessing from counts or source insertion order.

Both legacy-anchor regressions initially FAILED; after the fix the source and read-only prediction both choose A after verified B, at turn -3, with cursor_continuation=verified_last_owner recorded in the new receipt. The no-evidence case remains unassigned with unchanged sequence. All three protections share the same decision path used by allocation and Owner status. A set is used only to reject duplicates, never to reconstruct rotation order.

Numeric signed sequences here mean positive Fresh / negative Document turns, not cryptographic signatures.

## 3. Mandatory investigation answers

| Question | Confirmed code/local evidence; live qualification |
|---|---|
| Both employees saved, exact order? | Dummy database GET/PUT and raw settings prove A then B. Live saved document unavailable; screenshot may include unsaved edits |
| Frontend saved vs draft? | Old page mixed draft controls with saved selection presentation. New page explicitly separates them and retains failed drafts |
| Same settings document? | GET, PUT and allocator use injected company database, auto_assignment_settings key default |
| Multiple tenant documents? | Current app uses configured company database; no alternate tenant selector/allocator was found. Live API/worker database alignment remains unverified |
| Separate cursors? | fresh_leads and document_collection; actual API/Mongo sequences verified independently |
| Reinitialization/reset? | Existing cursor reused; initialization adopts existing diagnostic counter only when absent. Save never resets either cursor |
| Atomic advancement? | Snapshot/majority transaction commits source, mirrors, cursor, settings fence and audit together |
| Concurrent same employee? | Different valid turns can choose the same employee; fully eligible pools alternate by committed stream sequence, not source creation order |
| Duplicate request reuse? | Existing supported request keys/intake keys/batch receipts reuse the source; repeated assignment cannot consume another turn |
| Historical inheritance? | Canonical intake uses exact authoritative links; allocator preserves assigned/opted-out records; phone/product alone cannot select an owner |
| Multiple calls per source? | Normal intake invokes once; explicit transport recovery/worker may invoke again, sharing the source idempotency receipt |
| Later overwrite? | Automatic CAS requires unassigned eligible source/version/token; manual/transfer services remain separate and explicit |
| Correct module? | Actual applications/document-stage Leads use Document stream; Fresh Leads use Fresh, independent of product category |
| UI matches persisted owner? | Real list/detail responses and browser rows match Mongo employee IDs; no frontend next-owner formula |
| Employee vs User IDs? | saved IDs and assigned_to are employee document IDs; actor/user_id is a separate login identity |
| Live topology supports transactions? | Local templates require replica/mongos; actual disposable replica/standalone behavior tested. Live topology unverified |

## 4. Retired behavior and retained correct architecture

There was already one transactional allocator at the clean starting commit. It passed fully eligible rotation tests; no second production selection engine was found. It would be misleading to claim that an additional allocator or a cursor reset repaired the live screenshots.

Retired unchecked persisted-pool selection and blind reuse of ambiguous duplicate legacy anchors. Added fail-closed configuration validation and receipt-based continuation. Retired the opaque inline first-eligible loop in AssignmentEngine.allocate. One central AssignmentEngine.decision now supplies both allocation and read-only diagnostics, using the same ordered employee-policy decisions. eligible_employees remains only an eligibility compatibility wrapper for explicit manual/bulk checks, not another allocator. The old Rotation class is still a recovery forwarder, with no allocation executor.

Also retired the direct historical allocation shortcut in POST retry/{collection}/{id}: unmarked historical unassigned intake now receives 409 and must use the existing preview + explicit confirmation route. New marked recovery and already-owned preservation remain supported. Historical bulk assignment/recovery functionality is retained through its authorized workflow.

Kept the valid snapshot/majority transaction, bounded driver retries, source CAS, independent existing cursor documents, saved ordered IDs, next-identity continuation, signed sequences, outbox/manual delivery and legacy receipt compatibility. No new dependency, index, collection, production backfill or migration.

## 5. Central decision and persistence

Canonical intake -> AutoAssignment facade -> AssignmentEngine -> decision -> existing effective RBAC -> one transaction. The decision checks employee record, active employee/login, employee role, existing product-module viewing access, existing Fresh/Document workflow access and customer viewing for applications, including branch/department scope. It never grants access or uses a name/User ID as the assignee.

Only new successful automatic allocations add:

- Source assignment_decision: engine version, saved pool, settings version, destination, category/scope, cursor-continuation basis and skipped candidates with fixed reason codes.
- The same decision in the idempotent assignment audit.
- Cursor last_assignment: actual source ID/reference, employee ID, time, sequence and source.

Ownership, decision, cursor and audit commit together. A failure commits none; unknown acknowledgements resolve the persisted receipt. Existing historical records are not annotated or rebalanced. Existing audits without decisions remain historical evidence of ownership, not invented eligibility explanations.

Selection order is never alphabetical/database order/workload count. Preserve next identity on reorder; if removed, resume at a surviving successor in the prior order. Pause/resume and unchanged saves do not consume/reset turns. No eligible candidate leaves the source unassigned without a cursor turn. Worker automatic recovery remains restricted to bounded atomic-prefixed new operations. No standalone fallback allocator exists.

## 6. Intake-path map

| Intake path | Canonical assignment path / destination |
|---|---|
| Owner/employee Fresh create | LeadService.create_lead -> facade -> Fresh |
| Website/external capture, manual capture, Meta Fresh routing | LeadCaptureService -> same LeadService -> Fresh; supported intake receipts retained |
| Lead bulk import | Preview/confirm -> LeadService -> Fresh; confirmed batch replay consumes no extra turn |
| Customer Portal and PIN first application | CustomerService._create_application -> facade -> Document |
| Additional/direct/system customer application | Same canonical application path -> Document |
| Secure-link claim | Existing exact linked ownership or canonical application allocation -> Document |
| Owner/employee Add Customer, omitted assignee | Canonical staff Draft commit -> facade -> Document |
| Staff explicit employee / Assign to me | Existing manual owner; no automatic turn |
| Released partner/customer-link application | Existing release/submission event -> same engine in parent transaction -> Document |
| Historical unassigned retry | Owner preview and explicit confirmation -> same engine, no duplicate source |
| Manual assignment/transfer/move/page reconciliation | Preserve existing behavior; no automatic selection/cursor movement |

Website capture, manual capture and bulk confirmation are additionally exercised with enabled real-Mongo rotation (four actual records, A B A B, Fresh cursor 4 / Document 0, batch replay unchanged). Partner release, PIN/customer, staff intake, transfer and visibility regressions are included in affected suites. Insurance policy-lead workflows that are not Fresh Leads/Document Collection are outside this allocator and remain unchanged.

## 7. Owner UI and safe operational status

Only AutoAssignmentPage is redesigned. Existing CRM navigation/branding remains intact.

- Saved Enabled/Paused, saved order/version, last automatic assignment and service readiness are separate from draft edits.
- Checkboxes plus numbered order with accessible Up/Down controls, active state, explicit saved/unsaved badge, save confirmation, retained failed draft and discard.
- Separate backend-derived Fresh and Document cards: next eligible employee, last assigned, committed position, reference/time and skipped-candidate explanations.
- Loan/insurance eligibility context and optional branch/department context. Document preview uses application-intake policy; actual source-specific eligibility is still evaluated during allocation. No universal next candidate is fabricated across products/scopes.
- Invalid stored-pool errors are explicit, duplicate slots stay visible until the Owner repairs them, and unprovable legacy positions stop for review rather than inventing a next employee.
- Recent persisted audit activity: source ID, module, reference, employee, time, Automatic/Manual and recorded skipped candidates.
- Separate new marked recovery versus historical/unmarked review filters, with preview and explicit confirmation preserved.
- Status unavailable/stale/error never becomes a fabricated green result. Saved enabled is not presented as proof of backend health.

GET status is Owner-only and read-only. It observes hello topology/session metadata and uses a read-only consistent transaction where supported. It does not perform a write probe or create/reset cursors. Transactions supported means observed server capability, not a production write-permission guarantee; UI discloses this. Standalone/unknown topology is not shown as supported. Current settings/employee eligibility are not retroactive proof of past live assignment decisions.

Screenshots, inspected visually after the real browser run:

- [390px](screenshots/auto-assignment-final/owner-390.png)
- [Invalid-pool error and repair at 390px](screenshots/auto-assignment-final/owner-invalid-pool-390.png)
- [768px](screenshots/auto-assignment-final/owner-768.png)
- [1366px](screenshots/auto-assignment-final/owner-1366.png)

The isolated navigation catalog is intentionally minimal; no production navigation code was changed. No horizontal overflow at any required width. Browser saves A/B order, reorders/restores, pauses/resumes, checks insurance ineligibility explanations, previews/cancels historical retry, creates Fresh through API and Document through real Add Customer, checks displayed owners and refresh, then verifies actual Mongo source IDs, signed turns, one audit per source and unchanged historical sources/grants. Both streams end at 10 independently, A B repeated five times.

## 8. Configuration/topology investigation without secrets

The local backend/.env.production file is untracked and contains a loopback target with a replica-set option. Its name does not make it the deployed runtime configuration: Settings loads .env plus process environment; the Docker backend image copies application code, not this file. Supplied development Compose explicitly overrides API and worker Mongo settings to the database service and initializes a replica set. The separate release Compose requires an explicitly supplied approved environment file; its example requires authenticated TLS replica/mongos configuration and an isolated database name.

A loopback target can be valid for a host-local database; in a separate container it targets that container unless an override/host-network arrangement exists. No deployed runtime environment, approved production metadata connection or current server topology was available to distinguish those conditions. Therefore **live topology, database scope, worker/API alignment and deployed engine version remain unverified deployment prerequisites**, not inferred from the local filename. No connection string or secret is included here. Production configuration was not modified or probed.

## 9. Required real-Mongo scenarios

| Test | Actual local verification |
|---|---|
| 1 | Pre-change seven Document API records all B with known missing customer-view fixture; raw saved order, receipts, cursor states and permission snapshots captured |
| 2/3 | Fully eligible A/B: seven Fresh and seven Documents each A B A B A B A; independent next B |
| 4 | Three employees: nine each, A B C repeated three times; next A |
| 5 | Seven employees: fourteen each, A B C D E F G repeated twice; next A |
| 6 | Interleaved streams, including existing exact-order and destination-specific eligibility regressions |
| 7 | Eight Fresh / nine Documents, pool A B C; next C vs A independently |
| 8/9 | Twenty simultaneous actual API creations, ten per stream; unique sources, contiguous unique turns, expected IDs, cursor 10 each; existing 36-source allocator races retained |
| 10 | Supported request/batch key replay preserves one source/turn; ten concurrent document-key replays unchanged |
| 11 | Inactive/unselected/module/customer/workflow eligibility tested; exact reasons agree between status, actual source receipt and audit; no automatic grant changes |
| 12/13 | Existing explicit manual/self/transfer regressions preserve owner/history/visibility and consume no automatic turn |
| 14 | Exact link preserves manual owner; phone/product-only history cannot hijack it; existing source snapshots unchanged |
| 15/16 | Pause/resume, unchanged saves, add/remove/reorder and settings-write races retain independent next identities; real browser reordering/save verified |
| 17 | Existing real transaction/ownership/cursor/audit/commit/retry fault suites rerun with decision persistence; atomic rollback/idempotent receipt retained |
| 18 | Redesigned UI plus real intake, ID/name matching, refreshed persisted ownership and historical review at all three widths |

## 10. Failure/fix history and validation

Baseline: same-owner reproduction passed; missing operational status endpoint failed (404). After implementation, both passed. Existing Owner UI tests passed, then five new diagnostic/reorder/failure/review tests passed. One test collection attempt lacked pytest import after the file grew; fixed import and reran. One new no-mutation assertion compared pre-insert Python microseconds with Mongo's stored millisecond timestamp. Fixed the fixture to snapshot the actual persisted BSON document before reads; kept exact whole-document equality. Complete focused rerun: **25 passed**, including unified operations, standalone health and new queue safety. No failing test or ownership assertion was removed/weakened. The duplicate-pool and two legacy-anchor failures described above were subsequently fixed and rerun together with duplicate-request safety: 4 passed / 14 deselected. Owner component tests then passed all 10 cases, including duplicate repair and unproven-cursor review. Complete suites are rerun after these final guards.

Pre-final-guard checkpoints (not presented as final validation of later guards):

- Redesigned real browser standalone run: **1 passed**, all 390/768/1366px and database postconditions.
- Complete assignment batch: **56 passed / 1 old browser case deselected**, in 512.03 seconds. The legacy browser and complete expanded new module subsequently passed together: **16 passed / 0 deselected**, 234.96 seconds. Across the four core files all **59 distinct cases** were executed successfully; the intermediate 56-case count overlaps those 16 and must not be summed as unique tests.
- Capture/import plus creation-order case: **2 passed / 13 deselected** in 17.22 seconds; complete new module rerun passed as part of the 16-case batch above.
- Frontend before the final legacy cases: 39 passed across 6 files. Final legacy warning/repair cases increased this to 41; the complete rerun follows below.
- TypeScript, Vite production build (578 modules), scoped ESLint, Python Ruff, script syntax and diff whitespace: passed. Vite emits upstream zod annotation/large-chunk warnings; pytest emits existing anyio/asyncio warnings.

Before the final legacy guards, the full affected workflow batch passed 294 tests. It was rerun after those guards: **294 passed / 3 browser cases deselected**, in **1114.22 seconds**. Those three existing customer/intake browser cases are separately enabled with mode-isolated flags; results are recorded below. The 294-case batch includes test_unified_operations.py, test_assignment_enhancement.py, test_assignment_enhancement_mongo.py, test_assignment_consistency.py, test_employee_action_permissions.py, test_customer.py, test_customer_pin_registration.py, test_pin_mongo_integration.py, test_document_collection_http.py, test_document_collection_intake_move.py, test_three_customer_document_fixes.py, test_new_customer_registration_flow.py, test_employee_transfers.py, test_partner_referrals.py, test_partner_portal_security.py, test_leads.py, test_lead_capture.py, test_bulk_import.py (all tests/api).

The additional customer browser batch passed intake/move at all three widths but failed the three-issue journey after its first successful width with `route.fulfill: Route is already handled`. This is a harness lifecycle race, not a failed ownership assertion. A GET forwarding probe passed, but the first direct POST browser run exposed a local absolute API-base/CORS mismatch and FAILED at OTP start. A same-origin JSON POST probe then passed; the isolated browser artifact was rebuilt with VITE_API_BASE_URL=/api/v1, without editing environment files, relaxing CORS/auth or deploying. Default production-mode compilation also passed earlier. Then replaced only the two manual fetch/fulfill proxy callbacks in the existing regression script with route.continue URL forwarding. No errors are ignored and no response/assertion is mocked or removed. Both script modes are rerun separately with their correct flags. The corrected three-issue mode and redesigned Owner browser passed together before the final guards (2 passed, 266.38 seconds). On final code the redesigned Owner browser, legacy assignment browser and three-issue browser passed together: **3 passed, 339.53 seconds**, all three widths. Pure registration separately passed: **1 passed, 222.80 seconds**, all three widths. The final new Owner script also uses native forwarding; test HTTP responses remain real. TypeScript also caught three unsupported Testing Library selector options in a new test; removed those unsupported options while preserving the exact string-name matchers and reran the frontend suite/typecheck. One build invocation from the repository root failed to locate the frontend Tailwind configuration; rerunning from frontend passed. No styling configuration was changed to hide that command-location error.

## 11. Commands and actual outcomes

Python executable: backend/.venv/Scripts/python.exe -X utf8; cwd D:/AFS crm project; PYTHONPATH points to backend. The following commands used only fixture-owned disposable loopback databases. No configured production database was connected.

```powershell
$env:AFS_PARTNER_MONGO_CHECK='1'; $env:AFS_ROTATION_MONGO_CHECK='1'
# Before production edits, the final test file contained only two baseline tests:
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_final_rebuild.py -q -s --tb=short
# 1 passed, 1 failed (missing status route, 404)

# Complete core batch including redesigned real Owner browser:
$env:AFS_FINAL_ASSIGNMENT_BROWSER='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py tests/api/test_auto_assignment_redesign.py tests/api/test_auto_assignment_rotation_fix.py tests/api/test_auto_assignment_final_rebuild.py -k 'not test_real_rotation_browser' -q --tb=short --durations=5
# 56 passed, 1 deselected (before final two source-path tests were appended)

# Complete final new module and previously deselected legacy assignment browser:
$env:AFS_ROTATION_FIX_BROWSER='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_final_rebuild.py tests/api/test_auto_assignment_rotation_fix.py::test_real_rotation_browser -q --tb=short --durations=5
# 16 passed, 0 skipped/deselected
```

The broad 294-case command used a temporary Python orchestration runner, .tmp-final-assignment-regressions.py: create partner_replica_db.__wrapped__(), set the PIN/invoice test URI variables to that owned ephemeral replica, run pytest -c backend/pyproject.toml on the 18 files listed above with -k 'not browser' -q --tb=short --durations=5, then close the replica fixture. No URI values/secrets are logged. The temporary runner is removed after validation.

Frontend commands, cwd frontend, using the existing repository-cached Node 22:

```text
node node_modules/vitest/vitest.mjs run src/features/system_settings/pages/AutoAssignmentPage.test.tsx src/features/customer/pages/StaffAddCustomer.test.tsx src/features/leads/pages --maxWorkers=2
# Final rerun: 41 passed, 6 files (21.78 seconds)
node node_modules/typescript/bin/tsc -b --noEmit
# exit 0
node node_modules/vite/bin/vite.js build
# default production-mode build passed, 578 modules
# Isolated native-forwarding browser build additionally uses process-scoped VITE_API_BASE_URL=/api/v1
# No environment file or production runtime is modified
node node_modules/eslint/bin/eslint.js src/features/system_settings/pages/AutoAssignmentPage.tsx src/features/system_settings/pages/AutoAssignmentPage.test.tsx
# exit 0
```

Scoped static verification: Ruff check on every changed Python file, Ruff format --check on engine/policy/routes/status/new tests, node --check on the new browser script, git diff --check. Existing unrelated modules were not formatted. Generated TypeScript metadata is restored to the clean starting revision.

## 12. Final validation on guarded code

The final complete core API/state/fault batch, after the duplicate-pool and receipt-continuation fixes:

```powershell
$env:AFS_PARTNER_MONGO_CHECK='1'; $env:AFS_ROTATION_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py tests/api/test_auto_assignment_redesign.py tests/api/test_auto_assignment_rotation_fix.py tests/api/test_auto_assignment_final_rebuild.py -k 'not browser' -q --tb=short --durations=5
# 60 passed, 2 browser cases deselected; 720.79 seconds
```

Both core browser cases were then executed successfully in the final three-browser batch above. Therefore **all 62 distinct core cases passed**; no deselected core case is counted without execution. The 294 workflow cases are separate files. Existing warnings are noted above rather than treated as failures.

Supplemental policy verification: ran the four original policy test functions directly against a fresh owned replica per function (not their usual mock fixture). All four passed, covering six-employee independence, add/remove/reorder/pause/inactive continuation, empty/no-eligible pools and legacy adoption/ownership protection. Also saved unchanged settings on the real replica and asserted exact source/cursor snapshots remained unchanged. These supplemental executions are not counted as additional unique pytest cases.

Default production-mode frontend build passed. Local native browser runs additionally build with process-only VITE_API_BASE_URL=/api/v1 so the preview uses the same-origin API contract; both builds use the same application code. No production/environment-file changes or CORS/auth relaxation.

Final frontend validation: **41 passed across 6 files**, TypeScript build-mode check exit 0, scoped ESLint exit 0, both browser scripts pass Node syntax checks, all changed Python files pass Ruff, five scoped files pass Ruff format check, and git diff --check passes. The three unsupported selector options were removed before this final frontend/typecheck run. Desktop and invalid-pool mobile screenshots were visually inspected after the final browser capture.

Final browser commands (same disposable MongoDB fixture, PYTHONPATH=backend, AFS_PARTNER_MONGO_CHECK=1):

```powershell
$env:AFS_FINAL_ASSIGNMENT_BROWSER='1'; $env:AFS_ROTATION_FIX_BROWSER='1'
$env:AFS_THREE_CUSTOMER_BROWSER_CHECK='1'; $env:AFS_NEW_REGISTRATION_BROWSER_CHECK='0'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_final_rebuild.py::test_final_owner_browser_and_persisted_sources tests/api/test_auto_assignment_rotation_fix.py::test_real_rotation_browser tests/api/test_three_customer_document_fixes.py::test_three_issue_browser_flow -q -s --tb=short
# 3 passed, 339.53 seconds
$env:AFS_THREE_CUSTOMER_BROWSER_CHECK='0'; $env:AFS_NEW_REGISTRATION_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_new_customer_registration_flow.py::test_new_registration_browser_journey -q -s --tb=short
# 1 passed, 222.80 seconds
$env:AFS_INTAKE_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_document_collection_intake_move.py::test_employee_intake_move_browser -q -s --tb=short
# 1 passed, 92.48 seconds; all three widths
```

Final categories: **62 core cases, 294 non-browser workflow cases, and all 3 additional customer/intake browser cases passed** (359 distinct backend/browser cases across these files). The final intake/move rerun passed at 390, 768 and 1366 pixels in 92.48 seconds. All five deselected browser cases were separately executed successfully; final opt-in coverage has no remaining skips. Frontend: **41 passed**. No final failing assertion in those completed runs. The two core and three workflow browser deselections are reported explicitly, not counted as passes without separate execution. One recovery invocation used an incorrect intake browser flag and skipped its case; it was immediately rerun with AFS_INTAKE_BROWSER_CHECK=1. Earlier intermediate failures and fixes remain documented above. Unrelated full-repository tests and production verification were not run. Live root cause, deployed environment overrides/topology and API/worker version alignment remain **unverified**, as authorized by the user. No isolated implementation work is blocked by production access.

## 13. Exact changed-file manifest

| Full path | Necessary reason |
|---|---|
| D:/AFS crm project/backend/app/features/leads/assignment_engine.py | Centralize ordered decisions, persist exact skip/settings evidence and last committed stream assignment atomically |
| D:/AFS crm project/backend/app/features/leads/assignment_policy.py | Explain existing eligibility with fixed reason codes, preserve RBAC rules and ID semantics; compatibility wrapper for existing callers |
| D:/AFS crm project/backend/app/features/leads/assignment_status.py | Read-only Owner status using the same decision function, safe topology evidence and marked/historical queue classification |
| D:/AFS crm project/backend/app/features/leads/assignment_routes.py | Owner status endpoint, classified pending lists, history evidence allowlist and retirement of direct unconfirmed historical retry |
| D:/AFS crm project/backend/app/features/leads/auto_assignment.py | Carry new decision/reference/stream into the existing idempotent assignment audit; facade remains authoritative intake API |
| D:/AFS crm project/frontend/src/features/system_settings/pages/AutoAssignmentPage.tsx | Requested Owner redesign, saved/draft distinction, reorder, backend diagnostics, real stream status, history and explicit review |
| D:/AFS crm project/frontend/src/features/system_settings/pages/AutoAssignmentPage.test.tsx | Preserve original tests and add diagnostics/reorder/save-failure/unavailable-health/historical-filter regressions |
| D:/AFS crm project/tests/api/test_auto_assignment_final_rebuild.py | Baseline reproduction, actual API/Mongo cycles, 20-request concurrency, decision consistency, read safety, source-path coverage and browser/database postconditions |
| D:/AFS crm project/scripts/auto-assignment-final-rebuild-ui-check.mjs | Actual Owner/Fresh/Document browser integration at all three widths with real API and persisted ownership |
| D:/AFS crm project/docs/screenshots/auto-assignment-final/owner-390.png | Captured real isolated redesigned Owner page, mobile evidence |
| D:/AFS crm project/docs/screenshots/auto-assignment-final/owner-invalid-pool-390.png | Real isolated legacy duplicate-pool warning, no next-assignee fabrication and visible repair controls |
| D:/AFS crm project/docs/screenshots/auto-assignment-final/owner-768.png | Captured real isolated redesigned Owner page, tablet evidence |
| D:/AFS crm project/docs/screenshots/auto-assignment-final/owner-1366.png | Captured real isolated redesigned Owner page, desktop evidence |
| D:/AFS crm project/scripts/new-customer-registration-ui-check.mjs | Fix a reproduced browser proxy lifecycle race using native request forwarding instead of manual fetch/fulfill; preserve all actual HTTP responses, auth, application behavior and assertions |
| D:/AFS crm project/docs/AUTO_ASSIGNMENT_FINAL_REBUILD_REPORT.md | Requested consolidated investigation, evidence, limits and validation report |

## 14. Data protection and deployment prerequisites

No production database or deployed runtime configuration accessed or changed; local configuration files were inspected with secrets/connection values withheld. No employee permission definition/ID/mapping/grant, role, authentication, customer form/submission, staff intake, transfer, movement, Daily Update or unrelated module implementation changed. Tests alter only explicitly created dummy fixtures. Existing assigned/manual/transferred records are protected by the existing early preservation/CAS rules and current regression snapshots. No historical ownership reset, load balancing, automatic historical retry, deletion or backfill.

Before any separately authorized deployment: verify the actual runtime replica/mongos and transaction support; same company database/settings scope in API and worker; both processes on the intended engine version; saved ordered employee IDs; eligibility of each selected employee for the relevant product/workflow and record scope. Source creation and assignment order must not be conflated. None of those production prerequisites is claimed verified here. No deployment action is requested or performed.

No commit, push, production migration, deployment or production restart. Temporary test runner/build metadata are excluded from the final deliverable. The owned local preview is stopped after final browser checks.

