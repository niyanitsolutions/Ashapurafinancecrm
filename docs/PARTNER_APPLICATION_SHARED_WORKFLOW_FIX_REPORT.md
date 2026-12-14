# Partner application/shared workflow, account Bin and Forgot PIN report

Validated locally on 14 December 2026 (IST). No commit, push, deployment, production restart, production database access/data change or production secret change was performed. All accounts, applications, SMS requests and storage used for testing were disposable or mocked.

## Root causes

1. **Partner application UI:** `PartnerReferralsPage` rendered its own schema groups and upload/review section instead of the Customer application wizard. It also used Partner KYC file processing and a separate ten-MB cap for application documents, creating differences from application Product Schema policy.
2. **Shared Document Collection:** Partner application creation set intake ineligible until referral release. Both the grouped Document Collection pipeline and the legacy Document Collection/count query excluded unreleased Partner applications. Staff detail access also rejected an assigned but unreleased referral. These were visibility/intake gates around the same canonical application, not separate application collections. Shared document writes also needed a common application version fence to serialize staff and partner changes.
3. **Account permanent deletion:** The prior cross-Bin membership defect was already fixed in this checkout. The remaining `application_documents`/KYC/financial blocker is an explicit retention guard: the repository has no approved account-level document-erasure or retained-business-identity anonymization policy. Removing that guard would invent an erasure policy. Existing eligible no-document accounts and cross-Bin drafts can purge and release their mobile; protected dependencies continue to report exact record IDs/reasons and reserve the identity/mobile. This assignment retains the existing Bin implementation and tests it rather than adding a second erasure path.
4. **Forgot PIN:** `PinService.start` recorded failed/unconfigured SMS submissions but returned a normal challenge response for recovery. The frontend then entered OTP verification even when no SMS had been accepted. The transport already had a defined accepted/rejected/unconfigured/unknown result; recovery was not enforcing it.

These are confirmed code/local-test findings. The reported production application/document records and SMS configuration were not queried. Production causes, provider credentials, deployment version and actual SMS delivery remain unverified; there was no approved production connection available. No production secrets or OTP values were requested or printed.

## Application flow and architecture reused

Partner Add Customer now collects the existing basic information, consent and product selection, creates the canonical draft through the existing manual-referral API, and opens `/referral-portal/applications/:id`.

`PartnerApplicationPage` is a role-scoped transport adapter around the **existing `ApplicationPage`**. The Customer wizard itself still renders fields/sections, repeatable groups, required-field checks, progress, documents, review, draft save/recovery and navigation. `CustomerDocumentChecklist`, `DocumentChecklist`, Product Schema rendering and existing portal CSS are reused. There is no copied partner application form, new customer store or independent document implementation.

The adapter loads the application's frozen form definition from its existing referral detail. Ordinary Customer consumers keep the original APIs, routes, profile behaviour, labels and submission flow through default dependencies. Partner manual referrals already have their basic customer profile; the adapter does not offer an unsaved/unprivileged profile editor for legacy link drafts without a profile. Those legacy customer-owned profile requirements still use the existing Customer workflow.

The existing **Draft -> Partner review -> explicit AFS submission** rule remains. The shared wizard's Partner button says **Submit for Partner Review**. A subsequent separately confirmed **Submit to AFS** action calls the existing referral action service and canonical submission service. Entering Partner review does not relabel the underlying draft as Submitted. Submitted timestamps come from the saved application. Submitted fields stay locked; missing or rejected required documents can be supplied without granting approval/correction privileges.

## Shared records, assignment and concurrency

- Partner drafts, staff detail/edit and document endpoints all reference the existing application ID, `customers` profile and `application_documents` records. No copy or second application is created on update.
- Creation invokes the existing allocator as document intake after the draft save. Its engine, selection order, eligibility/permission rules, cursors and transfer logic were not changed. If assignment is disabled or no employee is eligible, existing Owner/unassigned review applies; employees are never given all unassigned applications.
- Only Document Collection and its existing count helper opt into unreleased Partner drafts. The repository's new optional query flag defaults OFF, preserving other list consumers. Fresh Leads/My Leads/transfer processing were not rewritten.
- Staff detail access keeps existing assignment and permission checks. The obsolete release-only gate was removed for an already-authorized assigned employee. Partner access still resolves the application's current attributed partner on every operation; another Partner gets no record or documents. Current KYC/agreement/activity eligibility remains required for mutations.
- Partner application reads request `no-store`; the API/global policy also returns `Cache-Control: no-store`. Reopen, refresh and re-login retrieve canonical saved data. The UI provides an explicit reload option after conflicts. This is refresh-based synchronization, not a new realtime subscription.
- Existing application versions protect field edits. Partner upload/declaration includes the observed version. Attributed application document confirmation uses a MongoDB transaction and common application write fence, preserving metadata, attribution, assignments and lifecycle status. Concurrent changes fail with a useful conflict/reload message rather than overwriting silently.
- Partner draft data is flushed before its upload/declaration to avoid racing that user's own autosave. Document writes update actor/timestamp/version metadata and retain prior document versions. Ordinary file uploads never submit the draft.
- Partner reads include current employee uploads and version history with the existing safe document mapper and presigned URLs. Employee reads include Partner uploads. Hidden types, configured extensions, sizes, sides, passwords and replacement rules are enforced by the canonical application document services. Application uploads no longer inherit unrelated Partner KYC preprocessing restrictions; Partner KYC validators/publishing/agreements are unchanged.

## Upload/storage consistency

Application documents remain in the existing S3 key architecture with unique upload keys and canonical MongoDB references. Validation/confirmation failure cannot replace the existing current document. Unconfirmed upload cleanup failures enqueue the existing `bin_file_cleanup` retry mechanism. A referenced object is not deleted during failure cleanup. An ambiguous MongoDB/network confirmation returns a pending/reload conflict and retains the object instead of deleting something that may have committed. A private Owner audit reference is recorded when audit storage is available; a simultaneous audit outage emits only a sanitized operational warning. Such an ambiguous orphan outcome may require review; the code does not claim cleanup or successful confirmation until established.

For customer-account purge, document/KYC evidence still blocks erasure before physical file deletion. Missing storage objects do not establish permission to erase the retained document evidence. No account-level S3 purge was enabled without an approved retention policy. Existing audit/financial references and mobile reservations remain intact when erasure is blocked. No partial account-purge success is reported.

## Account deletion scenarios verified

The existing Registered Customers/Bin tests run against owned disposable MongoDB replicas and continue covering:

| Scenario | Result |
|---|---|
| No applications/no submitted profile/no email | Account-only Bin, restore and eligible purge; mobile reuse with a new identity/Customer ID |
| One or multiple active drafts | Accurate confirmation/batch, preserved IDs/history; correct restore and eligible purge |
| Submitted/rejected/approved/disbursed/repayment dependencies | Protected business data retained; exact reasons; identity/mobile reserved |
| Mixed active and earlier individual Bin entries | Earlier deletion metadata untouched on move/restore; eligible earlier entries consumed atomically at permanent purge |
| KYC/application documents, including storage unavailable | Erasure blocked before storage use; no false mobile-release success |
| Concurrent account delete/restore/purge and audit failure | No duplicate account Bin entry; rollback/idempotency; no orphan restored application |
| Successful identity erasure | Existing registration/PIN/OTP APIs create fresh user/profile/Customer IDs without reconnecting historical business records |

Financial processing, repayment records, individual application deletion behaviour and the 30-day Bin retention period were not modified. The existing account report contains the detailed 18-case matrix and policy boundaries: `docs/REGISTERED_CUSTOMERS_BIN_IMPLEMENTATION_REPORT.md`.

## Forgot PIN and production configuration

The existing flow remains frontend `PinAuthPanel` -> `/auth/pin/start` -> secure random four-digit challenge/HMAC hash -> configured Airtel transport -> `/auth/pin/verify` -> single-use authorization -> `/auth/pin/complete`.

Recovery now advances only after the transport reports `success=True` and `status=accepted`. Missing/invalid configuration, rejection, ambiguous response and provider exceptions fail safely, leave the challenge unusable and show a sanitized error. The UI stays on the request screen. Accepted responses say **"OTP request accepted; delivery may take a short time."** No delivery receipt is invented. Expiry (ten minutes), resend delay (60 seconds), rate/attempt limits, single-use proof, PIN matching/security and old-session invalidation remain intact.

To avoid account enumeration through provider success/failure, Forgot PIN submits the same rate-limited ownership challenge for unknown/ineligible numbers as for eligible accounts. **Only an eligible existing Customer identity can verify and obtain reset authorization.** Unknown numbers/internal roles still cannot reset or log in through Customer PIN. Existing role/authentication assertions remain, with focused cover-message assertions replacing the previous no-SMS expectation. This does not register the recipient or grant access. First-time setup and registration keep their existing eligibility and API messages.

The PIN sender reads the existing **MongoDB `integration_configs`** record (`integration_type=sms`, `provider=airtel_iq`, enabled/active/not deleted), decrypting saved Owner configuration. Required saved values include Customer ID, Username, Password, sender ID, DLT template ID, entity ID, message type and confirmed account contract, with existing configuration validation/activation controls. They are not new `SMS_PASSWORD` environment variables.

Existing environment keys `ENCRYPTION_KEY` (decrypt saved integration settings) and `JWT_SECRET_KEY` (challenge/token security) must be correct for the installation. `OTP_MODE` is a legacy OTP delivery switch; changing it is not a substitute for configuring this PIN transport. The existing Owner-confirmed Airtel contract interprets HTTP 200 as provider acceptance; the application has no end-to-end handset delivery confirmation. Existing transport/diagnostic tests were run without altering that contract.

**Production configuration checks passed: none claimed.** No production environment, provider account/credit, DLT/sender approval, outbound connectivity or delivery receipt was inspected. Those checks remain deployment/operator work using existing authorized tooling. No secret change or service restart was performed. Tests mock only external SMS responses; they send no actual SMS and expose no real OTP/PIN/credentials.

## Exact changed files

| File | Necessary purpose |
|---|---|
| `backend/app/features/referral_partner_management/portal_service.py` | Earlier canonical draft intake, shared document metadata/history, canonical application file policy, version fences and safe cleanup/recovery |
| `backend/app/features/referral_partner_management/portal_router.py` | Partner-scoped history/unavailable declaration, optional upload version, noncached detail |
| `backend/app/features/customer/service.py` | Assigned employee access to unreleased drafts; attributed-document transaction fence; private authorized declaration reuse |
| `backend/app/features/customer/repository.py` | Optional unreleased-draft query flag, default behaviour preserved |
| `backend/app/features/leads/document_collection.py` | Include Partner drafts in grouped Document Collection |
| `backend/app/features/leads/service.py` | Same draft inclusion for existing Document Collection/count helper only |
| `backend/app/features/auth/pin_service.py` | Enforce recovery provider acceptance; sanitized failures and non-enumerating cover challenges |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Basic create/product/consent then navigate to the shared wizard; remove independent form/upload renderer |
| `frontend/src/features/referral_partner_management/pages/PartnerApplicationPage.tsx` | Role-scoped adapter, observed versions, review actions, shared portal styling and reload |
| `frontend/src/features/referral_partner_management/portalApi.ts` | Shared document DTOs, fresh reads and versioned upload transport |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Optional transport/capability hooks, retaining original defaults and Customer behaviour |
| `frontend/src/features/customer/components/CustomerDocumentChecklist.tsx` | Optional scoped history loader, default unchanged |
| `frontend/src/app/router.tsx` | New detail route within existing Partner guard/layout |
| `frontend/src/features/referral_partner_management/pages/PartnerApplicationPage.test.tsx` | Real shared wizard save/conflict tests |
| `frontend/src/features/auth/components/PinAuthPanel.test.tsx` | Provider rejection must not open OTP verification |
| `tests/api/test_partner_shared_workflow.py` | Owned real-Mongo sharing/assignment/versions/history/storage/security/schema tests and existing PIN/browser/HTTP contract adapters |
| `tests/api/test_partner_referrals.py` | Required new draft-intake expectation; preserve explicit-review/identity/submission assertions |
| `tests/api/test_pin_auth.py` | Provider-state matrix and non-enumerating recovery assertions; expiry/reuse/PIN/security regressions retained |
| `scripts/partner-portal-ui-check.mjs` | Exercise the shared wizard, responsive draft screens, review/AFS submission and existing navigation; correct hidden-mobile-sidebar selector; cache-only screenshots |
| `docs/PARTNER_APPLICATION_SHARED_WORKFLOW_FIX_REPORT.md` | Consolidated implementation/evidence/limitations report |

No collection, migration, production index operation, role/permission grant, approval rule, assignment engine, commission calculation, transfer, insurance, Daily Update or other unrelated module was changed. Existing Registered Customers and Bin erasure implementations were reused without policy/schema changes.

## Validation

Test batches overlap; do not add their counts as unique tests.

| Check | Result |
|---|---|
| Broad affected backend/customer/account/Partner/PIN regression | **140 passed**, 6 browser cases deselected; 551.46 s |
| Customer document rules, three document corrections, Airtel transport/diagnostics, shared tests and Bin cleanup | **111 passed**, 1 pre-existing opt-in browser skipped; 275.63 s |
| Partner/referral/access/security and updated real-Mongo integration batch | **31 passed**; 144.55 s |
| Shared real-Mongo core suite | **15 passed**, browser adapter deselected; 106.59 s |
| Additional ambiguous database/upload recovery branch | **1 passed**, 16 deselected; 6.90 s |
| Frontend Customer/Partner/PIN/Document Collection suites | **188 passed**, 30 files; 22.11 s |
| Existing Customer PIN browser journey | **Passed** at 1440, 768, 390 px (one Python test); 23.27 s |
| Existing Partner full production-build browser journey | **3 passed** at 390, 768, 1366 px; 105.22 s |
| TypeScript project check, scoped ESLint, Ruff | Passed |
| Final production frontend build | Passed; Vite 9.51 s |

Real-Mongo tests launch owned disposable loopback replica sets through existing project fixtures; they are not production connections. They validate allocation before Partner release, employee assignment denial, bidirectional field/document changes, stale version rejection, current/history preservation, no duplicates, submitted missing/rejected-document permissions, upload/cleanup failures and no-store scoped history/declaration access. Ten synthetic product schemas verify canonical definition reuse; this is not a claim that unseen production product configurations were audited.

PIN tests cover accepted/rejected/unknown/unavailable/unconfigured provider states for known and unknown numbers, plus the existing invalid/expired/reused OTP, resend/attempt limits, proof expiry and successful reset tests. The browser completes actual API-based registration, PIN login, recovery/reset, old-PIN rejection and new-PIN login with only the external SMS transport mocked.

The Partner browser runs the existing KYC approval/rejection, manual review/submission, Customer direct-link submission, Owner financial/Partner statement and suspension journey on dummy data. These paths are exercised as regression evidence; their implementations were not changed. Mobile/tablet/desktop checks include shared draft documents/review overflow checks, and screenshots are written to ignored `frontend/node_modules/.cache/partner-shared-workflow/`.

The initial **development-build** Partner browser attempt failed on refresh before the new application interaction, consistent with the existing StrictMode authentication bootstrap invoking refresh twice. That shared authentication/bootstrap code was not modified. Production-build journeys passed. A stale mobile sidebar selector in the browser harness was corrected to inspect the existing attached hidden navigation before opening the visible drawer; navigation/security assertions were retained. The previously declared opt-in `AFS_THREE_CUSTOMER_BROWSER_CHECK` test was not enabled in the 111-test batch; it was not newly disabled to obtain a pass. Partner and Customer PIN browser journeys were run explicitly instead.

Nonblocking existing warnings: pytest/mongomock dependency deprecations, third-party Zod annotation warnings and the large frontend chunk warning. No full-repository test/lint result, live SMS delivery success or production configuration validation is claimed.

Remaining limitations: approval is required before document/KYC/financial account erasure; live SMS configuration/delivery remains unverified; ambiguous storage/database confirmation can require reload/manual review rather than unsafe cleanup; existing development StrictMode refresh behaviour remains outside scope. No unrelated workflow was rewritten to address these dependencies.

Local evidence artifacts: `frontend/node_modules/.cache/partner-shared-workflow/` contains browser/PIN screenshots and archived test logs. Browser storage is mocked/blocked from real AWS; live S3 object access and provider delivery are not production-verified. Earlier screenshots with a broken external thumbnail reflect that test isolation, not a successful live storage download claim.
