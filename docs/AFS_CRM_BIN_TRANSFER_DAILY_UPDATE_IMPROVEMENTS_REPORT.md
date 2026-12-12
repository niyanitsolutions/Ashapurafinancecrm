# AFS CRM: Bin, Transfers, Customer Forms and Daily Follow-up Improvements

Date: 12 December 2026 (Asia/Kolkata). Base revision: `df10e23496ab27d87f6e9bedae02070ca386ca6f`.

## Executive summary

Implemented the six requested improvements locally. Manual permanent deletion and the existing 30-day worker share transactional cleanup; transfers retain the original application/document and Daily record identities; duplicate profile UI is removed; rejection uses the existing status dropdown and a filtered Rejected view; DISBURSE requires all five details; comment history is chronological in Edit and read-only History/View. Employee Name has a unique field ID and non-credential semantics.

No commit, push, deployment, production restart or production data operation was performed. Existing role definitions, permission grants, authentication, OTP, customer registration/submission and automatic assignment source code are unchanged. All database mutations used disposable fixture-owned MongoDB databases and synthetic identities.

## Confirmed code-level causes and implementation

| Area | Confirmed local cause | Result |
| --- | --- | --- |
| Bin | Only Restore was exposed; the retention worker removed registry-owned children without a shared transactional purge/file retry path. Listing favored codes, including application-only summaries. | Added an explicitly confirmed Owner action, shared transactional cleanup, dependency/retention guards, durable file cleanup queue and primary names with secondary codes. |
| Transfers | Destination selection required the stored primary User role to equal employee, excluding an existing valid secondary employee context. Update rendered only Daily Follow-up, omitting original application details/documents. | Reused the existing effective employee-context resolver; added the existing full staff application view under Update, subject to its existing permission and scope checks. No historical-destination exclusion was introduced. |
| Customer forms | Shared profile UI injected a separate Your Details card with address/Aadhaar and other fields alongside product schema fields; a legacy portal branch injected another profile card. | Removed both duplicate sections. Keep a required Full Name fallback only when no visible schema name alias exists. Actual product fields and stored profile state remain intact. |
| Rejection | REJECTED was absent from initial status options, validation recognized only the legacy spelling, and there was no filtered rejected workflow. | Append REJECTED without reordering existing options. Require reason, update the same row/history and expose a Rejected route/filter/export. Legacy REJECTED WITH REASON and matching historical status labels are included. |
| DISBURSE | Backend returned early when financial fields were omitted. Frontend constructed financial data only when some fields were already populated and silently defaulted top-up to No. | Remove the bypass; require approved bank, positive approved/disbursed amounts, valid date and explicit top-up selection. Retain existing linked-application restriction, bank membership, monetary calculations and eligibility rules. |
| Comments / autofill | Remarks were available inside generic change history, without a chronological sidebar; employee inputs inherited colliding label-derived IDs and credential-like autofill behavior. | Render existing changed remarks oldest first, with author/time and exact escaped text, in Edit and read-only View. Use unique IDs, a semantic field name, autocomplete off and password-manager ignore hints. |

These are repository findings and isolated test results. They are not proof of the current deployed production state.

## Bin cleanup and retention behavior

- Manual endpoint requires the existing Owner dependency and exactly `{"confirm":true}`; false, missing confirmation and integer 1 are rejected. Cancel performs no delete.
- Both manual and scheduled deletion use `permanent.purge`, a real MongoDB transaction with retries. Audit failure rolls back parent, children, queue and tombstone changes together.
- The worker checks the existing 30-day threshold. Restored/current records, mismatched registry targets, explicit retention holds and future retention deadlines cannot be purged.
- Delete only registry-owned children and exact additional owned relationships: employee documents/private mappings, lead secure links, customer notes and insurance additional document versions. Embedded recruitment documents and uploaded/drawn signatures are collected explicitly.
- Guard financial/compliance dependencies, including invoices, payment/commission history, insurance payment transactions, embedded disbursement/payment/exam-fee evidence and partner KYC history. Preserve shared identities and active business dependencies. An employee still referenced by the saved assignment pool or Daily ownership is retained for explicit review; the purge never changes assignment settings or reassigns work.
- Remove unused native customer/employee login identity only after checking other employee/customer/partner/application/lead references. Revoke its sessions. When a shared identity retains other purposes, retain the identity; deleting its employee profile removes only that deleted profile's employee-access context/private mappings.
- Nonfinancial Daily rows/history survive source deletion, with active source references detached and an opaque purged-source reference retained. Financial Daily rows and dependent Daily progress entries block deletion. Case-linked nonfinancial Daily rows are detached using their case reference as well. Global audits and transfer history are retained.
- File deletion runs only after commit. `bin_file_cleanup` records exact keys and stored object version IDs, detects known shared references and retries sanitized failures. A storage failure does not lose cleanup intent or roll back an already committed database purge. Each pass processes up to 100 pending files; older failures cannot indefinitely starve untouched work.
- A retained/failed expired entry does not stop other entries. Repeated purge is idempotent; restored entries remain protected. Customer recreation is tested where retention/shared dependencies permit identity removal, including a complete unchanged OTP/PIN registration and application submission with the same synthetic mobile and new IDs.

## Transfer and document acceptance

The real MongoDB test executes A -> B -> A -> B -> C, with A modeled as a customer-primary User having an existing employee context. It checks all four destinations, transfer sequences and original application ID; original document ID, storage key and complete document metadata; unchanged role grants; a single Daily record ID; final ownership at C; and four chronological comments. No application or document is copied to perform a transfer.

Update embeds the existing StaffApplicationDetailsPage with the original application ID. Its existing view permission, assignment scope, document authorization and download endpoints still apply. The UI does not grant document access to an employee who lacks it. The browser journey opens that original-details section and selects Anand as a return destination. The full repeated transfer chain is verified against real MongoDB through the service/API tests.

## Rejection, disbursement and comments acceptance

Rejection is controlled solely by the current status dropdown; no row-level Reject button was added. A reason is mandatory. Normal/re-eligible lists exclude rejected rows; Rejected lists and exports use the same underlying records and existing employee scope/filter rules. Previous reasons remain in before/after history when a record changes status. The Rejected export includes the reason column. Unrelated workflow-switch buttons are hidden within this dedicated view; its common filters remain available.

DISBURSE missing-field tests omit each of the five required fields independently, then test invalid amounts/date/bank/period and a complete successful save. Existing linked-application eligibility and financial rules remain enforced. A valid save keeps the application, assigned employee and Daily ID intact; it does not submit or change the draft application status. Frontend tests prove missing fields block the save API and show per-field errors; browser checks exercise required controls and a valid save.

Comment History derives from the existing append-only change history, skipping transfer/unchanged-remarks repetitions, preserving author IDs/names when available and showing timestamps in IST. Historical remarks with no detailed event have a safe fallback. Desktop uses form/sidebar columns; smaller widths stack them. History/View is read-only. React renders comment text without interpreting HTML.

## Database and API changes

No migration or backfill is required. Existing records are read compatibly.

- Additive MongoDB collection `bin_file_cleanup`: deterministic ID, entry ID, object key/version, done flag, sanitized error and last attempt time.
- Additive Daily `purged_source_references` only when its nonfinancial source is permanently purged; obsolete live FK/OID/working-key fields are detached and version incremented.
- Existing Bin tombstone `purged_at` and existing status option/history storage are reused.
- New `POST /api/v1/bin/{bin_entry_id}/permanent-delete` with explicit confirmation, existing Owner guard.
- Existing Daily list/export accept `workflow=rejected`; frontend adds `/daily-operations/rejected`. Other API contracts remain.

## Files modified and why

| File | Purpose |
| --- | --- |
| `backend/app/features/bin/router.py` | Confirmed Owner permanent-delete endpoint. |
| `backend/app/features/bin/service.py` | Shared cleanup orchestration, safe per-entry worker retries and name enrichment. |
| `backend/app/features/daily_operations/disbursement.py` | Remove missing-input bypass; require explicit top-up choice. |
| `backend/app/features/daily_operations/router.py` | Rejected filter and reason export column. |
| `backend/app/features/daily_operations/schemas.py` | REJECTED reason/resolved-date validation with legacy compatibility. |
| `backend/app/features/daily_operations/service.py` | Resolve and validate rejection labels; filter the same rejected rows. |
| `backend/app/features/daily_operations/status_options.py` | Append the REJECTED builtin. |
| `backend/app/features/employee_transfers/router.py` | Use canonical existing employee-context eligibility in the destination picker. |
| `backend/app/features/employee_transfers/service.py` | Validate destinations through that same existing resolver. |
| `frontend/src/app/router.tsx` | Rejected route with existing Daily page/guard. |
| `frontend/src/features/bin/api.ts` | Permanent-delete client helper. |
| `frontend/src/features/bin/pages/BinPage.tsx` | Name/code hierarchy and irreversible confirmation action. |
| `frontend/src/features/customer/applicationProfile.tsx` | Remove duplicate profile card; retain minimum identity-name fallback. |
| `frontend/src/features/customer/applicationProfile.test.tsx` | Assert removed duplicate fields and unchanged schema-name behavior. |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Remove the legacy duplicate profile section. |
| `frontend/src/features/daily_operations/BankMultiSelect.test.tsx` | Required disbursement fields; rejected filtering/export; no Reject action. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Rejected view/reason column and read-only comments. |
| `frontend/src/features/daily_operations/DailyUpdateLayout.test.tsx` | Updated navigation expectations for the added tab. |
| `frontend/src/features/daily_operations/EmployeeNameField.tsx` | Unique semantic non-credential input. |
| `frontend/src/features/daily_operations/RecordForm.tsx` | Mandatory rejection/disbursement validation and comment sidebar. |
| `frontend/src/features/daily_operations/navigation.ts` | Rejected navigation entry. |
| `frontend/src/features/employee_transfers/TransferredPage.tsx` | Original application/document view inside Update. |
| `frontend/src/features/employee_transfers/Transfers.test.tsx` | Supply the existing permissions hook in component fixtures. |
| `tests/api/test_bin_cleanup.py` | Run purge-integrity checks against disposable real MongoDB transactions. |
| `tests/api/test_daily_operations.py` | Assert new disbursement requirement; seed legacy financial-read data; deterministic attendance clock. |
| `tests/api/test_daily_multi_bank.py` | Preserve independent-entry/identity checks using a nonfinancial closed status, consistent with existing linked-disbursement restrictions. |
| `tests/api/test_daily_reeligible.py` | Preserve re-eligible closure tests and verify rejected-list separation. |
| `tests/api/test_daily_status_options.py` | Assert appended builtin without reordering existing options. |

## New files and why

| File | Purpose |
| --- | --- |
| `backend/app/features/bin/permanent.py` | Shared transactional purge and durable file retry implementation. |
| `frontend/src/features/daily_operations/CommentHistory.tsx` | Shared chronological, read-only remarks history. |
| `frontend/src/features/daily_operations/CommentHistory.test.tsx` | Chronology, unchanged-event suppression, legacy fallback and unique input IDs. |
| `tests/api/test_six_crm_improvements.py` | Cross-feature isolated real MongoDB and actual Chrome acceptance tests. |
| `scripts/six-crm-improvements-ui-check.mjs` | Actual browser journeys against the real fixture API at three viewport widths. |
| `docs/AFS_CRM_BIN_TRANSFER_DAILY_UPDATE_IMPROVEMENTS_REPORT.md` | Consolidated implementation, safety and evidence report. |

## Permission and data-safety verification

Existing Owner-only Bin access and employee denials are tested. Transfer recipients use existing effective-role checks; unchanged role-permission documents are asserted before/after the real transfer chain and browser journey. The embedded application view uses the existing view permission and server document scope. Daily view/export use existing employee visibility. No role/permission/authentication/automatic-assignment implementation or configuration file was edited.

Saved profiles, verified mobile identity, schema-authored form fields and pending profile values are not erased by the UI removal. Registration/OTP/submission regression tests are included. Production records, real browser profiles, credentials and cloud storage were not accessed. All object deletion calls in acceptance tests target a stub using synthetic keys; no S3 delete was sent.

## Tests and browser evidence

| Check | Actual result |
| --- | --- |
| Full frontend Vitest suite, 122 files | **675 passed, 0 failed**. |
| Final affected frontend suite after edge-case fixes and restored name-alias/hidden-name coverage, 11 files | **91 passed, 0 failed**. This overlaps the full suite; counts are not additive. |
| Backend focused Bin/Daily regression | **88 passed, 1 deselected, 0 failed**; browser runs separately. |
| Bin and cross-feature acceptance subset | **25 passed, 1 deselected, 0 failed**; browser runs separately. |
| Actual same-mobile OTP/PIN registration and submission after purge | **1 passed, 12 deselected, 0 failed**. |
| Final broad affected API regression | **206 passed, 1 deselected, 0 failed**, 576.11 seconds. Browser deliberately executed in a separate process. |
| Final cross-feature MongoDB module | **12 passed, 1 deselected, 0 failed**, 33.66 seconds on the final source; actual browser executed separately. |
| Final actual Chrome journey | **1 passed, 12 deselected, 0 failed**, 36.43 seconds; 390px, 768px and 1366px all passed. |
| TypeScript `tsc -b` | **Passed**, including final test changes. |
| Vite production-mode build | **Passed**, 580 modules, final build 16.86 seconds. |
| Scoped ESLint, Ruff and new-Python-file format checks | **Passed**. |
| Git whitespace / final manifest | **Passed**; all 34 scoped modified/new files accounted for. Generated tracked build information restored; temporary root logs removed; local preview/API and fixture MongoDB processes stopped. |

Backend broad coverage: `test_bin`, `test_bin_cleanup`, `test_six_crm_improvements`, `test_employee_transfers`, `test_daily_operations`, `test_daily_multi_bank`, `test_daily_reeligible`, `test_daily_status_options`, `test_daily_simple_entry`, `test_daily_loan_options`, `test_customer`, `test_customer_documents`, `test_customer_portal_redesign`, `test_unified_submission`, `test_registration_otp_bypass`. Destructive integrity and transfer-chain acceptance use actual isolated MongoDB transactions; existing ordinary API tests keep their established mocks.

Actual Chrome exercises Edit and read-only comments; reason-required rejection and same-row listing; staff Add Customer and customer portal forms without Your Details; Bin Restore/cancel/confirmed purge; all five DISBURSE required fields and valid linked save; transferred original application details and selectable return destination. The first width performs the destructive dummy Bin and disbursement actions; all three widths check the shared views, comments, forms and overflow. The 390px staff context uses the new synthetic saved-credential profile; 768px/1366px and portal contexts use incognito. Postconditions assert unchanged role grants, original assignment/application reference, exactly two applications/two linked Daily rows and purged dummy identity/profile.

Intermediate failures were investigated rather than suppressed. Old optional-DISBURSE/rejected-list assertions were updated for the requested behavior, while legacy financial-read tests still verify unchanged totals. A midnight-sensitive attendance test now uses a fixed IST-day interval. An initial full frontend run had **672 passed, 1 failed** (a five-second insurance form timeout); its separate five-file rerun passed **36 tests**, followed by the full **675-test passing run**. Browser harness failures involved label/option selectors, rotated refresh-token reuse and server shutdown; selectors/session handling were corrected and the browser run isolated in its own process. A combined browser/API attempt printed all three successful viewport journeys but stalled during shutdown and was interrupted; it is **not counted as a passing suite**. The dedicated final browser result is recorded above. No test assertions were disabled to obtain the final results.

Reproduction uses process-only environment settings (`PYTHONPATH=backend;tests/api`, `AFS_PARTNER_MONGO_CHECK=1`) and `backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml`. Run the browser case separately with `AFS_SIX_FEATURE_BROWSER=1` and `-k actual_browser`, after building a relative `/api/v1` frontend and starting an owned local Vite preview on port 18792. The browser fixture owns its API on port 18791; Chrome, cached Playwright/Node and local mongod are required. No production connection is used.

## Limitations and review notes

- Production behavior and production data/retention conditions are unverified; nothing has been deployed.
- MongoDB transactions require a replica set. Acceptance tests start their own isolated loopback mongod with disposable data; they never emulate destructive transaction guarantees with mocks. Ordinary existing API unit tests still use their established mocks.
- Combining the browser case after API tests in one pytest process stalled during shutdown; invoke the documented dedicated browser command. The separate final command and its database postconditions passed; no production runtime cause is inferred.
- Browser verification uses installed Chrome, a fixture API, real UI routes and three viewport widths. The persistent profile is newly created and seeded only with a synthetic saved credential; other contexts are incognito. No personal browser profile is opened. This verifies field identity/value stability in those contexts, not every third-party password manager or native suggestion popup.
- Storage retry/version behavior is tested with controlled failures and exact synthetic deletion arguments. Real provider permissions, object lock/versioning and lifecycle configuration remain deployment-environment checks. Unknown legacy object versions are not enumerated or blindly deleted.
- The transaction checks the supported relationship graph and explicit retention holds. Existing unrelated writers/registration flows were left unchanged; this work does not claim to provide global write fencing against arbitrary concurrent legacy child creation. Ambiguous/shared or financial dependencies are retained for review.
- Existing tooling warnings (pytest-asyncio/anyio deprecations, jsdom canvas support and Vite dependency annotation/large chunk warnings) are recorded without changing unrelated configuration or dependencies.
