# AFS Partner Portal UI and access improvements

Date: 7 December 2026 (Asia/Kolkata). Local implementation only.

## Summary

Replaced the Partner Portal top navigation with one shared responsive sidebar and aligned frontend creation controls with the existing backend eligibility service. Dashboard and permitted history remain accessible to suspended and KYC-pending/rejected Partners. No Partner accounts, historical records, Employee permissions or commission/payout business rules were changed.

## Sidebar and responsive behavior

The existing `ReferralPartnerPortalLayout` still wraps every existing Partner route. Its ten destinations and Logout retain their existing paths and actions, in the requested order: Dashboard, Complete KYC, My Referrals, Add Customer, Generate Customer Link, Commission Rules, My Commissions, Payout History, Profile & Security, Notifications, Logout.

At widths of 768px and above, a sticky 256px sidebar stays beside the remaining content width and scrolls vertically if necessary. At narrower widths, a hamburger opens the same navigation using the existing focus-trapped, scrollable Modal. This mobile menu uses its existing opaque `solid` option, avoiding translucent entrance frames. Selection closes the menu; Escape/Close dismiss it and return focus to the menu trigger. Resizing to a desktop width closes the mobile overlay.

Navigation uses existing AFS icons, orange active surfaces, minimum 44px targets, subdued hover colors and visible keyboard focus outlines. Active links expose `aria-current=page`; nested security/commission pages and the related KYC-history/historical-leads pages retain the appropriate section highlight. Main content has `min-width:0`; existing tables retain their own internal overflow containers. Routes, page content and router history behavior are preserved.

## Exact eligibility rule

The actual Partner account enum is `approval_status`: `active`, `pending_approval`, `deactivated`. Suspension is represented by `deactivated`; no new suspended/inactive flag was added. New referral activity requires:

- Authenticated active `referral_partner` User with the existing password-change requirement satisfied.
- Partner profile `approval_status == active`.
- Partner profile `kyc_status == approved` and an approved stored KYC record.

Existing additional safeguards remain: KYC retention must not have expired, current agreements must be accepted, Owner referral-activity blocks remain effective, and product availability/allowlists remain enforced. The user-requested KYC/account conditions do not bypass these pre-existing restrictions.

## Frontend access controls

A shared Partner-only access context reads a new authenticated, read-only `/referral-partners/me/referral-access` endpoint. It refreshes on route changes, focus and every 15 seconds. Failed/unavailable checks fail closed for creation while leaving read navigation available. The response contains only eligibility, its safe reason and existing account/KYC statuses.

Add Customer and Generate Customer Link become disabled navigation buttons for ineligible Partners. Opening either URL directly renders a friendly restriction message without its form. My Referrals keeps list/detail/document viewing available, hides creation shortcuts, and disables draft editing, file uploads and submission actions. Historical Leads also hides its creation shortcut and prevents editing while ineligible.

Dashboard no longer redirects pending/rejected KYC to another page. It retains existing metrics and history links, with one status message prioritized as suspension, inactive account, KYC attention, pending KYC, then any remaining eligibility restriction. Suspended Partners retain Dashboard, KYC/history, referrals, commissions, payouts, notifications and security access under the existing ownership rules.

The refreshed UI is advisory; it cannot authorize a request. A status change occurring between UI refreshes is still rejected by the backend on the next write.

## Backend enforcement and endpoint audit

Existing `PartnerPortalService.eligible()` and `ReferralPartnerManagementService._require_active_partner()` remain the common authorization path. The latter now explicitly verifies the actor role/active User state in addition to the existing live profile and KYC checks. The eligibility transaction fence returns HTTP 403 when its trusted profile predicate fails. Existing concurrent transaction conflicts retain their normal retry behavior.

The eligibility method accepts an explicit read-only invocation for the access endpoint, so rendering navigation cannot reserve referral activity or mutate profile counters. Existing authentication responses and Owner/Employee dependencies are unchanged.

Reviewed paths:

| Operation | Existing enforcement retained |
|---|---|
| `POST /referral-partners/me/referrals` | `manual()` calls eligibility inside its existing transaction before creating canonical customer/application records. |
| `POST /referral-partners/me/customer-links` | `link()` checks eligibility and product restrictions inside its transaction. |
| Referral PATCH and action POST | Ownership resolution, current eligibility and existing version/state validation remain mandatory. |
| Referral document upload | Eligibility checked before upload and again in the commit transaction; existing storage cleanup retained. |
| Customer link claim | Resolves the actual referring Partner/User and checks their current eligibility before creation. |
| Customer submission of an attributed application | Existing `customer_submission_updates()` checks the referring Partner's current eligibility. |
| Legacy immediate Add Lead | Remains retired and forbidden, including for otherwise eligible Partners. |
| Referral/document/history reads | Existing Partner identity and attribution ownership checks remain; no active-account requirement was added to history reads. |

Frontend-supplied eligibility fields cannot override stored state. No new tenant/ownership bypass, public creation API or Employee permission was introduced.

## Owner suspension and reactivation

Existing Owner Activate/Deactivate actions are unchanged. Deactivate sets the existing Partner profile status and preserves its User session, KYC and financial records. Subsequent writes fail while reads remain permitted. Reactivation still requires current approved, unexpired KYC; it does not approve KYC itself. The existing Owner action rejects activation when KYC is pending. An approved reactivated Partner becomes eligible again, subject to the unchanged agreement/product/Owner-block rules.

## Files changed and why

| File | Reason |
|---|---|
| `backend/app/features/referral_partner_management/service.py` | Explicit actor role/active-state check and safe inactive-account denial in the existing shared eligibility guard. |
| `backend/app/features/referral_partner_management/portal_service.py` | Read-only eligibility option and HTTP 403 for failed live eligibility fence. |
| `backend/app/features/referral_partner_management/portal_router.py` | Authenticated Partner-only eligibility/status read endpoint. |
| `frontend/src/features/referral_partner_management/partnerAccess.ts` | Shared access response/context and consistent dashboard status-message selection. |
| `frontend/src/features/referral_partner_management/components/ReferralPartnerPortalLayout.tsx` | Shared sidebar, icons, active states, mobile menu and status refresh lifecycle. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerDashboardPage.tsx` | Preserve dashboard access and show current status without redirecting pending KYC. |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Direct-URL creation guards and read-only historical referral controls for ineligible Partners. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerLeadsPage.tsx` | Keep historical leads readable while withholding new-referral/edit actions when ineligible. |
| `frontend/src/features/referral_partner_management/components/ReferralPartnerPortalLayout.test.tsx` | Navigation, active state, menu/keyboard behavior, direct URLs, eligibility messages, failure handling and focus-refresh tests. |
| `tests/api/test_partner_portal_access.py` | Six-condition eligibility matrix, live suspension/reactivation, trusted-state enforcement, historical reads and read-only/role-scoped endpoint checks. |
| `scripts/partner-portal-ui-check.mjs` | Extend the existing real API/Mongo browser journey for dashboard access, disabled controls, mobile menu, every navigation destination, reload/back/forward and suspended direct URLs. |
| `docs/AFS_PARTNER_PORTAL_UI_ACCESS_IMPROVEMENTS_REPORT.md` | Implementation, evidence, results and rollback documentation. |
| `docs/screenshots/partner-portal-ui-access-2026-12-07/*.png` | Synthetic local browser evidence for the affected views and existing workflow regressions. |

## Validation

Runs overlap; totals are not additive.

| Check | Result |
|---|---|
| Backend/API regression selection | **67 passed, 0 failed, 0 skipped.** New eligibility matrix plus existing Partner referrals, KYC, portal security/isolation, finance, management and Employee action permissions. Real-Mongo opt-in enabled. |
| Full frontend suite | **605 passed across 113 files, 0 failed.** Includes existing auth, Employee, customer, Partner and other CRM components. |
| Final focused Partner frontend selection | **26 passed across 5 files, 0 failed.** Includes the two final related-route active-state checks. |
| TypeScript | Passed: `tsc -b --noEmit` and production `tsc -b`. |
| Frontend ESLint | Full run: zero errors, eight existing Fast Refresh warnings. Final scoped Partner run: passed. |
| Production build | Passed; 565 modules. Existing Zod annotation and large-bundle warnings remain. |
| Changed backend/new test Ruff | Passed for all three changed backend modules and the new API test. |
| New API test formatting | Passed. |
| Existing backend-module formatting | Existing failures in all three edited modules, independently confirmed against their HEAD versions. Only targeted lines changed; no broad reformat was performed. |
| Full backend application Ruff | Existing unrelated I001 in `backend/app/worker/worker_settings.py`; not modified. |
| Git diff/whitespace | Passed; generated TypeScript cache restored. |
| Production/live services | Not run or modified. API/browser storage uses synthetic private object storage; no live S3 or production data was used. |

Backend command: `backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_portal_access.py tests/api/test_partner_referrals.py tests/api/test_partner_kyc.py tests/api/test_partner_portal_security.py tests/api/test_partner_finance.py tests/api/test_referral_partner_management.py tests/api/test_employee_action_permissions.py -q`, with `PYTHONPATH=backend;tests/api`, `DEBUG=false`, `AFS_PARTNER_MONGO_CHECK=1`. Disposable loopback MongoDB replica sets test real transaction rollback/concurrent referral guarantees and are cleaned up by the existing fixtures.

Frontend uses the repository-cached Node 22 executable at `frontend/node_modules/.cache/voice-node22/node.exe`, running Vitest, TypeScript, ESLint and Vite from frontend. No dependencies or system runtimes were changed.

## Browser verification and evidence

Production-build Chromium journey: **3 passed, 0 failed** at widths **390, 768 and 1366px**. It runs the real authenticated app, local API and disposable MongoDB, with synthetic private-storage/provider responses. It covers pending KYC dashboard access, KYC approval/Owner activation, existing manual customer creation/document upload/review/submission, customer-link claim/submission, finance/payout regression and suspended Partner read access with HTTP 403 for new links.

The extended navigation checks exercise every main read destination, mobile open/select/close/Escape, active state, direct URL guards, refresh, browser back/forward and page overflow. Screenshot review prompted the final opaque mobile-menu option. The final production-build rerun passed all three scenarios (3 passed, 0 failed, 0 skipped; 96.85 seconds), including the opaque mobile menu and suspended direct-URL restriction.

Evidence directory: `docs/screenshots/partner-portal-ui-access-2026-12-07/`. For each width, `approved-dashboard`, `kyc-submitted`, `referral-submitted`, `customer-direct-referral`, `rejected-kyc`, `suspended-partner` and `owner-partial-payment` PNGs document the named synthetic journey stage. `mobile-navigation-390.png` documents the responsive navigation overlay.

[Desktop dashboard](screenshots/partner-portal-ui-access-2026-12-07/approved-dashboard-1366.png) ? [Mobile navigation](screenshots/partner-portal-ui-access-2026-12-07/mobile-navigation-390.png) ? [Suspended Partner dashboard](screenshots/partner-portal-ui-access-2026-12-07/suspended-partner-390.png)

Initial failures were investigated: four new UI assertions matched both dashboard and sidebar payout links and were scoped to navigation; two added related-route tests exposed missing `aria-current` on historical routes and were fixed with explicit shared route matching. The development-server browser run passed mobile and failed tablet/desktop after authenticated refresh with a blank page; the production-build run passed all three. Existing authentication code was left unchanged. The full frontend suite emits existing jsdom canvas-not-implemented diagnostics but passes; real browser signature/upload coverage passes separately.

## Remaining limitations and rollback

Eligibility controls can lag an Owner change by up to the next 15-second poll or focus/navigation refresh. This does not permit a write: server eligibility is checked on subsequent creation/submission requests. No push/SSE channel was added. Development-server authenticated-refresh behavior and the unrelated lint/formatting baseline remain outside this scoped change. No claim is made of live-provider or production UAT.

Rollback consists of restoring only the listed source/test files and removing the added eligibility endpoint/context. Restore frontend and backend together. No database migration or cleanup is needed: no account, KYC, referral, commission or payout history was rewritten. Existing records and their ownership remain intact.

No Employee permission definitions, IDs, grants, role mappings, Employee pages/navigation, Loan or Insurance workflow code, KYC requirements/review/approval logic, commission calculations, payout processing or historical data were changed. No commit, push, deployment, production restart, production configuration change or production-data operation was performed.


## Follow-up: visible button surfaces

Replaced the orange underlined dashboard shortcuts with the existing shared secondary-button styling, and styled the Partner metrics View referrals action as a filled primary button. The Owner metrics action retains its existing presentation. Inactive sidebar destinations now have explicit borders and neutral backgrounds, with wider vertical separation; active navigation retains the orange fill. Logout and disabled actions also have distinct button surfaces. Existing route targets, access checks and navigation semantics are unchanged.

Additional changed file: `frontend/src/features/referral_partner_management/components/PartnerMetrics.tsx`, for Partner-only View referrals presentation. Dashboard and shared portal-layout styling were adjusted in their already listed files. Focused Partner frontend verification: 26 tests passed across five files.

Follow-up checks: TypeScript, scoped ESLint, production build and Git whitespace checks passed. The real API/MongoDB desktop Chromium journey passed (1 test, 31.68 seconds); the refreshed `approved-dashboard-1366.png` shows the button surfaces. No backend or eligibility behavior changed in this presentation correction.
