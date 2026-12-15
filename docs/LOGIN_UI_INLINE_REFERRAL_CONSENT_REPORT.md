# Login UI, navigation and inline referral consent

15 December 2026, Asia/Kolkata. Implemented locally. No commit, push, deployment, production service restart, production data access/change or configuration change.

## Changes

Customer remains the default at `/login`. Each mode now offers exactly the other two modes at the top-right, following the assignment's navigation table. The current mode is identified by its centered orange heading, rather than adding a third selectable button. Employee/Partner no longer need an extra Customer navigation control inside the form. Query parameters, browser history, fresh form mounting, credential/error clearing and late-response guards remain in use. Backend `login_context`, Owner access through Employee mode and explicit Employee-membership rules are unchanged.

Login-only CSS reduces brand/card spacing while retaining readable fields, existing navy/orange styling and natural mobile scrolling. Navigation is separated from the logo. Recovery/registration pages do not receive the compact login class.

The standalone “Authorize referral application” page is removed. The existing `ApplicationPage` renders the selected product's initial fields and profile fields, alongside the explicit referral checkbox and referring Partner name. This uses its existing workflow-adapter mechanism, not a second application form or new consent page/modal.

## Consent and application creation

The backend claim requires consent **before** it creates a referral draft. Consequently, the initial existing-form view holds entries in memory only. It does not create an application, autosave to the server, upload documents, assign an employee or claim attribution until the customer explicitly checks authorization and continues. A visible message explains that these entries have not yet been saved. Leaving or refreshing before authorization discards these unsaved entries but preserves the referral URL/context; no application is created.

After validation and explicit consent, the existing claim endpoint validates the token, Partner eligibility, product and customer ownership. Its existing transactional/idempotent creation and per-customer reusable-link behavior remain. The exact consent value is passed from the checkbox. Accepted consent and its timestamp are recorded in the existing flexible `partner_attribution` metadata. The canonical application is then loaded; initial entered values are merged with any existing draft values, preserving other answers. Basic pending name/email are exposed only on the owned link application's response, so the entered name is retained without exposing sensitive pending values. The wizard continues at the next section rather than repeating the completed first section. Submitted applications are opened without editing. Existing draft/document/upload/employee processing then continues through the original APIs.

The canonical form displays referral authorization only for link-origin applications. Unchecking it blocks submission with a validation message. The actual checkbox value is sent to submission; the backend rejects an explicit false value and rejects absent consent evidence. Existing stored explicit authorization can be reused by compatible older callers; it is never inferred from login, registration or visiting a link.

Legacy link drafts without stored evidence are shown unchecked. They require a fresh explicit submission consent value; no dates or consent flags are invented or backfilled. Genuine new acceptance is recorded together with the successful submission update. Existing explicitly false stored authorization is rejected for review rather than overridden by a client assertion.

Non-referral and manually assisted Partner applications do not acquire this checkbox. Non-referral submission retains its original API call and behavior. Canceling/leaving the pre-consent form or using an invalid/expired token cannot create an attributed application. Existing authentication, PIN/OTP registration and referral return navigation remain intact.

## Necessary API and persistence changes

- Existing validated public token resolution adds selected `product_id` and referring `partner_name` so the existing form can load the correct schema before creation. It exposes no customer, employee or authentication data. The claim still derives attribution/product from the stored token, not the browser.
- Existing application detail adds nullable `referral_authorization`; only link-origin applications populate it.
- Existing submission accepts optional `referral_consent` to carry the actual form value, while existing saved explicit consent remains usable by compatible clients.
- No new collection, database model, migration, index, permission or parallel link system. Consent evidence uses the existing attribution dictionary; no production backfill or schema operation was performed.

## Exact changed files

| File | Reason |
|---|---|
| `frontend/src/features/auth/pages/LoginPage.tsx` | Other-two-mode navigation and centered orange current-mode heading. |
| `frontend/src/features/auth/components/AuthPageLayout.tsx` | Login-specific compact layout hook; retain shared auth-page defaults. |
| `frontend/src/features/customer/portal.css` | Scoped login spacing, field/card sizing and logo/navigation separation. |
| `frontend/src/features/auth/pages/LoginPage.test.tsx` | Assert the requested two-mode navigation and centered current-mode heading. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | Resolve token and reuse existing application form before consent; claim/save/navigate only after actual acceptance. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.test.tsx` | Real application-form integration, no premature claim, no standalone authorization page, preserved existing answers. |
| `frontend/src/features/referral_partner_management/portalApi.ts` | Additive validated context response fields. |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Adapter-supported pre-draft form and inline referral validation; retain normal workflow. |
| `frontend/src/features/customer/api.ts` | Optional authorization detail and actual consent submission value. |
| `backend/app/features/referral_partner_management/portal_router.py` | Return safe product/Partner context from existing token resolution. |
| `backend/app/features/referral_partner_management/portal_service.py` | Record explicit accepted claim consent and timestamp in existing attribution. |
| `backend/app/features/customer/schemas.py` | Additive response/request consent fields. |
| `backend/app/features/customer/mappers.py` | Expose link-only authorization evidence without defaulting absent evidence to true. |
| `backend/app/features/customer/service.py` | Enforce consent before submission; record real legacy acceptance in the existing successful submission update. |
| `tests/api/test_partner_link_management.py` | Real-Mongo tests for pre-consent rejection, saved evidence, false submission, legacy missing evidence and genuine acceptance. |
| `tests/api/test_partner_link_browser.py` | Assert both final customer names, proving profile handoff without re-entering the name after consent. |
| `scripts/partner-link-management-ui-check.mjs` | Exact viewport heights, two-button navigation, centered headings, logo clearance, desktop scrolling and inline-consent browser assertions. |
| `scripts/partner-portal-ui-check.mjs` | Update existing broad journey to consent inside the application form; preserve later workflow assertions. |
| `docs/LOGIN_UI_INLINE_REFERRAL_CONSENT_REPORT.md` | Consolidated report. |

The working tree was clean at task start. Earlier committed work was preserved. No unrelated files or existing tests were deleted.

## Validation

| Check | Executed result |
|---|---|
| Broad auth/PIN/login-context/Partner-access/customer/referral run | 119 cases passed; one new test initially expected HTTP 400 instead of the existing API's HTTP 422 validation response. Corrected and rerun below. |
| Final Customer/referral/real-Mongo lifecycle and consent regression | **48 passed**, including both new consent cases with the correct HTTP 422 contract. |
| Final focused consent and basic-profile handoff checks | **2 passed**, overlapping the 48 cases, after adding sensitive-field exclusion/name-preservation assertions. |
| Final auth/customer/referral frontend regression | **197 passed, 34 files** |
| TypeScript | Passed (`tsc -b`) |
| ESLint, full frontend | 0 errors, 8 existing Fast Refresh warnings; introduced hook dependency warnings were fixed. |
| Ruff, changed Python files | All checks passed |
| Production frontend build | Passed; existing third-party annotation and bundle-size warnings remain. |

Counts overlap between runs and must not be added as unique cases. Backend authentication implementation was not changed; the broad run exercised Owner/Employee/Partner/Customer context rejection, explicit Employee access, PIN, lockout, audit, logout and related regressions.

### Final production-build browser results

| Viewport | Login navigation/layout and inline-referral journey |
|---|---|
| 360 × 800 | Passed |
| 390 × 844 | Passed |
| 768 × 1024 | Passed |
| 1366 × 768 | Passed |

Final focused browser suite: **4 passed**. At each size it checks all three login modes, exactly two navigation options, centered headings, cleared credentials, refresh/back/forward, no duplicate headings, logo clearance and no horizontal overflow. At 1366 × 768 it asserts no vertical scrollbar for each normal login mode; the measured Customer Login document height is 768 px for a 768 px viewport. Mobile uses natural content height rather than clipping or hiding overflow.

The same journeys verify direct referral login with no consent/product login box, no standalone authorization screen, no claim request before checkbox acceptance, the checkbox inside the existing application form, unchecked submission blocked, existing/new Customer PIN/OTP paths, correct customer names without canonical re-entry, one shared link/two independent submissions, lifecycle operations and unusable-link rejection. Existing real-Mongo tests cover claim retry/concurrency without duplicate applications.

Final existing broad Partner browser suite: **3 passed** at 390/768/1366 px, retaining Owner/Partner authentication, KYC review/rejection, manual and Customer referrals/documents, commission/payout views and suspension restrictions. These are additional workflow journeys, not duplicate claims of the four exact-height layout checks. Final mobile login/application and desktop screenshots were reviewed.

Initial responsive checking caught a desktop scrollbar and screenshot review caught logo spacing that a heading-only clearance check missed. Login spacing was adjusted and the browser assertion strengthened to measure the logo itself. Existing assertions were retained rather than relaxed. Tests use disposable loopback replica-set MongoDB, dummy customers/Partners and mocked OTP/storage transport. No actual SMS or production data was used.

The final handoff was also checked without refilling the canonical first screen: the browser asserts the submitted customers' exact names, and backend detail tests ensure only pending name/email can be returned for the link draft. Existing answers are merged, not replaced. No test assertions were removed to conceal failed consent, layout or profile behavior.

Reproduction from the repository root (PowerShell, project-local Python/Node):

```powershell
$env:PYTHONPATH='backend;tests/api'
$env:AFS_PARTNER_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_login_context.py tests/api/test_auth.py tests/api/test_pin_auth.py tests/api/test_partner_portal_access.py tests/api/test_partner_referrals.py tests/api/test_customer.py tests/api/test_partner_link_management.py -q
$env:AFS_LINK_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_link_browser.py -q -s
$env:AFS_PARTNER_BROWSER_CHECK='1'
$env:AFS_FRONTEND_VALIDATION_ROOT='D:/AFS crm project/frontend'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_portal_browser.py -q -s
```

Frontend commands from `frontend`: `vitest run src/features/auth src/features/customer src/features/referral_partner_management --maxWorkers=2`, `tsc -b`, `eslint .`, `vite build`. Browser runs use existing local Chrome and Node 22 test infrastructure. Local test logs and screenshots are kept in ignored node_modules cache directories.

Logs: `frontend/node_modules/.cache/login-ui-refinement/logs`. Screenshots: `frontend/node_modules/.cache/partner-links`. Generated TypeScript build metadata was restored to its original tracked content. Final diff whitespace/scope checks passed, temporary root artifacts were archived, and test-owned preview/API/MongoDB/browser processes were shut down. No remaining implementation blocker is known.

## Limits and scope protection

Before consent, no server draft can exist under the mandatory claim rule; pre-consent entries therefore remain unsaved in memory. Once explicitly authorized, normal server draft recovery and autosave resume. API additions require the matching frontend/backend implementation to be released together by the user.

Production deployment and real SMS delivery are unverified. Existing Python dependency/deprecation, third-party Zod annotation and bundle-size warnings remain outside scope. Roles, permission grants/mappings, KYC/agreement/suspension rules, commission/payout rules, loan processing, link management, auto-assignment, document business rules, Daily Update, Dev Tracker, Registered Customers and Bin were not modified.
