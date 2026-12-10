# Three Customer and Document Collection Fixes

Validated locally on 10 December 2026. Scope: the three issues in the supplied assignment. Starting worktree was clean on `main` at `a66ffd6`.

## Findings and implementation

### 1. Document Collection contact and account status

The grouped projection depended on Customer/Lead contact fields, so a PIN account without a completed Customer profile lost its mobile. Drafts inherited Customer account status and profile-first names; accounts without applications were absent entirely.

The existing aggregation now derives draft names and valid mobile values from the saved, visible form schema. Submitted records retain the existing profile-first name and customer/account mobile fallback. Draft account status is Draft; the existing application-status label remains Pending. No change was made to the View route or details modal.

A read-only union adds active, verified PIN customer accounts without any application or explicitly linked Document Collection lead. It matches exact user IDs, never names or phone numbers. These rows show Name unavailable, registered mobile and Not recorded. They have zero applications and null primary application, so they have no fabricated View, transfer or assignment action. No Customer, draft or application is inserted. Authentication secrets are excluded from the union projection.

Registration-only accounts are unassigned: they are visible only through existing broad visibility (Owner or existing Leads Assign grant), not to employees restricted to their own assignments. Requesting the unassigned filter does not bypass that restriction. Search, sort, grouped pagination and existing filters remain in the aggregation. The existing account-status selector adds Draft and Not recorded. Grouped totals include account-only contacts; the existing tab badge continues counting actual lead/application records, not registrations.

### 2. Document Collection assignment

The existing engine already has a shared selected employee pool and independent Fresh/Document Collection cursors. The defect was upstream: starting a direct PIN application inherited a historical manual lead assignee using only mobile/product, skipping the rotation entirely.

Direct PIN applications now inherit a lead assignee only when the lead is linked to the exact user and Customer. A first application without a profile enters the existing rotation. Continuing PIN customers also reject unrelated historical leads. Legacy customer matching and genuinely linked manual assignments retain their behavior. The rotation engine, selected pool, eligibility rules, manual assignment endpoints and transfer endpoints are unchanged.

Baseline proof: running the new six-applicant regression against the committed pre-fix service intentionally failed: all six inherited the historical employee and had no assignment sequence. With the fix, six concurrent applicants alternate employee 1,2,1,2,1,2 with sequence -1 through -6; applicant 7 continues at employee 1. An additional PIN application consumes the next appropriate slot, while an authenticated linked manual assignment consumes no turn. Historical manually assigned lead documents remain unchanged.

The existing six-employee regression passed: eight Fresh Leads leave the next employee at 3; nine Document Collection applications leave the next employee at 4. The next Fresh/Document Collection assignments go to 3/4 independently. Existing concurrency, retry/failure recovery and transfer tests also passed.

### 3. Application-to-profile mapping

Shipped form keys were missing from the existing onboarding alias map, causing duplicate profile inputs or missing values. Frontend and backend now recognize these aliases together:

| Profile field | Additional shipped form keys |
| --- | --- |
| Email | email_id, personal_official_email_id |
| PAN | pan_card_number |
| Aadhaar | aadhaar_card_number |
| Address line 1 | current_residential_address_with_pin_code |

Existing full-name, date-of-birth, gender and other aliases remain. Recognized gender values normalize to the existing lowercase profile values. Combined address text is preserved verbatim; unknown required string address components remain empty as permitted by existing profile setup. No city, state or PIN is guessed. Verified account mobile remains authoritative even when a draft contains a different contact mobile. PAN/Aadhaar continue through existing encryption. Profile creation uses the existing submission transaction; established authoritative profiles and workflow processing remain intact.

## Exact changed-file manifest

| File | Reason |
| --- | --- |
| backend/app/features/customer/application_onboarding.py | Recognize shipped fields, normalize gender and preserve partially structured addresses. |
| backend/app/features/customer/identity_name.py | Optional draft-first name resolution used only by this list. |
| backend/app/features/customer/service.py | Require actual PIN customer linkage before inheriting historical assignment. |
| backend/app/features/leads/document_collection.py | Contact/status projection, safe account-only union and scoped filters. |
| frontend/src/features/customer/applicationProfile.tsx | Reuse shipped application fields instead of asking twice. |
| frontend/src/features/customer/applicationProfile.test.tsx | Regression for shipped-field reuse. |
| frontend/src/features/leads/pages/DocumentCollectionPage.tsx | Draft account label, account-only display and status filter options. |
| frontend/src/features/leads/pages/DocumentCollectionPage.test.tsx | Draft/View and registration-only action regressions. |
| scripts/new-customer-registration-ui-check.mjs | Opt-in integrated browser checks for these three issues. |
| tests/api/test_three_customer_document_fixes.py | Isolated Mongo integration, scope, assignment, profile and browser regressions. |
| docs/THREE_CUSTOMER_AND_DOCUMENT_COLLECTION_FIXES_REPORT.md | Consolidated implementation and validation evidence. |

## Contracts and persistence

No new routes, permission definitions, migrations, collections, persisted schema fields or configuration screens. The existing grouped endpoint can return an account-only group with application_count=0 and primary=null. Draft customer_status is draft; not_recorded is an added status-filter value mapped to absent account status. Mobile is available on groups/children. All account-only records are projections. Existing application details contracts and mutation endpoints are preserved.

## Validation

- Final combined focused backend run: 12 passed, 2 deselected (new API regressions, pipeline stage-budget checks and route denial).
- New real-Mongo API suite: 3 passed (browser deselected), covering account-to-draft-to-submission, contact/status search and filters, scoped access including unassigned bypass, profile/encryption, concurrent two-person assignment, manual linkage and authoritative existing profiles.
- Existing independent rotation, employee transfers and registration suites: 26 passed, 1 browser test deselected; real Mongo rotation and transaction checks enabled.
- Document Collection HTTP/correction/lifecycle, customer PIN registration/integration, customer, employee action permissions and assignment enhancement suites: 94 passed against isolated local Mongo.
- Frontend affected-area regression: 20 files, 127 tests passed. Final focused rerun: 2 files, 16 tests passed.
- Integrated real-Mongo/browser test: 1 passed, 3 API tests deselected. Actual local API and production frontend preview; mocked SMS, disposable accounts. Checks registration/OTP, account-only listing, draft name/mobile/status and existing modal, submission/profile, six alternating assignments, unchanged Fresh cursor and historical leads, existing login/additional loan and employee view at widths 390, 768 and 1366.
- TypeScript check passed; production build passed; scoped frontend ESLint and backend Ruff passed; Git whitespace check passed.

Browser harness correction during validation: its Owner context initially reset an already-consumed refresh token during navigation. The harness now initializes only a missing token; the integrated rerun passed. New UI assertions were scoped to the table because filter options intentionally share Draft/Pending labels. No existing assertions were weakened.

Validation caveats: backend commands require the backend PYTHONPATH and `-c backend/pyproject.toml` (asyncio auto mode); invocations without these failed collection/async setup and are not counted as product failures. Existing tooling warnings include pytest async/deprecation warnings, dependency annotations and the Vite bundle-size advisory. No production testing was performed. Registration-only contacts intentionally remain hidden from self-scoped staff because no assigned ownership exists.

## Change control

Employee permission IDs, mappings and grants are unchanged. Registration/OTP/PIN/login implementation, submission/workflow rules, Fresh rotation engine, manual assignments/transfers and unrelated modules are unchanged. No production data/services, secrets or configuration were modified; no customer/application data was deleted. No commit, push or deployment was performed. Generated TypeScript build cache was restored to its starting bytes.
