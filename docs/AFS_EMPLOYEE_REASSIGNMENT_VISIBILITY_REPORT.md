# Employee reassignment and record visibility

23 December 2026. **Reassignment fix implemented and verified with isolated data. One pre-existing grouping regression remains; the wider suite is not entirely green.** Development changes only; no commit, push, deployment, production restart, migration or production record access.

## Root cause and evidence

The application has canonical customer ownership in addition to denormalized assignment fields. Employee queries resolve canonical ownership; changing only `applications.assigned_to` cannot change their visibility reliably.

Two confirmed write-path defects:

1. Owner bulk assignment wrote the selected application's `assigned_to` and a small set of mirrors, but did not update `customers.primary_employee_id` or `users.registration_primary_employee_id`. The transactional ownership service was bypassed.
2. Individual application, linked lead and loan-case Owner reassignment only used canonical ownership when `customer_id` was present. Registration-only accounts, and records whose existing profile was discoverable through `user_id`, fell into older raw-field assignment paths.

Read-side evidence: `CustomerOwnership.employee_scope`, `CustomerOwnedRead._ownership_scope` and `OwnershipReadBatch` use the primary owner. Document Collection uses that employee scope before grouping; some aggregation/filter operations use stored assignment mirrors. This explains how stored/display assignment and actual employee visibility could diverge. GET ownership reuse is request-local, not a persistent cross-login cache.

Reproduction used fictional identities on disposable MongoDB replica sets. The exact original `assign_application` and bulk `execute` methods were loaded from Git HEAD into memory, without changing working-tree files. Three cases failed the canonical-owner assertion after the write reported success: individual without profile, bulk without profile, and bulk with profile. Individual with profile passed. The corrected first four scenarios all passed, including two successive reassignments and old/new/third employee detail/list access.

**Production limitation:** the supplied application/customer identifiers were not queried. The code defects and isolated reproduction are confirmed; the specific production record's stored state and deployed version remain unverified.

## Existing architecture and retained boundaries

| Record/view | Existing ownership contract |
|---|---|
| Profiled customer | `customers.primary_employee_id`, with `assignment_version` |
| Customer registration before profile | `users.registration_primary_employee_id`, with `registration_assignment_version` |
| Applications and linked leads | `assigned_to` mirrors canonical ownership, except explicit employee work transfers |
| Loan workflow | Follows linked application's employee ownership |
| Insurance workflow | Advisor ownership remains independent; not mirrored to employee ID |
| Linked Daily Follow-up | Follows the existing live application/customer assignment rules; standalone records remain independent |
| Employee transfers | Existing immediate reassignment and save-to-accept lifecycle; historical participant access remains governed by existing rules |
| Registered Customers | Existing Owner-only access remains unchanged |

Automatic assignment already establishes the canonical subject and consumes the appropriate independent rotation slot. This patch does not change rotation selection, eligibility calculations, pool ordering, cursor behavior or transfer lifecycle.

There is no tenant discriminator on the inspected User/Employee/Customer assignment models: this is the existing company/database-scoped architecture, with RBAC and employee record scopes. No new multi-tenant system or permission grants were added. An additional tenant-deployment isolation claim would require deployment-specific evidence and tests.

## Implementation

- Reuse `subject_for_record` for individual Owner application, linked lead and loan-case assignment. It resolves exact foreign keys and the existing registration identity; it does not match names or mobile numbers or create a customer.
- Use the existing canonical `reassign` transaction and mirrors for linked Owner bulk assignment. Preview captures the subject ID, kind and assignment version. Confirmation checks record version, prior raw assignment, subject identity and canonical revision. Missing canonical fences on an older preview require a new preview rather than a raw-only fallback.
- Keep canonical update, relevant mirrors, existing bulk receipt, audit and notification delivery in the same MongoDB transaction. Audit/mirror failures abort the operation. Existing receipt IDs protect confirmed-request retries; transaction retry handles write conflicts. A bulk selection still reports per-record outcomes; it is not a new all-or-nothing multi-customer batch API.
- Preserve canonical provenance instead of replacing it with a bulk display-only origin. Existing canonical mirror rules determine which linked applications, leads, loan workflows and Daily Follow-up records follow the customer. Deleted records and independent insurance advisors are not reassigned.
- Do not skip a partially inconsistent record merely because its raw application field already equals the target. A new confirmed Owner reassignment can repair this state without backfill or new records.
- Validate employee ID shape and active employee/login state before canonical writes, including same-target requests. Keep the existing Owner self-assignment identity exception for linked leads.
- After the individual assignment API succeeds, invoke the embedded form's existing `onApplicationSaved` callback. This reloads its parent Document Collection list. Failure does not invoke that callback or show success. Existing route/list fetches and count queries remain authoritative; no optimistic display-name substitution or cross-session cache was added.

No schemas, collections, indexes, API payloads, roles, permission definitions, OTP/login flows, financial states or documents were changed.

## Files changed

| File | Reason |
|---|---|
| `backend/app/features/customer/ownership.py` | Safe invalid/inactive target rejection before canonical reassignment |
| `backend/app/features/customer/service.py` | Resolve both profile and registration subjects for Owner application assignment |
| `backend/app/features/leads/service.py` | Resolve linked subjects inside the existing lead-assignment transaction |
| `backend/app/features/loan_management/service.py` | Resolve existing subject for Owner loan-case assignment |
| `backend/app/features/leads/bulk_assignment.py` | Canonical preview fence, atomic ownership/mirrors/receipt delivery, stale-preview protection and partial-write repair |
| `frontend/src/features/customer/pages/StaffApplicationDetailsPage.tsx` | Notify the parent list after successful assignment |
| `frontend/src/features/customer/pages/StaffApplicationDetailsPage.test.tsx` | Success/failure parent-refresh regressions |
| `tests/api/test_reassignment_visibility_fix.py` | Real MongoDB ownership, visibility, history, failure and concurrency scenarios |
| `tests/api/test_reassignment_visibility_browser.py` | Disposable local API/DB browser fixture |
| `scripts/reassignment-visibility-ui-check.mjs` | Owner and three employee Chrome sessions against local APIs |
| `docs/AFS_EMPLOYEE_REASSIGNMENT_VISIBILITY_REPORT.md` | This report |

The initial working tree was clean. No pre-existing modifications were overwritten. Generated TypeScript incremental metadata is restored after checks; test diagnostics/screenshots stay in ignored cache directories.

## Validation

| Executed check | Final result |
|---|---|
| Expanded backend regression, including real MongoDB rotation checks | **79 passed, 1 failed, 1 skipped**, 236.75 seconds |
| Dedicated reassignment scenarios included in that run | **21 passed**; no dedicated reassignment failure |
| Additional direct My Leads/active Loan Management list verification | **3 passed**, 18 deselected, 38.52 seconds; overlaps three scenarios above with stronger list assertions |
| Actual Chrome/local API/MongoDB browser test | **1 passed**, 56.00 seconds; **2 complete viewport journeys**, 390px and 1366px |
| Frontend assignment/detail regressions | **13 passed**, three files, 15.25 seconds |
| Frontend Document Collection, Leads and Daily Update list/search/filter regressions | **35 passed**, three files, 17.53 seconds |
| Frontend total | **48 passed across six files**, no failures |
| TypeScript (`tsc -b --noEmit`) | Passed, exit 0 |
| Ruff on all changed Python files | Passed |
| Frontend ESLint | Passed, zero errors and eight existing warnings |
| Local production frontend build | Passed, 16.36 seconds; bundle-size advisory warnings |
| Final `git diff --check` | Passed |

The one skipped check is the older opt-in redesigned auto-assignment settings browser test (`AFS_FINAL_ASSIGNMENT_BROWSER`); it is not this task's Chrome reassignment test. The four previously skipped disposable MongoDB rotation checks were explicitly enabled in the final run with `AFS_ROTATION_MONGO_CHECK=1` and passed. The failure is the unchanged grouped-pagination regression below. Earlier development runs exposed an invalid-ID guard gap and an incorrect Top-up date fixture; both were corrected and pass in the final run. Existing assertions were not weakened.

The dedicated tests include invalid/missing/inactive/disabled targets, unauthorized employee/customer callers, rollback after mirror writes, idempotent confirmation retry, concurrent previews, rejection of previews lacking canonical fences, recovery from legacy partial writes, linked leads and loan cases, new intake after reassignment, and **normal, Re-Eligible, Rejected, Disbursed and Top-up Daily Follow-up views with badge counts/history preservation**. Existing regressions cover conflicting identity rollback, legacy ownership, automatic rotation, employee transfers and independent insurance advisor visibility. Two successive reassignments preserve the previous/new employee audit sequence, IDs and the single consumed intake rotation slot. The browser checks actual Owner mutation, old employee denial, new employee access, another reassignment to a third employee, full refresh/search, and a simulated failed request that leaves ownership unchanged.

### Reproduction commands and artifacts

Backend execution used process-only `PYTHONPATH=backend;tests/api`, `AFS_PARTNER_MONGO_CHECK=1` and `AFS_ROTATION_MONGO_CHECK=1`, with `backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml -q -n 3 --tb=short -rs` and these files:

```text
tests/api/test_reassignment_visibility_fix.py
tests/api/test_customer_primary_ownership.py
tests/api/test_assignment_consistency.py
tests/api/test_assignment_existing_contracts.py
tests/api/test_loan_management_visibility.py
tests/api/test_insurance_employee_visibility.py
tests/api/test_auto_assignment_final_rebuild.py
tests/api/test_independent_assignment_rotation.py
```

Browser execution additionally sets `AFS_REASSIGN_BROWSER_CHECK=1` and runs `tests/api/test_reassignment_visibility_browser.py`. Frontend execution runs Vitest on `StaffApplicationDetailsPage.test.tsx`, `BulkAssignmentModal.test.tsx`, `CustomerBulkAssignment.test.tsx`, `DocumentCollectionPage.test.tsx`, `LeadListPage.test.tsx` and `DailyOperations.test.tsx`, plus TypeScript and ESLint. Vite builds locally; its API-origin override exists only in the build process, not in an environment file.

Ignored diagnostics: `frontend/node_modules/.cache/whatsapp-tab-fix/reassignment-validated.log`, `reassignment-linked-final.log`, `reassignment-browser-v4.log`, `reassignment-frontend-complete.log`, `reassignment-list-regression.log`, `reassignment-ts-complete.log`, `reassignment-lint.log`, `reassignment-build.log`, and the original-method reproduction logs. Browser JSON/screenshots are in `frontend/node_modules/.cache/reassignment-visibility/`. These are disposable test artifacts, not production evidence.

### Existing unrelated regression

`tests/api/test_assignment_existing_contracts.py::test_grouped_http_records_empty_pagination_filters_and_counts` expects two groups, but receives one. Its synthetic extra application has `customer_id=None` while retaining the same `user_id` as an existing profile, and the existing identity-aware grouping merges it with that customer. The same failure was reproduced with the original assignment methods loaded from HEAD: 1 failed, 7 deselected. No assignment mutation is executed in that scenario. This patch changes neither the grouping implementation nor its assertions. The wider regression suite therefore cannot be reported as completely green.

### Browser boundaries

Chrome uses fictional test accounts, the production frontend bundle and real local API/database operations. Every API URL is redirected to the disposable server; external traffic is blocked. A harness-only CORS proxy handles the production bundle's configured API origin. The disposable app alone has a test endpoint resetting the fake Redis login bucket between independent login journeys; production throttling and authentication are unchanged. A simulated 409 checks that an assignment error preserves the previous owner. No real production session or record is used.

## Deployment, recovery and limitations

- No migration, index operation or automatic reconciliation is required. Existing IDs and history remain intact. The fix applies on normal writes; it does not retroactively choose an owner for every ambiguous historical graph.
- An existing display-only partial write can be corrected through a fresh Owner reassignment preview/confirmation, even when the raw selected field already names the requested employee. Historical preview receipts remain idempotent; use a fresh preview for a new operation.
- Conflicting customer references fail closed through the existing ownership validation. Inspect/review those records through authorized workflows; do not infer ownership from names or phone numbers.
- The transaction-capable MongoDB topology required by the existing canonical ownership service is still required. There is no unsafe partial-write fallback for canonical bulk assignment.
- No deployment was performed. A code rollback is a normal deployment of the prior version; no data rollback script is supplied or run. Legitimate completed ownership changes must not be reversed by a blanket database rollback.
- There is no push channel forcing another employee's already-open page to change immediately. Their next normal fetch, route navigation or browser refresh receives the updated backend scope; active API access is checked by the server.
- Production-specific root cause, cross-deployment tenancy and every possible module/status/browser combination are not asserted from isolated tests. The pre-existing grouping failure remains outstanding.
- A real backend network-timeout injection, simultaneous employee-transfer-versus-Owner stress test, and disabling an employee concurrently with reassignment were not separately exercised. Transaction rollback, stale confirmations, simultaneous Owner confirmations and existing transfer regressions were exercised. Manual reassignment continues to respect the existing RBAC boundaries; no permission is granted to make a recipient's otherwise unauthorized module visible.
