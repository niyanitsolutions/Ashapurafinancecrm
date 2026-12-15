# Referral customer link management implementation

Date: 14 December 2026 (Asia/Kolkata). Local implementation only; no commit, push, deployment, production configuration change, service restart or production data access.

## Confirmed code-level causes

- Link claiming recorded one global customer/application and marked the token used. This prevented independent customers from using the same referral URL.
- The stored token hash could validate a URL but could not reconstruct it for later copying. The existing page exposed no lifecycle controls.
- The public referral route rendered an intermediate landing page. Registration completion ignored the referral return path.
- Customer authentication errors used low-contrast translucent red styling; field errors had no contrasting container.

These findings concern the inspected local code. Production data, deployed version and operational configuration were not inspected or changed.

## Implemented behavior

The existing Generate Customer Link page now lists paginated links with product names, formatted IST creation/expiry dates, lifecycle badges, Copy / Reuse Link, WhatsApp sharing, and confirmed Expire, Reactivate and Delete actions. Reuse copies the original URL without generating another token. Delete soft-deactivates only the link and records the actor/time in existing audit infrastructure.

Claims are customer-specific and reuse an existing application only for that customer, link, partner and product. Separate customers can apply through the same token. Backend attribution comes exclusively from the validated stored link; browser-supplied partner/product values cannot override it. Request-key replay cannot return an application belonging to another referral context. Existing canonical application creation, submission mode, review, document and commission services remain in use.

Resolve and claim recheck existing Partner eligibility. Expiry, deletion, Owner revocation, suspension, KYC, agreement and product restrictions cannot be bypassed. Reactivation preserves the original deadline and token; a link past its original deadline requires generation of a new link. Owner-revoked links cannot be reactivated by the Partner. Claims and lifecycle actions use existing MongoDB transactions and a shared document write fence. Concurrent conflicts return the existing retry response, with no partial application creation.

Valid public URLs open existing Customer Login directly. Explicit referral consent remains on that page. The token is carried through the existing local return URL, and token-specific consent/request key survives refresh in session storage for 30 minutes. The backend revalidates the token before application creation. Signed-in users can explicitly continue with their Customer account or sign out without losing the return path. Registration, OTP, PIN and normal login logic are unchanged; only successful referral registration navigation now honors the referral return path.

Customer authentication errors now use dark red text (#991b1b), a light red background (#fef2f2), visible border (#fca5a5), readable spacing and wrapping, with no fade-in opacity. Field errors expose aria-invalid/describedby. Styling is scoped to customer authentication containers; internal staff error presentation is preserved.

## APIs and persistence

- Reused generation/listing under `/api/v1/referral-partners/me/customer-links`, public `/api/v1/partner-links/{token}`, claim, existing Owner revoke and canonical application APIs.
- Added one Partner-owned lifecycle action endpoint: `POST /api/v1/referral-partners/me/customer-links/{id}/action`, typed `{action, version}`. Existing Partner role dependency, ownership and eligibility checks apply.
- The existing `partner_customer_links` collection gains optional encrypted token recovery, lifecycle version, claim revision/last-use and action audit metadata. Existing token hashes, IDs, relationships, expiry rules and indexes are retained. No new collection, identity model, index operation or migration is introduced.
- Hashes and encrypted tokens are excluded from API responses. Only the owning Partner receives the recoverable sharing path. Public resolution returns only existing product/expiry/status information.
- Historical hash-only links cannot have their original URL reconstructed. Saved original URLs continue to validate, including legacy `used` links, subject to current expiry/eligibility. The UI explains this limitation and offers new-link generation. No old records are rewritten to invent tokens.
- Uses the project's existing encryption key and MongoDB transaction support; no new external configuration or live SMS integration is required.

## Exact changed files

| File | Reason |
|---|---|
| `backend/app/features/referral_partner_management/portal_service.py` | Reusable claims, safe token recovery, lifecycle serialization/actions, eligibility validation and transaction fencing. |
| `backend/app/features/referral_partner_management/portal_router.py` | Owned lifecycle action and enriched paginated link history. |
| `frontend/src/features/referral_partner_management/components/CustomerLinkManagement.tsx` | Existing-page link management UI using existing buttons/dialog/layout/date formatting. |
| `frontend/src/features/referral_partner_management/components/CustomerLinkManagement.test.tsx` | Generation, copy/share, lifecycle confirmation and status tests. |
| `frontend/src/features/referral_partner_management/portalApi.ts` | Lifecycle client and backward-compatible link response fields. |
| `frontend/src/features/referral_partner_management/referralContext.ts` | Exact local referral-path validation, per-tab consent/request-key persistence and safe public error wording. |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Route link management into the existing page without changing manual referrals. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | Direct login/claim controller replacing intermediate landing page. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.test.tsx` | Direct-login, consent claim and unusable-token tests. |
| `frontend/src/features/auth/pages/LoginPage.tsx` | Existing-login referral consent/context, current-account choice and safe normal-login escape. |
| `frontend/src/features/auth/pages/LoginPage.referral.test.tsx` | Consent persistence, referral registration navigation and invalid-token blocking tests. |
| `frontend/src/features/auth/components/ErrorBanner.tsx` | Accessible alert/class hook for scoped customer feedback. |
| `frontend/src/features/auth/components/FormField.tsx` | Accessible field error association and scoped class hook. |
| `frontend/src/features/customer/portal.css` | Customer-only contrast and readable feedback containers. |
| `frontend/src/features/customer/pages/RegisterPage.tsx` | Preserve validated referral return path after existing registration completion. |
| `frontend/src/features/customer/pages/RegisterPage.test.tsx` | Referral return regression test, keeping original assertions. |
| `tests/api/test_partner_link_management.py` | Disposable real-Mongo lifecycle, multi-customer, concurrency, ownership, eligibility, legacy/history and spoofing tests. |
| `tests/api/test_partner_link_browser.py` | Production-build browser harness backed by isolated MongoDB and mocked OTP transport. |
| `scripts/partner-link-management-ui-check.mjs` | Responsive browser journeys for lifecycle, common-link PIN/OTP application submission and error colors. |
| `scripts/partner-portal-ui-check.mjs` | Update existing broad journey to the requested direct-login route; keep later workflow assertions. |
| `docs/REFERRAL_CUSTOMER_LINK_MANAGEMENT_REPORT.md` | Consolidated implementation and validation report. |

## Validation

- Backend regression: **82 passed** across link management, referral creation, Partner access/security, customer PIN and customer application tests. A final focused real-Mongo run after the request-key context guard and concurrency scenario: **9 passed**. These counts overlap and must not be added as unique coverage.
- Frontend: **193 passed, 34 files**, covering auth, customer and referral Partner modules. Existing assertions were retained.
- TypeScript: passed (`tsc -b --noEmit`). ESLint: zero errors, eight existing Fast Refresh warnings. Ruff: all checks passed for the changed Python files. Production frontend build: passed; existing third-party annotation and bundle-size warnings remain.
- All database integration/browser data uses owned disposable loopback MongoDB replica sets, dummy identities and synthetic storage. OTP delivery is mocked at the existing transport seam; no real SMS was sent. Existing customer PIN/OTP backend tests additionally cover transport/verification behavior.
- Initial test-harness failures were corrected: browser selection against stale build output, OTP capture attempted before the response completed, and a concurrency test retrying before the winning transaction completed. Bounded retry with the same key verifies two unique attributed applications without duplicates; it does not suppress application errors or weaken state assertions.

### Production-build browser results

| Journey | 390 px mobile | 768 px tablet | 1366 px desktop |
|---|---|---|---|
| New link-management/PIN/OTP common-link journey | Passed | Passed | Passed |
| Existing broad Partner KYC/referral/financial journey | Passed | Passed | Passed |

New browser suite: **3 passed**. It verifies lifecycle colors, copying the exact existing URL, expiry rejection, same-token reactivation, direct Customer Login without the landing page, computed error text/background/border colors, existing PIN authentication and submission, new OTP/PIN registration and submission, two separate customers with the same link/partner/product, soft deletion, invalid-link feedback, no horizontal overflow and no browser runtime errors. Screenshots were visually reviewed, including mobile error readability and lifecycle cards.

Existing broad suite: **3 passed**, retaining KYC review/rejection, manual/customer referrals and documents, rule publication, commission/payout views and suspension checks at the same widths. No existing workflow assertions were removed. Browser OTP mocking affects only test transport; verification and PIN creation use the real application endpoints.

Reproduction (PowerShell, from the repository root; use the project's local Python/Node executables):

```powershell
$env:PYTHONPATH='backend;tests/api'
$env:AFS_PARTNER_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_link_management.py tests/api/test_partner_referrals.py tests/api/test_partner_portal_access.py tests/api/test_partner_portal_security.py tests/api/test_pin_auth.py tests/api/test_customer.py -q
$env:AFS_LINK_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_link_browser.py -q -s
$env:AFS_PARTNER_BROWSER_CHECK='1'
$env:AFS_FRONTEND_VALIDATION_ROOT='D:/AFS crm project/frontend'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_portal_browser.py -q -s
```

Frontend validation from `frontend`: `vitest run src/features/auth src/features/customer src/features/referral_partner_management`, `tsc -b --noEmit`, `eslint .`, and `tsc -b` plus `vite build`. Tests used the existing cached Node 22 and local Chrome infrastructure. Logs and local screenshots are retained under ignored `frontend/node_modules/.cache/partner-links`; they contain disposable test values only. Final diff whitespace validation passed, and generated TypeScript build metadata was restored to its original tracked contents.

## Scope protection and limitations

No employee/customer/Partner roles, grants, permission mappings, KYC/agreements/approval rules, loan forms/submission rules, commission/payout calculations, retention, Bin, auto-assignment, Dev Tracker or unrelated CRM files were changed. Shared authentication component changes are presentation/accessibility hooks; backend authentication and SMS logic are untouched. Regression results support preservation of the tested flows, not an assertion that every production condition was observed.

Legacy hash-only URL recovery is unavailable by design. Real SMS delivery, production configuration and deployed behavior remain unverified. Existing dependency/deprecation/build-size warnings are not modified as part of this scoped task.
