# Customer Portal Application Recovery and Account Deletion

Implemented and validated locally on 13 December 2026 (IST). No production database, customer records, services or deployment were accessed or changed. No commit or push was made.

## Outcome and retention boundary

Customer product selection now resolves the authenticated customer's current draft through the backend instead of trusting a cached application ID. A deleted application no longer permanently reserves that customer's next draft key.

Owner account closure and customer deletion requests are implemented separately from individual application deletion. Account closure permanently removes portal access and login credentials while retaining the identity reference, profile and linked business records. **It does not physically erase all customer data.** The UI, API preview and audit outcome explicitly state this distinction.

No reviewed project policy establishes which financial, KYC, processing or personal records can be physically erased, or their required retention periods. The existing Bin implementation already protects financial/compliance/shared dependencies and retention holds. This feature therefore performs no cascade deletion, file removal or automatic anonymisation. Physical erasure remains blocked pending an approved retention policy.

## Confirmed code-level cause and application fix

The original onboarding service derived one permanent request key from the user and product. The `application_creation_key` unique index covers string keys on deleted records as well. Repository reads exclude deleted records. Consequently, after a keyed draft was soft-deleted, a repeated start could miss the old record during lookup, collide with its retained key during insertion, and emit the exact reported message: "This application request is no longer available. Start a new application."

Product selection also navigated directly to draft IDs from its application-history snapshot. A deleted/stale snapshot could therefore bypass creation/recovery entirely. Loading history previously controlled whether product buttons could be used.

These are confirmed, reproducible code-level defects. **The specific live-production cause remains unverified:** no production rows, index metadata or deployed version were inspected. Missing or misconfigured production product forms cannot be inferred from local tests.

The fix:

- Each product button submits its selected category/product to the existing start API with an additive `resume_draft: true` option. Application history is only a display hint and cannot block starting a product or supply a trusted draft URL.
- Backend draft resolution is scoped to the authenticated user, category, product and nondeleted Draft status.
- If no draft exists, a deterministic generation key incorporates the most recent submitted/deleted application's opaque ID. Simultaneous starts share a key, while a historical tombstone cannot reserve all future generations.
- Existing valid drafts, their form definitions, saved fields, uploaded documents and histories remain intact. Existing retry recovery is reused, including pending assignment recovery; the assignment engine and its rules are unchanged.
- Existing API clients retain their ability to intentionally create independent same-product applications: the new resume option defaults to false. New-customer profile-pending registrations continue to resume drafts automatically.
- Authenticated customers viewing expired, disabled or missing secure links can choose "Start a new application." This opens product selection without claiming or reviving the invalid link. Unauthenticated and other-role behavior remains unchanged.
- Registration, mobile/PIN/OTP handling, profile population, product schemas and submission processing were not rewritten.

## Account relationships and retention behavior

| Entity | Behavior on account closure |
| --- | --- |
| `users` | Retain identity/mobile reservation and references; set disabled status and the native soft-deletion flag plus deletion timestamp/actor; remove password/PIN hashes; increment PIN epoch. |
| `sessions` | Retain session history; revoke active/rotated sessions and record closure reason/time. Existing authentication and refresh checks reject the disabled identity. |
| `customers` | Retain the original profile and references; mark permanently deleted with timestamp. Exclude the account from active customer listings, including employee-scoped lists/counts. Authorized internal detail access remains intact. |
| Applications and documents | Retain every application, form snapshot, document reference, storage object and version. No application status or ownership is rewritten. |
| Application workflows/history and assignments | Retain case references, decisions, processing history and employee assignments unchanged. |
| Financial, loan, disbursement, repayment, invoice, payment and commission records | Retain unchanged. No cascade, anonymisation, reassignment or loan-state transition occurs. |
| KYC and document-centre records | Retain unchanged, including objects and existing compliance/retention metadata. |
| Messages, notifications and support records | Retain unchanged. Decision notifications use the existing in-app notification model with an additive security notification type. |
| Audits, transfer history and Bin data | Retain unchanged. Closure creates no Bin entry and schedules no automatic purge. Individual application deletion continues through the existing Bin implementation. |

The impact preview traverses user/customer/application, case and lead references and displays counts for known linked collections. Those counts are a summary, not a guarantee that no other legacy references exist; the explicit retain-all policy covers records and files beyond the displayed counts as well.

Shared customer/employee/partner identities require separate review. Their customer can submit a request, and the Owner can inspect/reject it, but preview and backend closure block disabling a shared login. Employee records, access flags, grants and role mappings are never changed by this feature.

## Owner and customer workflows

### Owner actions

Customer Details now contains **Permanently Delete Customer Account**. It opens an impact preview with the customer's name, registered mobile, retained-record summary and retention warning. The Owner must type `DELETE` before confirming. Cancel makes no mutation. After successful closure, the details page refreshes the displayed customer status.

Individual application deletion remains a separate existing operation. An integration test permanently purges one dummy application through the existing Bin endpoints and verifies that the identity, other applications and customer login remain usable.

### Owner setting and review

Company Settings contains **Allow Customers to Request Account Deletion**, with the requested description. It uses the existing `company_settings` singleton and a dedicated Owner-only API. Missing values default to OFF; existing data is not automatically enabled. Ordinary company-settings updates cannot change this protected field.

The same section lists deletion requests with name, mobile, request time/reason, status, review notes and history, with status filtering and pagination. Review loads the current account impact before allowing approval or rejection. A rejection reason is mandatory.

### Customer requests

When enabled, My Profile offers **Delete My Account**, and portal navigation exposes **Account settings**. The latter also works for customers who have not submitted their profile, through an explicit account-settings URL. The normal profile-pending registration/login path still goes directly to product selection; no profile step is introduced.

The request explanation states that submission does not immediately delete the account and that financial/required records may be retained. Customers type `DELETE`, optionally supply a reason, and submit using their authenticated identity. No customer-ID parameter is accepted.

When disabled, the deletion action and extra navigation entry are hidden, and the backend rejects new requests. Existing request decisions/status remain available to the authenticated customer where applicable. Owner closure and review remain available independently of the setting.

Lifecycle: `Pending -> Rejected`, with optional later resubmission, or `Pending -> Completed` through atomic approval/closure. Intermediate Approved/Under Review states are unnecessary for the synchronous transaction. A failed transaction preserves the pending version for retry rather than falsely recording completion.

## Security, transactions and failure recovery

- All Owner endpoints use the existing active-user and `require_owner` dependencies. Employee, partner and customer attempts are rejected by the backend, independent of UI visibility.
- Customer endpoints require an authenticated Customer, derive identity from that session, and forbid extra payload fields such as a different user ID. Browser request caches are also keyed by the signed-in user ID, so switching accounts cannot display a prior customer's cached notes. Customers can view only their own request and cannot review/approve requests.
- A per-user request document's built-in unique `_id`, transaction write fences and request version checks prevent duplicate pending requests and conflicting reviews. Resubmission retains the complete prior request/review history.
- Account disablement, credential removal, session revocation, profile lifecycle update, approval state, decision notification and completion audit commit together using MongoDB transactions.
- Driver transaction retries handle write conflicts and uncertain commits. Repeated direct closure is idempotent; stale/repeated review versions return conflict. Failures are retryable, with a separate failure/unconfirmed audit outcome when the audit store is available. If the audit store itself is unavailable, the original failure is preserved and a sanitized error is logged.
- Closed login identities retain their native soft-deletion flag and permanent marker without a Bin entry or restore route. Password activation also uses an atomic availability predicate: an old verified signup/password-reset ticket cannot reactivate a closed identity, including concurrent closure races. The existing activation behavior remains the same for accounts without the closure marker.
- No unsafe standalone fallback exists. A deployment without transaction support receives a conflict response rather than partially applying closure. Production topology has not been verified.
- Rejected customers remain active and receive an in-app decision notification. Approval records an in-app notification, but the closed customer can no longer enter the portal to read it; no new external SMS/email delivery was added or sent.

## Files changed

| File | Purpose |
| --- | --- |
| `backend/app/features/auth/service.py` | Necessary atomic password-activation guard against pre-closure recovery tickets; no OTP sequencing, grants or role rules changed. |
| `backend/app/features/customer/account_deletion.py` | Owner/customer APIs, confirmation validation, impact preview, retention guard, transaction workflow, request lifecycle, auditing and notifications. |
| `backend/app/features/customer/indexes.py` | Additive request-review queue index. |
| `backend/app/features/customer/repository.py` | Exclude closed accounts from active customer search. |
| `backend/app/features/customer/router.py` | Register the scoped account-deletion routes. |
| `backend/app/features/customer/schemas.py` | Backward-compatible optional draft-resume flag. |
| `backend/app/features/customer/service.py` | Exact draft resolution, tombstone-safe generation keys, reuse of existing retry recovery, and accurate active employee-scoped customer counts. |
| `backend/app/features/reminders/constants.py` | Register the new account-deletion notification type in the existing security category. |
| `backend/app/features/system_settings/models.py` | Default-OFF setting on the existing company singleton. |
| `frontend/src/features/customer/api.ts` | Request explicit portal draft resolution. |
| `frontend/src/features/customer/components/AccountDeletion.tsx` | Reusable customer request, Owner review/closure and settings controls. |
| `frontend/src/features/customer/components/AccountDeletion.test.tsx` | Confirmation, visibility, authorization, shared-identity, pending-profile and settings tests. |
| `frontend/src/features/customer/components/CustomerPortalLayout.tsx` | Conditional account-settings navigation entry. |
| `frontend/src/features/customer/pages/CustomerDetailsPage.tsx` | Owner-only account action and status refresh. |
| `frontend/src/features/customer/pages/ProductSelectionPage.tsx` | Resolve selected product through the backend without depending on cached history. |
| `frontend/src/features/customer/pages/ProductSelectionPage.test.tsx` | Stale draft/history-pending regressions while preserving existing assertions. |
| `frontend/src/features/customer/pages/ProfilePage.tsx` | Customer request panel and explicit account-settings access for pending profiles. |
| `frontend/src/features/customer/pages/SecureLinkLandingPage.tsx` | Safe new-application action for authenticated customers with unusable links. |
| `frontend/src/features/customer/pages/SecureLinkRecovery.test.tsx` | Expired/disabled/missing link recovery and role/visitor boundaries. |
| `frontend/src/features/system_settings/pages/CompanySettingsPage.tsx` | Integrate Owner setting/review within the existing page. |
| `tests/api/test_customer_account_deletion.py` | Real-Mongo lifecycle, ownership, concurrency, retention, rollback, compatibility and browser acceptance tests. |
| `scripts/customer-account-deletion-ui-check.mjs` | Real Chrome journeys against isolated local API and production frontend build. |
| `docs/CUSTOMER_PORTAL_APPLICATION_ACCOUNT_DELETION_REPORT.md` | This consolidated report. |

No employee/partner permission files, assignment engine, Fresh Leads, Document Collection, Daily Update, Dev Tracker, loan rules, application schemas/fields or individual application deletion implementation were changed.

## Database compatibility

The only new collection is `customer_account_deletion_requests`: one current request per user with preserved embedded history. Its default unique `_id` enforces account uniqueness; the added `(status, requested_at)` index supports the review queue.

Company settings and identity/profile lifecycle markers are additive. Credentials are removed only when a confirmed closure transaction succeeds. Existing application keys/indexes remain unchanged. Index installation is tested twice for idempotency, with existing company/invoice configuration preserved. No data migration, backfill, production index operation or production write was performed.

## Validation results

All destructive operations used disposable dummy identities/applications on an owned loopback MongoDB replica set. Storage object checks and SMS transport were stubbed. Existing test assertions were not removed or weakened.

| Validation | Result |
| --- | --- |
| Broad backend: customer, registration/onboarding, portal, authentication and access control | **125 passed**, 4 browser cases deselected; 369.79 seconds. |
| Additional existing registration, documents, portal redesign and Bin regressions | **71 passed**; 188.68 seconds. The existing registration assertions ran with a temporary copy changing only the DB fixture to the owned replica set; the temporary adapter was removed. |
| Final real-Mongo feature plus portal compatibility suite | **16 passed**, 3 browser cases deselected; 104.78 seconds. |
| Full frontend suite | **715 passed**, 125 files; 283.45 seconds. |
| Final customer/settings frontend suite, including additional recovery/pending-profile tests | **139 passed**, 21 files; 30.65 seconds. |
| Final real-Mongo acceptance, including Chrome journeys | **13 passed** (10 backend cases plus 3 real Chrome journeys at 390/768/1366px); 118.14 seconds. |
| Authentication/customer regressions after recovery-ticket guard | **66 passed**, 3 browser cases deselected; 163.36 seconds. |
| TypeScript `tsc -b` | Passed. |
| ESLint on changed frontend source/tests | Passed. |
| Ruff on changed backend source/tests | Passed. New Python module/test formatting also passed. |
| Production Vite build, `/api/v1` base URL | Passed; 583 modules, 18.88 seconds. |
| Final ownership/cache/recovery UI tests | **23 passed**, 3 files; 12.22 seconds. |
| Git whitespace check | Passed. |

The real-Mongo tests open all ten requested loan products for two customers, verify exact product/form relationships and cross-customer denial, resume drafts, recover a deleted-key generation under concurrent starts, and exercise existing save/upload/submission for every dummy product schema. They also verify old signup/password-reset tickets cannot reactivate a closed identity, active login after individual application purge, disabled access after account closure, unaffected other customers, unchanged retained financial/document records, simultaneous requests/reviews, audit and notification failure rollback, retry, stale versions and index compatibility.

Browser coverage includes all ten product forms, default-OFF visibility, Owner enablement, typed confirmation, customer request, rejection reason, resubmission, approval, revoked access canceling the separate Owner direct action, and requesting deletion without creating a profile or changing the normal profile-pending redirect. New deletion modals are checked for horizontal overflow, and customer pages are checked at mobile/tablet/desktop widths.

Existing nonfatal tooling warnings remain: pytest plugin deprecations, mongomock UTC deprecations, jsdom canvas notices, and Vite comment/large-bundle warnings. They were not suppressed.

## Remaining limitations and Owner decisions

1. Physical erasure/anonymisation and retention duration are deliberately **not implemented** without a reviewed policy. The Owner must establish eligible data classes, retention periods, legal holds and any external-provider/storage requirements before an erasure workflow can safely be added.
2. Shared staff/partner identity closure is blocked rather than changing another role's login or permissions. The preview identifies this exact blocker; requests can still be reviewed/rejected.
3. MongoDB transaction support is required for setting mutations, request submission and closure/review. Local replica-set behavior is tested; production deployment/version/topology remain unverified.
4. The existing Company Settings logo-upload row can overflow at 390px behind the modal. That unrelated pre-existing layout was left unchanged. New modal content is tested separately and remains inside the viewport.
5. Account closure retains PII within existing internally authorized records and reserves the original mobile identity. It is not a claim that all privacy/financial retention obligations have been legally assessed. Approval notifications remain in-app; external delivery is unchanged.

No commit, push, deployment, production service restart or production data alteration was performed.
