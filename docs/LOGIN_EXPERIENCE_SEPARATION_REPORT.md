# Login experience separation

15 December 2026, Asia/Kolkata. Local implementation; no commit, push, deployment, production data/configuration change or production service restart.

## Layout and routing

Previously, Customer and combined Employee / Partner tabs shared a login page, with inactive forms remaining mounted. `/login` now defaults to Customer Login. Employee and Partner are separate top-right buttons; orange indicates the selected mode. `/login?mode=employee` and `/login?mode=partner` survive refresh and browser history. Unknown modes default to Customer. A Customer Login button returns staff modes to the default form. Existing dark navy background, logo, orange theme and card remain.

Only the selected form is mounted. Switching modes clears credentials, employee-access selection and errors. Late password/PIN responses from an unmounted form cannot install a client session.

## Customer, Employee and Partner behavior

- Customer retains existing mobile/PIN, Show PIN, Forgot PIN, Create New Account and legacy account migration controls. Existing PIN, registration, OTP and recovery endpoints are unchanged.
- Employee reuses the password form, visibility toggle, Forgot password and exact checkbox text: “Use Employee access added to an existing Customer / Partner account”. The checkbox requests only the existing explicitly granted Employee membership. It does not create grants. Owner login remains available here using the existing Owner role and permissions.
- Partner reuses the same mobile/password authentication form, visibility and recovery controls, without the Employee checkbox. Its accepted role is `referral_partner`; the existing portal redirect, suspension and KYC/agreement restrictions remain.

## Backend role isolation

Inspection found that the original form discarded wrong-role results only after the backend had issued tokens/session records. Frontend rejection alone could not satisfy the requested “failed login creates no session” guarantee.

The existing `/api/v1/auth/login` request therefore accepts one optional `login_context`: `customer`, `employee` or `partner`. After existing explicit Employee membership resolution, the server compares the actual effective role against the context **before** password-login session issuance. Employee context accepts existing Employee and Owner roles; Partner context accepts only Referral Partner; Customer context accepts only Customer. A context never creates or grants membership. Wrong contexts use existing generic credential failure, lockout and audit handling. Existing API callers omitting the field remain compatible. Existing `login_role=employee` behavior and membership checks remain unchanged.

No collections, indexes, migrations, role mappings, permissions, grants, hashing, token/session policy, geofencing, rate limits or SMS configuration were changed.

## Referral consent decision and flow

The backend requires `customer_consent=true` before claiming/creating a referral application. The user explicitly approved **a separate consent step after successful Customer Login**. The backend requirement was not removed and consent is never inferred from login or registration.

Valid referral URLs open Customer Login directly, with no intermediate unauthenticated referral landing page, selected-product box or consent checkbox. Existing return navigation carries the token through PIN login or registration/OTP/PIN creation. Token validity is checked server-side before proceeding. After authentication, the existing referral route displays the selected product and explicit authorization checkbox. Continue is disabled until accepted; only then does the existing claim endpoint receive explicit consent. Cancel opens existing customer applications without creating an attributed application. Previously stored, unexpired explicit consent remains token-specific.

Invalid tokens cannot create an application and offer normal Customer Login. Signed-in staff can sign out and use Customer Login. Signed-in customers can explicitly continue with their account or choose another. Switching to staff login does not send staff into a customer referral claim. Existing link generation, reuse, WhatsApp, expiry, reactivation, deletion, attribution and submission services are untouched.

## Exact files changed

| File | Reason |
|---|---|
| `backend/app/features/auth/schemas.py` | Optional typed login context on the existing request. |
| `backend/app/features/auth/router.py` | Pass context to existing authentication service. |
| `backend/app/features/auth/service.py` | Reject context/effective-role mismatches before session creation, reusing credential failure behavior. |
| `frontend/src/features/auth/api.ts` | Send optional context using existing password endpoint. |
| `frontend/src/features/auth/components/AuthPageLayout.tsx` | Optional top-right navigation and space to avoid overlap; other auth pages unchanged. |
| `frontend/src/features/auth/components/LoginForm.tsx` | Context parameter, Employee-only checkbox and guard against stale form responses. |
| `frontend/src/features/auth/components/PinAuthPanel.tsx` | Prevent an unmounted PIN form from installing a late session. |
| `frontend/src/features/auth/pages/LoginPage.tsx` | Three query-driven modes, fresh forms, no combined tabs or referral product/consent UI. |
| `frontend/src/features/auth/pages/LoginPage.test.tsx` | Update old combined-tab assertions to the requested separate modes; add clearing and URL-mode assertions. |
| `frontend/src/features/auth/pages/LoginPage.referral.test.tsx` | Assert no login consent/product UI or fabricated consent; preserve registration return and invalid-token blocking. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | Approved post-authentication consent step using the existing token claim route. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.test.tsx` | Verify application claim requires authenticated explicit consent. |
| `tests/api/test_login_context.py` | Backend role matrix, no-session rejection, no automatic grants and explicit Employee membership cases. |
| `tests/api/test_partner_link_browser.py` | Add required 360 px case to existing isolated browser harness. |
| `scripts/partner-link-management-ui-check.mjs` | Separate-mode UI/history/clearing checks and post-login consent in existing PIN/OTP journeys. |
| `scripts/partner-portal-ui-check.mjs` | Update broad Partner journey to separate login modes and approved consent placement while retaining later workflow assertions. |
| `docs/LOGIN_EXPERIENCE_SEPARATION_REPORT.md` | Consolidated implementation, approval and validation report. |

The working tree was clean when this assignment began. Changes from earlier assignments were already present in HEAD and are preserved. No old tab component or unrelated file was deleted.

## Validation

Tests use disposable dummy data; browser OTP transport is mocked and no SMS is sent.

| Check | Executed result |
|---|---|
| Auth/PIN/Partner access/referral backend regression | 76 passed |
| Final focused login-context matrix, including explicit Employee memberships | 16 passed |
| Real MongoDB replica-set link lifecycle/ownership/eligibility/concurrency regression | 9 passed |
| Auth/customer/referral frontend regression | 197 passed across 34 files |
| Focused login/referral UI after final history-key fix | 13 passed |
| TypeScript | Passed; production compilation succeeded |
| ESLint, entire frontend | 0 errors; 8 existing Fast Refresh warnings |
| ESLint, final changed frontend files | Passed with no output |
| Ruff, changed Python files | All checks passed |
| Production frontend build | Passed; existing third-party annotation and bundle-size warnings |
| Existing broad Partner browser journey, 390/768/1366 px | 3 passed |
| Final login/history/referral production-build browser journey, 360/390/768/1366 px | 4 passed |

Counts overlap: the 76-test backend batch includes the original 14 context cases, and the 13 focused frontend cases are included in the broader frontend coverage. They must not be summed as unique tests.

The broad Partner browser regression retains actual Owner and Partner password authentication, KYC review/rejection, manual/customer referrals, documents, commission-rule and payout views, and suspension checks. The focused browser journey additionally checks all three login surfaces, query-mode refresh, back/forward, cleared credentials, absence of duplicate headings, button/branding separation, horizontal overflow, and existing/new Customer PIN/OTP referrals using one reusable link.

All four required widths passed against the final production build. Mode buttons did not overlap branding and no horizontal overflow was detected. Existing and newly registered customers each completed the separate consent step and submitted correctly attributed applications through the same referral link. Mobile/tablet screenshots were inspected; the screenshot helper waits for finite entry animations before capturing the final presentation. Screenshots remain in ignored `frontend/node_modules/.cache/partner-links`; task logs are archived in ignored `frontend/node_modules/.cache/login-separation/logs`.

Browser history initially exposed duplicate headings caused by identical sibling React keys on the heading and form. The heading key was removed and the form key made distinct. Focused UI tests and the production build were rerun. Initial matrix fixture failures from an incomplete dummy Employee profile were corrected using the existing complete Employee model; no production model or assertions were weakened. An overly concurrent initial frontend run was replaced with two-worker execution, without changing assertions or test timeouts.

Reproduction from the repository root (PowerShell, project-local Python/Node):

```powershell
$env:PYTHONPATH='backend;tests/api'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_login_context.py tests/api/test_auth.py tests/api/test_pin_auth.py tests/api/test_partner_portal_access.py tests/api/test_partner_referrals.py -q
$env:AFS_PARTNER_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_link_management.py -q
$env:AFS_LINK_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_link_browser.py -q -s
$env:AFS_PARTNER_BROWSER_CHECK='1'
$env:AFS_FRONTEND_VALIDATION_ROOT='D:/AFS crm project/frontend'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_portal_browser.py -q -s
```

Frontend commands from `frontend`: `vitest run src/features/auth src/features/customer src/features/referral_partner_management --maxWorkers=2`, `tsc -b`, `eslint .`, and `vite build`. Local Chrome and the existing Node 22 infrastructure were used. No real SMS/storage service or customer identity was used for browser testing.

## Existing warnings and scope limits

Existing Fast Refresh lint warnings, third-party Zod annotation/build-size warnings and Python dependency/deprecation warnings remain outside scope. Production deployed behavior and real SMS delivery are not inspected or claimed as verified. No production data, configuration or services were accessed or changed.

No remaining implementation blocker was identified. The required consent-placement conflict was resolved by the user's explicit approval. Final whitespace/scope review passed; generated TypeScript build metadata was restored to its original tracked contents and temporary root-level test logs were archived. Test-owned MongoDB, browser and preview processes were shut down by fixture cleanup.

Unrelated loan, employee, Partner/customer portal, KYC, agreement, commission, approval, auto-assignment, Bin and Dev Tracker workflows and permission definitions were not modified. Scope-specific regression results substantiate the tested flows, rather than implying every production condition was observed.
