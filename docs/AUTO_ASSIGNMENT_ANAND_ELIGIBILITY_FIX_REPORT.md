# Employee login eligibility correction

11 December 2026 (IST). Starting worktree clean at 64ba879. Scope: assignment eligibility, Owner diagnostics and focused regressions.

## Proven cause and production evidence boundary

**Confirmed code defect:** assignment_policy.employee_eligibility rejected a linked active User whenever its stored primary role was not employee. The exact predicate was `login.get("role") != "employee"`, producing employee_login_required. Authentication instead calls auth.role_context.effective_user: an active customer/referral_partner User with enabled employee_access and an eligible linked employee profile can authenticate in the employee role. Authorization then resolves that same User ID to its employee profile and evaluates that employee's existing grants. Assignment incorrectly inspected the stored primary role rather than this authenticated role context.

Before implementation, an isolated real-Mongo regression successfully POSTed /auth/login with login_role=employee and then failed the eligibility assertion: **1 failed**. Dummy employee 6b1c1f1b778eed7ccd661667 linked by user_id to User 6b1c1f1b778eed7ccd661663, stored role customer, effective authenticated role employee; assignment returned eligible=false, reasons=[employee_login_required]. The IDs are deliberately different; no names, mobile matching or employee-ID-as-User-ID fallback was used.

After the first correction the same scenario passed: dummy employee 6b1c1f592a053d4d933862c8 -> User 6b1c1f592a053d4d933862c4, primary customer/effective employee; eligible=true, reasons=[], linked=true, available=true, verification=pending_verification. Later final coverage also retrieves /auth/profile using the actual access token and asserts its exact User ID and employee role. Session tokens, credentials, full user documents and customer records are not included in this report.

**Anand's production root cause remains UNVERIFIED.** The supplied screenshots show that a working employee session and the diagnostic message coexist. They do not reveal his User ID, primary role, employee_access state or live linkage. No approved read-only production identity connection is available; no production customer/application records, employee metadata, secrets or database credentials were requested or accessed. This fix proves the underlying general code defect using dummy data; it does not claim Anand's deployed account has been examined or repaired.

## Implementation and identity safety

The eligibility policy now validates the exact employee.user_id link, checks the existing User lifecycle/deletion state, resolves the **existing effective_user(db, user, "employee")** context and passes that resolved identity to the unchanged PermissionEngine. No role union, new permission, identity rewrite or fallback association is introduced. Active primary employee accounts continue to work. Both customer and referral_partner memberships use their existing enabled employee_access; disabled membership is specifically identified.

A unique nondeleted employee profile must map back to the same User ID and the selected employee ID. Missing/dangling links report login_not_linked; multiple profiles/noncanonical mappings report employee_identity_conflict and fail closed. Another person's credentials or grants are never borrowed. The fix does not automatically repair database linkage. Inactive employees report employee_inactive without the misleading employee_login_required reason; unavailable role context reports employee_role_unavailable. Deleted/disabled User accounts remain blocked. No password/hash/token/session contents are exposed in diagnostics.

Verification is read independently from employee.onboarding.status. The existing auth.role_context/effective authorization path does not gate active authorized employees on pending profile verification, matching the screenshot banner. Therefore pending_verification is informational here; it does not grant access or bypass any real eligibility condition. Existing activation/onboarding rules are unchanged.

The same policy result already feeds AssignmentEngine.decision and the read-only Owner status endpoint; no parallel evaluator or status-only workaround was added. Diagnostics carry only employee ID, linked User ID, booleans for employee active/login linked/login available, verification status, eligibility and specific reason codes. Login availability denotes authoritative account/employee-role availability, not a live password/OTP challenge or proof of a currently open session. Owner UI displays these fields separately from Fresh and Document eligibility. Existing product-module, workflow, customer-view and branch/department permission checks remain intact.

One shared saved employee pool and two independent cursors remain unchanged. No sorting, reset, workload rebalance, historical retry or ownership update is introduced. Transaction/source/mirror/cursor/audit/idempotency code is unchanged. The existing duplicate-pool and ambiguous-legacy-cursor guards are exercised by the core regressions.

## Focused regression coverage

New real-Mongo cases cover a working employee login/profile with pending verification; missing/dangling linkage; disabled User; disabled employee membership; inactive employee; ambiguous linkage; unavailable employee role; missing customer-view access; separate Fresh/Document workflow denies; product-module deny; branch and department restrictions. For each negative case, the Owner API's exact candidate decision equals the skip evidence persisted by the actual source allocator. Existing employee/User/grant documents are snapshot-checked after status and allocation.

Both shared-identity primary roles (customer and referral_partner) create seven Fresh Leads and seven Customer applications through actual APIs, interleaved, and verify A-B-A-B-A-B-A independently. Another fourteen concurrent requests (seven per stream) bring each stream to fourteen correct committed turns. Eight replays of an existing application request produce one source identity and consume zero additional turns. All first fourteen source documents and permission catalogs/roles/mappings/grants remain unchanged.

The actual Owner browser journey is reused with a multi-role dummy Anand and primary-employee dummy Lucky. At 390/768/1366 pixels it checks linked/available account metadata, separate pending verification, both workflow eligibilities and absence of Employee login required; verifies persisted seven-per-stream assignments, duplicate-pool repair, reorder/pause/resume, scoped ineligibility, preview/cancel of historical intake, and creation of three more records per stream. Final Mongo checks retain the original assigned sources/historical row/grants and validate ten assignments per stream. Identity mode does not overwrite the previous task's screenshot artifacts.

## Test execution and intermediate failures

Initial regression: 1 failed as expected against the old primary-role predicate; successful authentication was checked before the failing eligibility assertion. First correction: 1 passed. Expanded first run: 13 passed / 1 failed / 1 browser deselected. The failure was a new test fixture using branch_id instead of the existing RolePermission.branch_ids list, which did not restrict anything. Corrected the fixture to branch_ids, without changing permissions implementation or weakening assertions. Rerun: 14 passed / 1 browser deselected. Added explicit department and unavailable-role coverage, and authenticated profile assertions for the complete final run.

Final new identity module: **17 passed, 0 skipped/deselected, 171.50 seconds**. Includes 16 real-Mongo identity/state/access/rotation cases and one actual three-width browser journey. Supplemental exact identity-comparison rerun: **1 passed, 7.92 seconds** (overlaps the 17; not an extra unique case). The log-redirection PowerShell wrapper reports native stderr warnings as NativeCommandError; the captured pytest summary is 17 passed with no failing tests. The subsequent comparison run captured combined output via Python subprocess and returned exit 0.

Existing identity/transfer/assignment-consistency/employee-action modules: **36 passed, 81.54 seconds**. Identity integration uses its disposable pin_mongo databases on a fixture-owned loopback replica. Existing transfer replica fixtures also own their local instances. Other original unit/API cases retain their repository fixtures; they are not represented as new real-Mongo integrity proof.

Frontend: **43 passed across 6 files**, 36.40 seconds; TypeScript build-mode check exit 0; scoped ESLint exit 0. Final Vite production-mode build: **578 modules, passed, 18.87 seconds**, process-only VITE_API_BASE_URL=/api/v1 for isolated same-origin browser forwarding. No environment file, authentication/CORS configuration or production build deployment changed. Ruff lint and format checks and Node browser-script syntax checks passed. Existing core suite: **60 passed, 2 browser cases deselected, 475.41 seconds**. No core failure. Those two original browser test entries were not run in this batch; the new identity browser separately calls the existing redesigned Owner journey with additional identity assertions. The legacy rotation browser entry was not rerun in this task. Do not interpret the deselections as two additional passes.

Actual browser persistence evidence: dummy pool [6b1c215ceb62808e11c9b73f, 6b1c215deb62808e11c9b74c], both final cursors=10, historical owner unchanged. All 390/768/1366 assertions passed. Seven assignments were seeded and verified per stream, and each viewport created one further source per stream; the final persisted pattern is A-B repeated five times independently. Existing upstream pytest deprecation and Vite dependency-annotation/large-bundle warnings are reported as warnings, not suppressed.

## Sanitized identity comparison and before/after decisions

The final authenticated-profile comparison rerun uses these exact dummy identities (different fixture from the rotation tables):

| Dummy | Employee ID | Linked User ID | Stored/effective role | Employee / login | Verification | Fresh result |
|---|---|---|---|---|---|---|
| A | 6b1c218920d6b5713015c2a7 | 6b1c218920d6b5713015c2a3 | customer / employee | active / linked and available | pending_verification | eligible, no reasons |
| B | 6b1c218a20d6b5713015c2b4 | 6b1c218a20d6b5713015c2b0 | employee / employee | active / linked and available | not_recorded | eligible, no reasons |

A successfully authenticated using its existing employee credential context and retrieved its employee profile with the exact User ID. This is isolated proof, not production last-login metadata. Separate API status/allocation assertions in the matrix confirm both workflow results and existing scope requirements.

| Condition | Before / after or final specific reason |
|---|---|
| Valid enabled shared employee membership | Before: employee_login_required. After: eligible when existing grants permit |
| Pending verification and working authorized employee identity | Eligible; verification shown separately |
| No linked User / dangling User ID | login_not_linked |
| Disabled/deleted User lifecycle | login_unavailable (disabled lifecycle explicitly tested) |
| Disabled shared employee membership | employee_access_disabled |
| Inactive employee | employee_inactive; no misleading login-required reason |
| Ambiguous/noncanonical employee/User mapping | employee_identity_conflict; no automatic remapping |
| Unavailable employee role context | employee_role_unavailable |
| Missing customer view | Fresh eligible; application intake customer_view_required |
| Missing Fresh view | fresh_view_required; Document eligible |
| Missing Document view | document_collection_view_required; Fresh eligible |
| Missing product access or out-of-scope branch/department grant | product_module_view_required for the evaluated scope |

## Persisted dummy rotation evidence

Primary role **customer**: A employee `6b1c213ceb62808e11c9b567` links to User `6b1c213ceb62808e11c9b563`; B employee `6b1c213ceb62808e11c9b574`. Both effective employee identities retain their original grants.

| Stream | Sequence | Source ID | Employee | Receipt |
|---|---:|---|---|---|
| leads | 1 | 6b1c213eeb62808e11c9b594 | A | atomic:6b1c213eeb62808e11c9b597 |
| leads | 2 | 6b1c213eeb62808e11c9b5a0 | B | atomic:6b1c213eeb62808e11c9b5a3 |
| leads | 3 | 6b1c213feb62808e11c9b5ac | A | atomic:6b1c213feb62808e11c9b5af |
| leads | 4 | 6b1c213feb62808e11c9b5b8 | B | atomic:6b1c213feb62808e11c9b5bb |
| leads | 5 | 6b1c213feb62808e11c9b5c4 | A | atomic:6b1c213feb62808e11c9b5c7 |
| leads | 6 | 6b1c213feb62808e11c9b5d0 | B | atomic:6b1c213feb62808e11c9b5d3 |
| leads | 7 | 6b1c2140eb62808e11c9b5dc | A | atomic:6b1c2140eb62808e11c9b5df |
| applications | -1 | 6b1c213eeb62808e11c9b59d | A | atomic:6b1c213eeb62808e11c9b59f |
| applications | -2 | 6b1c213feb62808e11c9b5a9 | B | atomic:6b1c213feb62808e11c9b5ab |
| applications | -3 | 6b1c213feb62808e11c9b5b5 | A | atomic:6b1c213feb62808e11c9b5b7 |
| applications | -4 | 6b1c213feb62808e11c9b5c1 | B | atomic:6b1c213feb62808e11c9b5c3 |
| applications | -5 | 6b1c213feb62808e11c9b5cd | A | atomic:6b1c213feb62808e11c9b5cf |
| applications | -6 | 6b1c2140eb62808e11c9b5d9 | B | atomic:6b1c2140eb62808e11c9b5db |
| applications | -7 | 6b1c2140eb62808e11c9b5e5 | A | atomic:6b1c2140eb62808e11c9b5e7 |

Primary role **referral_partner**: A employee `6b1c214beb62808e11c9b653` links to User `6b1c214beb62808e11c9b64f`; B employee `6b1c214beb62808e11c9b660`. Both effective employee identities retain their original grants.

| Stream | Sequence | Source ID | Employee | Receipt |
|---|---:|---|---|---|
| leads | 1 | 6b1c214eeb62808e11c9b680 | A | atomic:6b1c214eeb62808e11c9b683 |
| leads | 2 | 6b1c214eeb62808e11c9b68c | B | atomic:6b1c214eeb62808e11c9b68f |
| leads | 3 | 6b1c214eeb62808e11c9b698 | A | atomic:6b1c214eeb62808e11c9b69b |
| leads | 4 | 6b1c214feb62808e11c9b6a4 | B | atomic:6b1c214feb62808e11c9b6a7 |
| leads | 5 | 6b1c214feb62808e11c9b6b0 | A | atomic:6b1c214feb62808e11c9b6b3 |
| leads | 6 | 6b1c214feb62808e11c9b6bc | B | atomic:6b1c214feb62808e11c9b6bf |
| leads | 7 | 6b1c2150eb62808e11c9b6c8 | A | atomic:6b1c2150eb62808e11c9b6cb |
| applications | -1 | 6b1c214eeb62808e11c9b689 | A | atomic:6b1c214eeb62808e11c9b68b |
| applications | -2 | 6b1c214eeb62808e11c9b695 | B | atomic:6b1c214eeb62808e11c9b697 |
| applications | -3 | 6b1c214eeb62808e11c9b6a1 | A | atomic:6b1c214eeb62808e11c9b6a3 |
| applications | -4 | 6b1c214feb62808e11c9b6ad | B | atomic:6b1c214feb62808e11c9b6af |
| applications | -5 | 6b1c214feb62808e11c9b6b9 | A | atomic:6b1c214feb62808e11c9b6bb |
| applications | -6 | 6b1c214feb62808e11c9b6c5 | B | atomic:6b1c214feb62808e11c9b6c7 |
| applications | -7 | 6b1c2150eb62808e11c9b6d1 | A | atomic:6b1c2150eb62808e11c9b6d3 |

## Final commands and outcome categories

Backend cwd D:/AFS crm project, PYTHONPATH=backend, Python backend/.venv/Scripts/python.exe -X utf8. All integrity data is disposable and loopback-only.

```powershell
$env:AFS_PARTNER_MONGO_CHECK='1'
$env:AFS_EMPLOYEE_IDENTITY_BROWSER='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_auto_assignment_employee_identity.py -q -s --tb=short
# 17 passed, including the real browser
$env:AFS_ROTATION_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py tests/api/test_auto_assignment_redesign.py tests/api/test_auto_assignment_rotation_fix.py tests/api/test_auto_assignment_final_rebuild.py -k 'not browser' -q --tb=short --durations=5
# 60 passed, 2 deselected
```

The additional 36-case run used Python orchestration to start partner_replica_db.__wrapped__(), set AFS_PIN_TEST_MONGO_URI to its owned ephemeral replica, execute pytest -c backend/pyproject.toml on test_identity_access_batch.py, test_employee_transfers.py, test_assignment_consistency.py and test_employee_action_permissions.py, then close the replica fixture. No production/configured database URI was used or logged. Actual employee-transfer tests use their existing owned real-Mongo fixtures. The full unrelated repository suite was not run.

Frontend cwd frontend, using repository-cached Node 22:

```text
node node_modules/vitest/vitest.mjs run src/features/system_settings/pages/AutoAssignmentPage.test.tsx src/features/customer/pages/StaffAddCustomer.test.tsx src/features/leads/pages --maxWorkers=2
node node_modules/typescript/bin/tsc -b --noEmit
node node_modules/eslint/bin/eslint.js src/features/system_settings/pages/AutoAssignmentPage.tsx src/features/system_settings/pages/AutoAssignmentPage.test.tsx
node node_modules/vite/bin/vite.js build
```

Build uses the process-only VITE_API_BASE_URL=/api/v1 for the local browser preview. Ruff check/format --check cover both changed Python files; node --check covers the changed browser script; git diff --check passes.

**Passed:** 113 distinct backend/browser pytest cases across the selected files (17 + 60 + 36), and 43 frontend cases. **Final failed tests:** 0. **Final new-module skips:** 0. **Deselected:** two original core browser entries, explained above. **Blocked isolated work:** none. **Unverified:** Anand's live User/linkage/account state, deployed version and production behavior. **Not performed:** production reads/writes, commit, push, deployment or service restart. The supplemental comparison rerun overlaps one of the 17 cases and is not added to the unique total.

## Exact changed-file manifest

| File | Reason |
|---|---|
| backend/app/features/leads/assignment_policy.py | Use canonical employee role context; exact bidirectional link safety and specific reasons; minimal identity/verification metadata |
| frontend/src/features/system_settings/pages/AutoAssignmentPage.tsx | Display linked/available login and verification separately; accurate reason labels |
| frontend/src/features/system_settings/pages/AutoAssignmentPage.test.tsx | Linked pending-verification and disabled-login display regressions; existing tests retained |
| tests/api/test_auto_assignment_employee_identity.py | Real Mongo login/profile, identity/state/access matrix, two seven-per-stream cycles, concurrency/replay/preservation and actual browser |
| scripts/auto-assignment-final-rebuild-ui-check.mjs | Opt-in shared-identity browser assertions and preserve prior screenshots in this mode |
| docs/AUTO_ASSIGNMENT_ANAND_ELIGIBILITY_FIX_REPORT.md | Requested consolidated root cause, evidence, manifest, validation and limits |

## Safety and remaining limits

No production connection, customer/application record access, production data mutation, employee permission/role/grant change, onboarding/authentication workflow change, historical assignment reset or reassignment. No manual-assignment, transfer, Daily Update, customer registration/submission or unrelated module implementation changes. Test mutations affect only disposable dummy fixtures. All owned local test services are stopped after testing; generated TypeScript metadata and temporary logs are excluded from the final changes.

No commit, push, deployment, production migration or service restart. Those actions remain unperformed pending the user's separate explicit approval. Live metadata and deployed behavior remain unverified; approval or credentials are not requested for this local implementation.
