# AFS targeted KYC and Customer Portal improvements

Date: 7 December 2026 (Asia/Kolkata). Local implementation for review only.

## Executive summary

Extended the existing versioned Partner KYC configuration and loan product selection page. No new registration or loan application workflow was introduced. Existing private encrypted storage, transaction boundaries, consent, review, acceptance snapshots and product identifiers are reused.

## KYC configuration

- Added persisted `agreement_required`, defaulting to **Yes** when absent. Existing published forms are not rewritten.
- **No:** publication succeeds without a PDF. The new published version contains an empty agreement list, so the existing partner renderer and submission validator impose no agreement acceptance. Other KYC and retention-policy validations remain mandatory.
- **Yes:** publication returns a clear validation error until a stored, available agreement PDF is referenced. The existing open-before-accept checks and acceptance evidence remain in effect.
- Uploading later and publishing creates a new counter-based immutable form version. Every upload receives a fresh random encrypted object key; earlier documents are not overwritten. Existing submissions remain pinned to their form ID and retain their original acceptance snapshots and timestamps.
- Publication without applicable agreements does not enqueue an agreement-review notification job.
- Existing predefined required identity, banking and consent controls remain protected. The UI now explains their locked Required/Hidden controls. Existing optional predefined controls remain editable.
- Custom fields retain their existing unchecked defaults. Selecting Required clears Hidden; selecting Hidden clears Required. The API rejects hidden required fields, including payloads bypassing the UI. Valid checkbox combinations round-trip through the existing configuration storage.
- The existing interactive preview still evaluates visibility and conditions without uploading files. Preview and publication do not require an agreement when No is selected.

## PDF upload investigation and fix

The actual failure was the parser rejecting every PDF link annotation, including ordinary editor-generated web links inside agreement attachments. It was not an upload URL being interpreted as ordinary form text.

Agreement uploads now allow only HTTP/HTTPS link annotations through inspection and **remove those annotations before storage**, preserving printed content. Other links/actions remain rejected. Personal KYC document parsing retains its existing stricter link rejection. Raw and decompressed JavaScript, automatic actions, launch actions and embedded-file checks remain enabled. Repaired/malformed PDFs are rejected. Existing page-count, password handling, MIME/content decoding, file-size limits, private encryption and S3 server-side encryption remain. PDF filenames must have a `.pdf` extension.

The UI shows processing, success, uploaded filename and failure status. Published snapshots retain agreement filenames for display after refresh. Older documents without filename metadata use an Agreement label. A failed upload leaves existing agreement references and the published version intact. Remove from New Version followed by uploading provides replacement without deleting historical storage objects.

## Customer Portal

Frontend ordering uses the existing returned objects and IDs, in this order:

1. Personal Loan
2. Business Loan
3. Property Loan
4. Home Loan
5. Used Bike Loan
6. Used Car Loan
7. New Car Loan
8. Machinery Loan
9. FD Based Credit Card
10. Education Loan

Names are compared case-insensitively after trimming. Additional available products remain after the ten named products; none are filtered or duplicated. Backend product definitions are unchanged.

FD Based Credit Card displays **For CIBIL Score Improvement** below its name in a smaller accent badge. No guarantee is added. Loan cards have bold names, subtle backgrounds, borders, rounded corners, 20px padding and 16px separation. Apply Now has a prominent accent surface and a minimum 44px height. Mobile cards stack their text and action; larger widths align them in a row. Focus and in-progress selection are highlighted. Existing draft continuation, duplicate-click guard, request keys, navigation, error handling and startApplication calls are unchanged. Insurance presentation is preserved.

## Validation results

Overlapping runs are listed separately; totals must not be added.

| Check | Result | Evidence / scope |
|---|---|---|
| Initial focused backend | Passed: 20; skipped: 1 | Configuration/parser checks and existing KYC API suite; real-Mongo opt-in initially disabled. |
| Backend/API and real Mongo regression run | Passed: 49; failed: 0; skipped: 0 | Configuration, KYC, partner management and unified submission; `AFS_PARTNER_MONGO_CHECK=1` started a disposable loopback replica set for transaction rollback. |
| Employee/access/Insurance regression selection | Passed: 41; skipped: 1; failed: 0 | Employee action permissions, permission flow regressions, Insurance employee visibility, configuration and KYC. The skipped real-Mongo case was executed separately. |
| Final expanded KYC/parser suite | Passed: 23; failed: 0; skipped: 0 | Includes no-agreement submission, later agreement publication, immutable historical acceptance, invalid PDF, failed storage replacement and real Mongo rollback. |
| Final notification-guard rerun | Passed: 2; failed: 0 | Optional publication/later version and no-agreement submission/history/storage-outage tests. |
| Focused frontend | Passed: 16 across 5 files | Product selection and Referral Partner tests. |
| Broader frontend | Passed: 102 across 18 files | Entire Customer Portal and Referral Partner component test directories. |
| Chromium responsive component journeys | Passed: 4 viewport scenarios | 390x844 portrait, 844x390 landscape, 768x1024 tablet, 1366x900 desktop. All ten loan choices send their original fixture IDs through the existing application call. No duplicates, overlap, horizontal overflow or browser exceptions. KYC custom-checkbox interlock, preview, publish/reload, upload status and later Yes publication exercised. |
| TypeScript | Passed | `tsc -b --noEmit` and production `tsc -b`. |
| Production frontend build | Passed | Vite: 564 modules; existing dependency-annotation and large-bundle warnings. |
| Full frontend ESLint | Passed with warnings | Zero errors, eight existing Fast Refresh warnings. |
| Changed backend source/new parser test Ruff | Passed | Both changed backend modules and new focused test module. |
| Full backend application Ruff | Failed: existing baseline | One I001 in untouched `backend/app/worker/worker_settings.py:10`. Not reformatted outside scope. |
| Existing KYC test-file Ruff | Failed: existing baseline | Existing import ordering and imported pytest fixture F811 at the real-Mongo test parameter. These were present before this change; test execution passes. |
| Git whitespace/scope review | Passed | Targeted source, tests, browser evidence and this report only; generated cache restored. |
| Production/live provider tests | Not run | No production access, S3 mutation, deployment or live customer testing authorized. Storage is mocked in API tests. |
| Full repository/all-module suites | Not run | Relevant regression selections above were run; no claim of an exhaustive repository test run. |

Early validation caught duplicate UI declarations introduced during editing; these were removed before the successful final TypeScript/build/browser checks. An initial browser fixture matched the wrong product endpoint; the harness was corrected to intercept `/portal-products`. An initial Ruff command used the wrong working-directory-relative path; corrected scoped and full-application commands are reported above.

## Exact changed/new files and reasons

| File | Reason |
|---|---|
| `backend/app/features/referral_partner_management/kyc.py` | Conditional agreement publication, sanitized agreement PDF annotations, PDF extension/malformed validation, immutable filename metadata and no empty-agreement notification job. |
| `backend/app/features/referral_partner_management/kyc_schemas.py` | Safe agreement default and hidden-required configuration validation. |
| `frontend/src/features/referral_partner_management/kycApi.ts` | Type optional compatibility setting and filename metadata. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | Yes/No control, upload feedback/filenames, checkbox interlock and protection explanation. |
| `frontend/src/features/customer/pages/ProductSelectionPage.tsx` | Loan-only display sorting, readable spaced cards, subtitle and prominent action/focus state. |
| `frontend/src/features/customer/pages/ProductSelectionPage.test.tsx` | Assert exact ten-product order, subtitle, count and bold name. |
| `tests/api/test_kyc_targeted_configuration.py` | Parser safety, compatibility default and checkbox persistence/validation tests. |
| `tests/api/test_partner_kyc.py` | Extend the existing fixture for optional agreements and test publication/version/history/storage-failure behavior. |
| `scripts/kyc-loan-targeted-ui-check.mjs` | Reproducible Chromium component/interaction/responsive evidence with synthetic intercepted API responses. |
| `docs/AFS_TARGETED_IMPROVEMENTS_IMPLEMENTATION_REPORT.md` | Current implementation, verification, limitations and rollback report. |

New screenshot artifacts (all under `docs/screenshots/kyc-loan-targeted-2026-12-07/`):

- `loan-products-390.png`, `loan-products-844.png`, `loan-products-768.png`, `loan-products-1366.png`: complete loan selection at each viewport.
- `kyc-configuration-390.png`, `kyc-configuration-844.png`, `kyc-configuration-768.png`, `kyc-configuration-1366.png`: completed KYC configuration at each viewport.
- `results.json`: machine-readable responsive journey results.

![Mobile loan products](screenshots/kyc-loan-targeted-2026-12-07/loan-products-390.png)

[Desktop KYC screenshot](screenshots/kyc-loan-targeted-2026-12-07/kyc-configuration-1366.png)

## Reproduction and limits

Backend: use `backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml` with `PYTHONPATH=backend;tests/api`, `DEBUG=false`; enable `AFS_PARTNER_MONGO_CHECK=1` for the existing disposable replica-set test. Frontend uses cached Node 22 at `frontend/node_modules/.cache/voice-node22/node.exe`; run Vitest for `src/features/customer` and `src/features/referral_partner_management`, TypeScript, ESLint and Vite from frontend.

Browser: start local Vite on `127.0.0.1:5188`, then run the new script from the repository root using cached Node 22. It generates a temporary component harness, derives real default fields from the backend model and intercepts API responses. Screenshots show real components and CSS outside the authenticated application shell. This verifies browser presentation and request mapping, not an end-to-end live-storage journey. Backend API suites independently validate PDF content/storage calls, submission and version integrity. No live S3 integration was run.

Unpublished edits retain the existing in-memory builder behavior; persistence occurs on publication. Publishing No deliberately excludes uploaded agreements from that new version. Upload later and select Yes before publishing to make the new agreement applicable. Existing form snapshots and locked KYC records are untouched. The pre-existing separate current-terms flow for further referral activity is preserved; this change does not rewrite registration history or introduce retroactive KYC submission requirements.

## Scope confirmation and rollback

No unrelated source files, Employee permissions, role mappings, grants, employee pages/navigation, commission/payout behavior, authentication, application submission logic, Insurance workflows, product identifiers or backend product definitions were changed. No production data, published versions, secrets or services were modified. No commit, push, deployment, migration or destructive Git operation was performed.

For rollback, revert only the listed source/test changes together after review. Preserve all saved KYC versions, documents and acceptance snapshots. Older backend code requires an agreement for future publication; already saved No versions remain readable through their empty agreement list. Do not delete historical objects or rewrite applications as rollback. Full repository lint remains limited by the unrelated baseline finding above.
