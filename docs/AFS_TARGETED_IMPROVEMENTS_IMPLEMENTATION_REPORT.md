# AFS targeted improvements implementation report

Date: 6 December 2026 (Asia/Kolkata).

## Scope and implementation plan

Inspected the existing Customer Portal dashboard/document models, current document-version repository, Leads intake/eligibility/assignment services and indexes, Document Collection modals, linked Daily Follow-up workspace, follow-up save/history/identity pipelines, existing bank/status options, Dashboard widgets, RBAC checks and test fixtures. The existing architecture already provides one canonical application workspace, optimistic version checks, unique working/import keys and transactional audit/history writes. These are reused rather than introducing a second loan, customer or disbursement collection.

Plan implemented: (1) expose current document action statuses; (2) separate the two assignment counters without rebuilding existing indexes; (3) link submitted applications to the existing Daily Update workspace; (4) extend that workspace with validated disbursement and eligibility data; (5) reuse the existing scoped list/export pipeline for financial views and dashboard figures; (6) run unit/API, real MongoDB, browser and existing regression checks; (7) inspect the final diff and retain this report for review.

## Feature status

| Requested improvement | Status and resulting behavior |
|---|---|
| Customer document alerts | Implemented. Separate pending and rejected alerts appear below the portal summary, deduplicate document requirements, exclude verified documents, and target existing upload/re-upload controls. Uploads reload their current dashboard data immediately. Rejections are no longer displayed with a verified icon. |
| Independent auto-assignment | Implemented. Fresh Leads retains `sequence`; loan Document Collection uses `document_collection_sequence`. Both reserve slots atomically, reuse durable retry reservations, preserve existing assignees and use the existing eligibility/security checks. |
| Move to Daily Update | Implemented. Both Document Collection update paths and both application-detail actions call the same submitted-only backend operation. Pending/rejected documents do not block it. The application, documents, assignment and original history remain intact; an existing workspace is reused and success refreshes the list. |
| Disbursement details | Implemented. DISBURSE exposes approved bank, approved amount, disbursed amount and actual disbursement date. Backend rejects invalid precision, nonpositive amounts, excess disbursement, an unselected bank, and an unlinked or non-loan application. Saved details and changes are available through the original application and workspace history. |
| Top-up eligibility | Implemented. Yes/No, 3/4/6/12 calendar months, No Top-up and Custom are supported. Month ends clamp to the target month's last day. Custom dates cannot precede disbursement. Unrelated edits preserve saved eligibility. |
| Disburse and Top-up views | Implemented using server-side predicates before pagination, exports and aggregates. Top-up requires valid saved DISBURSE details, enabled eligibility, a supported period and an eligibility date reached in the configured business timezone. Future/disabled/No Top-up rows are excluded. |
| Dashboard integration | Implemented. New permission-scoped summary uses the exact list/aggregate source for saved case count and amounts, current eligibility and upcoming eligibility. Existing KPIs are unchanged. The new card explicitly states its all-time/current scope. |

## Database, models and API changes

- Existing MongoDB ownership boundaries are retained. No PostgreSQL schema/table changes, new customer/application records, commission entries or destructive migrations are introduced.
- Additive fields on the existing `daily_follow_ups` document: `approved_bank_name`, `approved_amount`, `disbursed_amount`, `disbursed_at`, `topup_enabled`, `topup_period`, `topup_eligibility_date`, `topup_remarks`.
- Financial details can be written only against the canonical `working_key = application:<original ID>` workspace. Existing unique working/import keys and version checks prevent duplicate records. The existing transactional workspace commit records before/after history and audit metadata.
- Monetary inputs follow the existing two-decimal monetary-number convention: finite, positive values with `multiple_of=0.01`; disbursed amount cannot exceed approval. The existing daily Bank/NBFC options supply the approved bank.
- Business dates use the existing configured IST conversion helpers and UTC storage, and are serialized as calendar date strings. Linked customer identity and loan type come from the original records/workspace.
- `POST /api/v1/daily-operations/move-to-daily-update` always requires a submitted application, even if a caller supplies `require_submitted=false`. It calls the existing idempotent linking operation and does not change document or application business statuses.
- `GET /api/v1/daily-operations/application-summary/{application_id}` returns the existing workspace through the original permission and current-assignment checks.
- Follow-up list/export `workflow` accepts additive `disburse`, `topup` and `topup_upcoming` values. Amount totals are an additive response field. Existing response fields remain.
- Portal document previews add current `verification_status` and `document_status`; multi-part current documents prioritize a rejected version for the alert.

## Migration and rollback

No production migration is required or was run. The new Document Collection counter initializes lazily through atomic increment. To retain the existing unique numeric reservation index, Fresh reservations stay positive and Document Collection reservations use the negative range while selecting employees from an independently increasing positive counter. Existing records, reservations and assignments are not rewritten. Existing indexes were exercised on disposable real MongoDB databases; none were dropped.

A code rollback should restore frontend/backend together, retain saved financial fields and history, and leave both assignment counters and canonical daily records intact. Do not delete eligibility/workspace records or reset cursors to roll back the UI. Existing application/loan relationships remain usable by the older code.

## Validation

Runs overlap; the rows below are execution results, not additive unique-test totals.

| Check | Pass | Fail | Skip | Details |
|---|---:|---:|---:|---|
| Broad backend regression selection | 191 | 0 | 7 | Leads, Daily Update/import/export, document/portal summary, assignment, submission, authentication, employee actions, Insurance visibility, Loan Management and Dashboard. |
| Previously skipped linked-follow-up integration suite | 7 | 0 | 0 | Re-executed with `AFS_PIN_TEST_MONGO_URI` pointing only to the isolated test replica set; includes workspace/audit rollback, identity and history. |
| Initial targeted + real assignment integration run | 48 | 0 | 0 | 36 targeted unit/API checks plus 12 real MongoDB assignment/workspace checks, including existing real-integration suites. |
| Final targeted validation after loan-only guard | 45 | 0 | 0 | Final unit/API and real MongoDB checks, including the explicit Insurance rejection guard and upcoming-eligibility boundary. |
| Responsive Chromium journey | 1 | 0 | 0 | Three viewport scenarios: 1366, 768 and 390 pixels, repeated against the production frontend build. Actual local API/database save/readback, response totals/amount assertions for both financial views, no page overflow and no browser exceptions. |
| Full frontend Vitest suite | 593 | 0 | 0 | 112 test files, including existing employee, Insurance, authentication and document workflows. |
| Final move-modal/list regression rerun | 24 | 0 | 0 | Four files after adding persistent move success feedback. |

Backend checks use `backend/.venv/Scripts/python.exe`, `PYTHONPATH=backend;tests`, `DEBUG=false`, and `-c backend/pyproject.toml`. The broad selection used two pytest workers. Real integrations use only loopback port 27389 and randomly named disposable `afs_invoice_test_*` / `afs_pin_test_*` databases. Chromium runs against a temporary local API and Vite process; synthetic data and fixture-only credentials are used, with external provider traffic blocked.

Frontend verification uses the already cached Node 22.23.3 (`frontend/node_modules/.cache/voice-node22/node.exe`). Host Node 18 cannot start the installed Vitest version; no system runtime or dependencies were changed.

- TypeScript: passed (`tsc -b --noEmit`, plus production `tsc -b`).
- Production frontend build: passed. Existing large-bundle and dependency annotation warnings remain; no deployment performed.
- Frontend lint: passed with zero errors and eight existing Fast Refresh warnings.
- Backend Ruff: passed for every changed backend source and test file (zero errors).
- Backend formatting: the new validation module and added backend test modules pass Ruff formatting checks; existing files received targeted edits rather than unrelated reformatting.
- Git whitespace and final scope checks: passed; only the requested implementation, related regression tests, this report and the new browser evidence remain.
- Intermediate failures were investigated: shared-rotation assertions were intentionally changed to the requested independent behavior; spreadsheet default-field compatibility and the existing unique reservation index were corrected. Browser harness refresh/session and missing-bank fixture issues were fixed without changing authentication or application permissions.

## Permissions, security and preserved workflows

No Employee permission IDs, definitions, catalog grants, role mappings, permission pages or navigation were edited. Existing authorization and current-assignment checks still govern Daily Update operations and application reads. Owner/employee regression tests pass. The new move route cannot bypass submission validation, and the new financial write rejects Insurance applications.

No files under Insurance Management were edited. Its permissions, transitions, policy/commission behavior and records remain unchanged. Customer creation, authentication, authorization and loan-creation code paths were not changed. Documents retain verification/rejection/upload history and original storage references. Daily Update disbursement data does not manufacture an official Loan Management stage transition, payment or commission.

## Operational limits and production readiness

Implementation is ready for local review, with the compatibility boundaries below explicitly retained. It has not been committed, pushed, deployed or run against production, and no production service was restarted or production data changed.

- Portal uploads/reuploads refresh alerts immediately. Changes made in a separate staff session become visible on portal focus or its 30-second refresh; the existing CRM has no push/SSE document channel. Strict instantaneous cross-session propagation is therefore not claimed.
- Historical/legacy DISBURSE rows without complete saved financial details remain editable under the old API contract and are excluded from financial lists and totals. No financial values are fabricated or backfilled. To add validated financial details, use the original application's canonical Daily Follow-up workspace.
- The new Dashboard card reports all-time saved disbursements and current/upcoming eligibility, matching the unfiltered financial lists; it is separate from the existing performance-period KPI definitions.
- Unit, real MongoDB and responsive browser validation do not substitute for production UAT or a production-data quality audit. No such audit or release action was authorized or performed.

## Exact changed files

| File | Reason |
|---|---|
| `backend/app/features/customer/schemas.py` | Add current verification and availability statuses to the portal document preview contract. |
| `backend/app/features/customer/service.py` | Populate document action statuses from current versions, prioritizing rejection for multi-part documents; one local import-format correction. |
| `backend/app/features/daily_operations/linked.py` | Add submitted-application validation while retaining the original idempotent linked-workspace flow. |
| `backend/app/features/daily_operations/router.py` | Add mandatory submitted-application move and scoped application summary routes; accept the new server-filtered workflow views. |
| `backend/app/features/daily_operations/schemas.py` | Add optional, precision-validated disbursement and top-up input fields without changing legacy inputs. |
| `backend/app/features/daily_operations/service.py` | Validate and audit saved fields on the canonical workspace; retain linked loan type; scope workflow queries, amounts and summaries. |
| `backend/app/features/daily_operations/disbursement.py` | Centralize disbursement validation, calendar-month arithmetic, preservation rules and eligibility predicates. |
| `backend/app/features/leads/auto_assignment.py` | Maintain an independent atomic loan Document Collection cursor and disjoint reservation range; retain Fresh, manual and Insurance assignment behavior. |
| `frontend/src/features/customer/api.ts` | Type the additive document preview status fields. |
| `frontend/src/features/customer/pages/DocumentsPage.tsx` | Show live action alerts and target the existing pending/rejected upload checklist, with View all documents retained. |
| `frontend/src/features/customer/pages/PortalHomePage.tsx` | Add separate deduplicated alerts, correct rejection icons, and refresh current statuses on focus and polling. |
| `frontend/src/features/customer/pages/DocumentActionAlerts.test.tsx` | Test independent pending/rejected counts, verified exclusions, upload refresh and unavailable documents. |
| `frontend/src/features/customer/pages/StaffApplicationDetailsPage.tsx` | Expose the same move action at the top and bottom and display linked disbursement details. |
| `frontend/src/features/daily_operations/BankMultiSelect.test.tsx` | Add linked DISBURSE/top-up submission and server-filtered tab/export regressions. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Add Disburse/Top-up buttons and columns, preserving filtering, pagination, export and history; refresh affected summary caches. |
| `frontend/src/features/daily_operations/OpenLinkedFollowUp.tsx` | Reuse the guarded move endpoint and existing duplicate-submit lock, preserving the original open/edit modes. |
| `frontend/src/features/daily_operations/RecordForm.tsx` | Render and validate disbursement/top-up fields, retain saved settings, and use existing bank, date and currency inputs. |
| `frontend/src/features/daily_operations/api.ts` | Type the additive aggregate amount response. |
| `frontend/src/features/daily_operations/ApplicationDisbursementDetails.tsx` | Read scoped saved loan disbursement details from the original application and link to its workspace/history. |
| `frontend/src/features/daily_operations/topupDates.ts` | Calculate the calendar-month date preview, including month-end clamping. |
| `frontend/src/features/daily_operations/TopupEligibility.test.tsx` | Test all four month periods and month-end previews. |
| `frontend/src/features/dashboard/pages/DashboardPage.tsx` | Place the permission-scoped Daily Update summary beside existing dashboard content. |
| `frontend/src/features/dashboard/components/DailyDisbursementSummary.tsx` | Show reconcilable all-time saved disbursements, approved/disbursed totals, current eligibility and upcoming eligibility. |
| `frontend/src/features/leads/components/MoveApplicationToLoanManagementModal.tsx` | Retain the existing export for callers while replacing the action with Move to Daily Update and removing its document-verification gate. |
| `frontend/src/features/leads/components/MoveApplicationToLoanManagementModal.test.tsx` | Assert moving with unverified documents, submitted-only behavior and the new move API. |
| `frontend/src/features/leads/components/UpdateStageModal.tsx` | Use the same Daily Update move operation for lead-backed Document Collection records; retain other stage actions. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Keep a clear successful-move notice after closing the modal and refresh the existing collection list. |
| `frontend/src/features/leads/pages/LeadListPage.test.tsx` | Update the required Document Collection modal-title expectation. |
| `scripts/targeted-improvements-ui-check.mjs` | Exercise real Chromium save/readback, filtered lists and responsive layout at three widths without external provider calls. |
| `tests/api/test_assignment_enhancement.py` | Replace the obsolete shared-rotation expectation with independent rotation and retry expectations. |
| `tests/api/test_unified_submission.py` | Assert submission consumes only the Document Collection cursor while preserving application/customer IDs. |
| `tests/api/test_targeted_improvements.py` | Add schema, business-rule, concurrent rotation, API, authorization, dates, history and amount reconciliation tests. |
| `tests/api/test_targeted_improvements_mongo.py` | Exercise the critical new behavior against real MongoDB unique indexes and transactions in disposable databases. |
| `tests/api/test_targeted_improvements_browser.py` | Seed an isolated local integration fixture and run the responsive Chromium journey. |
| `docs/AFS_TARGETED_IMPROVEMENTS_IMPLEMENTATION_REPORT.md` | Document implementation, exact scope, validation, limitations and rollback considerations. |

### Browser evidence

Evidence from the successful local production-build Chromium run (synthetic data only):

- `docs/screenshots/targeted-improvements-2026-12-06/disbursement-form-1366.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/disbursement-form-768.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/disbursement-form-390.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/disburse-1366.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/disburse-768.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/disburse-390.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/top-up-1366.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/top-up-768.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/top-up-390.png` — responsive visual evidence for the named form/view and viewport.
- `docs/screenshots/targeted-improvements-2026-12-06/results.json` — machine-readable results for the three viewport scenarios.

All owned test Node/MongoDB processes were stopped, and zero disposable test databases remained. Temporary test database directories, fixture logs and generated baseline artifacts are excluded from the final implementation diff. The original generated `preflight-synthetic.json` and TypeScript build cache are restored after validation.

## Reproduction notes

- Frontend: run the cached Node 22 executable with `node_modules/vitest/vitest.mjs run --maxWorkers=2`, `node_modules/typescript/bin/tsc -b --noEmit`, `node_modules/eslint/bin/eslint.js .`, and production `tsc -b` plus `node_modules/vite/bin/vite.js build`, from `frontend/`.
- Backend targeted checks: `python -m pytest -c backend/pyproject.toml tests/api/test_targeted_improvements.py` with the environment described above.
- Real targeted checks: the `_mongo.py` suite uses the existing `real_invoice_db` fixture, which only accepts a supplied loopback URI and creates/removes random test namespaces. The linked-history suite uses the similarly restricted `AFS_PIN_TEST_MONGO_URI` fixture.
- Browser reproduction: serve the local frontend build on `127.0.0.1:5179`, provide a disposable loopback `AFS_INVOICE_TEST_MONGO_URI`, set `AFS_TARGETED_BROWSER=1`, and run `tests/api/test_targeted_improvements_browser.py`. Its temporary test API uses `127.0.0.1:18780`; all browser API requests are redirected to that test API.

## Follow-up: Edit Record opaque surface correction

The Edit Record modal's inherited entrance animations faded both its backdrop and its panel, letting the underlying page show through while opening. Added an opt-in `solid` presentation to `frontend/src/components/overlays/Modal.tsx` and enabled it only for the Daily Update Add/Edit Record modal in `frontend/src/features/daily_operations/DailyOperationsPage.tsx`. This presentation uses a fully opaque white panel from the first frame, removes opacity entrance animations for this dialog, and dims the surrounding page with a 60% black backdrop. Default modal presentation and other modules remain unchanged; no backend, permission or workflow changes were made for this correction.

Validation for this correction:

- Modal focus/Escape/nested-dialog and Daily Update regressions: **41 passed, 0 failed, 0 skipped** across four test files.
- Real Chromium rendering of the actual Daily Operations page and RecordForm, using synthetic intercepted API responses: **4 scenarios passed** (1366px and 390px, each with normal and reduced motion). All 35 sampled animation frames per scenario had panel opacity 1, backdrop opacity 1, a white RGB(255,255,255) panel, and a separate RGBA(0,0,0,0.6) backdrop. Typing and Escape dismissal passed; no page overflow or browser exceptions occurred.
- TypeScript and scoped ESLint: passed.
- Frontend production build: passed (564 modules; existing dependency annotation and bundle-size warnings only).
- Temporary visual fixtures and the owned local Vite process were removed/stopped after checking.

Additional files/evidence for this correction:

- `frontend/src/components/overlays/Modal.tsx`: optional solid presentation, preserving existing defaults and focus/scroll behavior.
- `frontend/src/features/daily_operations/DailyOperationsPage.tsx`: opts the record form into the solid presentation.
- `docs/screenshots/targeted-improvements-2026-12-06/edit-record-solid-1366.png`: desktop visual evidence.
- `docs/screenshots/targeted-improvements-2026-12-06/edit-record-solid-390.png`: mobile visual evidence.
- `docs/screenshots/targeted-improvements-2026-12-06/edit-record-solid-results.json`: computed opacity/background and interaction results for all four scenarios.
