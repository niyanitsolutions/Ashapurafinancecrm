# Document Collection: Add Customer, Submission, Movement and Transfer

Validated locally on **11 December 2026 (IST)**. Starting worktree was clean at `98fcb91` on `main`. The preceding assignment's files/report were already committed and were not overwritten.

## Implementation and business rules

- **Add Customer:** The new button sits beside the unchanged Create Lead button. It opens the existing Customer Portal product picker in an authorized employee context. Available loan products come from the same `CustomerService.list_active_products` service. Product fields, labels, conditional visibility, repeatable groups and validation use the existing form definition and `ProductSchemaForm`/`RepeatableGroupsForm`; no product definition or portal field was changed.
- Saving creates a **Draft**, never Submitted. Required form/profile validation runs before identity creation. Documents are uploaded/reviewed in the existing application details interface through the existing secure upload/confirmation services. This is a deliberate two-step flow: save the Draft, then upload/review documents; Add Customer does not duplicate the document-upload system.
- Employees create records owned by their own active employee account. Owner chooses an active employee. This is manual intake and consumes no auto-assignment turn. Existing customer accounts/profiles are reused only under existing scope and identity checks; conflicting names or inaccessible existing profiles require review. A new staff-entered contact is not falsely marked verified and uses the existing staff-account posture (random password, password change required).
- **Mark as Submitted:** A separate confirmation invokes the canonical submission service, including mandatory field/document validation, profile creation when applicable, and existing case processing. The authoritative application status, customer-facing response and Document Collection status all use the same application. Audit/updated-by identify the actual employee. Staff submission does not manufacture a customer activity timestamp or customer-authored lead timeline event. Invalid submissions retain Draft status and display the validation error.
- **Move to Daily Update:** Separate confirmation accepts eligible Draft or Submitted loan applications. It never submits, creates a customer profile, uploads/copies files, runs submission processing, or sends a customer-submission notification. Closed/moved-to-management applications remain subject to the existing management workflow. An existing generic linked-follow-up caller can still explicitly require submission; the dedicated Move endpoint no longer forces it.
- Movement uses the existing canonical `working_key=application:<id>` Daily Follow-up record and its history. The `document_collection_moved` history source is the movement marker; active Document Collection's grouped query excludes it. No new application is fabricated, and no application status or answer/document data changes. A successful first move advances application version solely as a concurrency fence. Existing linked workspaces receive the marker once; repeated moves do not append duplicate movement history.
- **Daily Update:** Moved records use existing filtering, follow-up status, bank, remarks, dates, Edit/save and history. View opens the original staff application details. Below the existing Edit form, the same details/document component displays the original application and secure document links. The Daily form and application correction form are separate; saving Daily fields does not write application answers.
- **Transfer:** The existing service, eligibility endpoint, selection controls, confirmation, bulk/single operations and transfer history remain authoritative. The missing Draft case was an unnecessary Customer-profile prerequisite: a real assigned application can precede profile creation. Such Drafts now validate their exact active customer account without inventing a profile. Both Draft and Submitted eligible loan applications use the same transfer path. Multi-application groups expose exact application transfers when expanded, including existing bulk selection; no ambiguous whole-profile transfer is introduced.

**Draft** means an application has not explicitly been submitted, even with all documents present. **Submitted** requires explicit customer or employee submission and canonical validation. **Moved** is a workspace transition independent of either application status.

## Data integrity, security and persistence

Intake validates before writes and uses a Mongo transaction for account/profile, canonical application identifiers, initial manual assignment/audit and saved answers. Existing PAN/Aadhaar profile encryption is retained. A unique existing application `creation_key`, namespaced by employee and request UUID, protects uncertain responses and concurrent retries. The frontend retains that UUID in the current user's session storage until success; no customer details/documents are stored there.

Movement retains exact application/customer/lead IDs and original document references. New linked-row creation and its history/audit are transactional. Existing workspace movement atomically appends history and advances versions. An application ownership/version compare-and-set prevents an in-flight transfer or edit from committing stale ownership into the Daily workspace. Transaction failures roll back the movement; the original remains in active Document Collection. Canonical working/import-key uniqueness prevents duplicate Daily records. Existing lead-workspace binding remains safely retryable through the same exact application relationship.

No new collection, persisted schema field, permission, index or migration was introduced. Existing account, Customer, Application, Daily Follow-up, audit/history, creation-key and version fields are reused. A transaction-capable Mongo deployment is required, consistent with existing linked-workspace and transfer operations; there is no unsafe partial-write fallback.

New endpoints, under the existing API prefix:

| Endpoint | Purpose / authorization |
| --- | --- |
| GET /staff-customer-intake/products | Existing portal loan availability; staff role, Customer Create/View and Leads Create grants. |
| POST /staff-customer-intake | Validated contact, product ID, form/profile values, request UUID and Owner's optional employee selection; same grants and existing identity visibility. |
| POST /applications/{id}/staff-submit | Staff role, Customer Edit/View, Leads View and exact assigned-application scope; transaction and canonical submission validation. |

The existing POST `/daily-operations/move-to-daily-update` keeps its request shape but no longer forces `require_submitted`. It preserves Daily Create, Leads View, Customer View and source ownership checks. Existing customer self-service endpoints and authentication requirements remain intact.

## Supported limits

Registration-only accounts have no Application, Lead, employee assignment or transfer history root. Their existing list rows therefore remain non-transferable, with no artificial lead/application. Safely supporting that case would require an explicit account-ownership relationship and corresponding integration into the existing scoped transfer/history model; it cannot be accomplished by an honest UI-only checkbox.

The existing transfer system remains restricted to eligible loan-intake graphs. Insurance records, unreleased partner referrals, closed/management records, inconsistent linkage and ambiguous multi-application lead graphs retain existing restrictions and Owner-review behavior. Those authorization/business boundaries were not broadened. Add Customer targets the assignment's available loan products; it does not add another insurance workflow.

The active grouped Document Collection query is the movement boundary. Existing independent tab-badge/legacy intake count semantics were not redesigned. Existing archived-workspace review rules are preserved; there is no automatic unarchive or new workspace for an archived canonical key.

## Exact changed-file manifest

Paths are absolute under the shared workspace. This is the complete final manifest; generated TypeScript cache is excluded because it was restored to its starting bytes.

| Full path | Reason / requirement |
| --- | --- |
| D:/AFS crm project/backend/app/features/customer/router.py | Register the narrowly scoped employee intake/submission routes (A/B). |
| D:/AFS crm project/backend/app/features/customer/service.py | Reuse submission validation/profile/case logic while recording the real employee actor and preserving customer activity timestamps (B). |
| D:/AFS crm project/backend/app/features/customer/staff_intake.py | Authorized transactional employee intake, portal product availability and explicit staff submission (A/B). |
| D:/AFS crm project/backend/app/features/daily_operations/linked.py | Independent, idempotent movement; pending-profile contact fallback; history marker and ownership/version fence (B/C). |
| D:/AFS crm project/backend/app/features/daily_operations/router.py | Remove the forced submission condition from the explicit Move endpoint (B). |
| D:/AFS crm project/backend/app/features/employee_transfers/service.py | Allow real profile-pending Draft applications after exact account verification; retain existing transfer graph and ownership checks (E). |
| D:/AFS crm project/backend/app/features/leads/document_collection.py | Exclude explicitly moved application records from active grouped results and totals (C). |
| D:/AFS crm project/frontend/src/features/customer/applicationProfile.tsx | Employee-specific explanatory copy in the existing shared profile fields; customer default unchanged (A). |
| D:/AFS crm project/frontend/src/features/customer/pages/ProductSelectionPage.tsx | Optional employee selection context on the existing portal product picker (A). |
| D:/AFS crm project/frontend/src/features/customer/pages/StaffAddCustomer.tsx | Employee intake context using shared product picker, schema field/group renderer and profile fields (A). |
| D:/AFS crm project/frontend/src/features/customer/pages/StaffAddCustomer.test.tsx | Verify schema reuse and stable retry key on an uncertain response (A). |
| D:/AFS crm project/frontend/src/features/customer/pages/StaffApplicationDetailsPage.tsx | Confirmed explicit submission, status refresh, one Move action and optional workspace-action suppression in Daily Update (B/D). |
| D:/AFS crm project/frontend/src/features/daily_operations/DailyOperationsPage.tsx | Original application View and details/documents below the unchanged Daily Edit form (D). |
| D:/AFS crm project/frontend/src/features/daily_operations/OpenLinkedFollowUp.tsx | Independent confirmed Move with duplicate-click protection (B/C). |
| D:/AFS crm project/frontend/src/features/daily_operations/OpenLinkedFollowUp.test.tsx | Verify confirmation and movement request without a submission flag (B/C). |
| D:/AFS crm project/frontend/src/features/leads/components/MoveApplicationToLoanManagementModal.tsx | Remove the Draft-only submission gate from the existing Update/Move modal (B). |
| D:/AFS crm project/frontend/src/features/leads/components/MoveApplicationToLoanManagementModal.test.tsx | Assert the newly requested Draft behavior and confirmation, retaining existing checks (B). |
| D:/AFS crm project/frontend/src/features/leads/pages/DocumentCollectionPage.tsx | Add Customer beside Create Lead and refresh/open the saved draft in the existing details modal (A). |
| D:/AFS crm project/scripts/document-collection-intake-move-ui-check.mjs | Actual local API browser journey at 390/768/1366px, including mixed transfer and uploaded-byte retrieval (A-E). |
| D:/AFS crm project/tests/api/test_document_collection_intake_move.py | Isolated replica-set API, transaction/concurrency/failure/ownership/transfer and browser tests (A-E). |
| D:/AFS crm project/tests/api/test_targeted_improvements.py | Replace the obsolete forced-submission expectation with successful idempotent Draft movement and unchanged Draft status (B). |
| D:/AFS crm project/docs/DOCUMENT_COLLECTION_ADD_CUSTOMER_MOVE_TRANSFER_REPORT.md | Consolidated implementation, validation and change-control report (A-E). |

## Regression evidence

All database/browser records were disposable dummy records. Real integration tests owned an isolated loopback replica set, and SMS was mocked. Browser upload tests used a loopback object-store double holding actual uploaded bytes; upload/confirmation, size metadata, exact keys and retrieval ran through the application. Cloud S3 itself was not exercised.

Backend commands use `backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml`, with `PYTHONPATH=D:/AFS crm project/backend`.

| Check | Command/scope | Result |
| --- | --- | --- |
| Final integrated API/database/browser | `AFS_PARTNER_MONGO_CHECK=1 AFS_INTAKE_BROWSER_CHECK=1` with `tests/api/test_document_collection_intake_move.py -q -s` | **8 passed**, no skipped/deselected tests. |
| Rotation, transfer and registration regressions | `AFS_PARTNER_MONGO_CHECK=1 AFS_ROTATION_MONGO_CHECK=1`; new intake suite, `test_three_customer_document_fixes.py`, `test_independent_assignment_rotation.py`, `test_employee_transfers.py`, `test_new_customer_registration_flow.py -k "not browser"` | **33 passed, 2 deselected** at that checkpoint; subsequent new cases are included in the final integrated run above. |
| Profile/registration focused follow-up | Intake, three-fix and new-registration suites with `-k "not browser"` | **16 passed, 3 deselected**. |
| Broad existing API regressions | `test_document_collection_http.py`, `test_document_collection_correction.py`, `test_document_collection_lifecycle.py`, `test_customer_pin_registration.py`, `test_pin_mongo_integration.py`, `test_customer.py`, `test_employee_action_permissions.py`, `test_assignment_enhancement.py`, `test_targeted_improvements.py`, `test_unified_operations.py -q` | **144 passed**. The runner owns `partner_replica_db.__wrapped__()` and supplies its loopback URI to the existing invoice/PIN integration fixtures. |
| Final movement-related existing checks | `test_targeted_improvements.py test_unified_operations.py test_document_collection_http.py -k "not http_records" -q` | **59 passed, 1 deselected** after adding the ownership fence. |
| Frontend regression | From frontend: `node_modules/.cache/voice-node22/node.exe node_modules/vitest/vitest.mjs run src/features/customer src/features/leads src/features/daily_operations src/features/employee_transfers --maxWorkers=2` | **32 files, 214 tests passed**. |
| Final affected-component follow-up | StaffAddCustomer, StaffApplicationDetailsPage, OpenLinkedFollowUp and Move modal tests | **15 tests passed**. |
| TypeScript | Same Node executable, `node_modules/typescript/bin/tsc -b --noEmit` | Passed. |
| Production frontend build | Same Node executable, `node_modules/vite/bin/vite.js build` | Passed. |
| Scoped lint / format | Ruff check on changed backend/tests; Ruff format check on new Python modules/tests; ESLint on changed TS/TSX | Passed. |
| Git | `git diff --check`, full diff and changed-file review | Passed. |

Counts overlap across runs and must not be added as unique tests. Deselected browser/HTTP tests in focused commands are not claimed as passed in those runs. The HTTP regression was covered in the broad run, and the new integrated browser test was separately enabled and passed.

The final new suite covers valid manual Draft intake, exact identity/ownership and encrypted profile links, validation before writes, stable UUID retries, concurrent creation, injected creation rollback, explicit/repeated submission, incomplete Draft movement without a profile, Draft/Submitted concurrent moves, failure after the Daily insert but before its audit (transaction rollback), ownership change during movement, missing-profile Draft transfer, mixed ownership visibility, and no transfer consumption of rotation state. Existing suites cover independent six-person cursor examples, concurrency/recovery, manual transfers, portal registration/OTP/PIN/login, profile/submission, document access, permissions and Daily workflow behavior.

At **390, 768 and 1366px**, the actual local API/browser journey covered Personal and Business Loan selection and unchanged shared forms; manual Draft save; upload and retrieval of proof bytes; no automatic submission after upload; explicit confirmation/submission; independent Draft movement; disappearance from active Document Collection; original application/documents in Daily View/Edit; preserving required Bank/NBFC selection and saving remarks; and mixed Draft/Submitted bulk transfer with unchanged statuses and correct new ownership. Browser fixture assertions verified six moved workspaces (three Draft, three Submitted), three original document references/objects and no extra workspaces from transfers.

Resolved validation failures were confined to new harness assumptions: the new component test needed its React Query provider; public application responses intentionally omit internal user IDs; the local storage double needed same-origin proxying; Daily Edit required a real bank selection; and existing wrapped-label controls required correctly scoped selectors. The browser also exposed the duplicated existing Move controls, now consolidated. New type/lint issues were corrected. Two old tests asserting mandatory submission were updated to assert the newly requested Draft behavior plus confirmation/idempotency/status preservation; they were not deleted or disabled.

Remaining final failures: none. Warnings are existing pytest/AnyIO/PyMuPDF deprecations, a serializer warning in an existing invalid-input test, and Vite dependency annotation/bundle-size advisories. No claim is made to have individually browser-tested every production-configured product, cloud storage or production integrations; their unchanged shared renderer/services and relevant existing regressions were tested locally.

## Change-control status

No unrelated module redesign or product form/schema edits. No employee permission IDs, mappings, role assignments or grants changed. Customer Portal defaults and registration/OTP/PIN/login remain unchanged. Fresh Leads and Document Collection rotation engines, selected pool and cursors remain unchanged. Existing manual assignment and transfer services/history are reused. Existing Daily fields, validation, statuses, history, filters and save operations remain intact. No production data, configuration, secrets or services were modified. No commit, push, deployment or production restart was performed.
