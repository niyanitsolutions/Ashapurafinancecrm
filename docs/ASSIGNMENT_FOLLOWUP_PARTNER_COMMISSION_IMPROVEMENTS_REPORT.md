# Assignment, follow-up, Partner KYC and commission improvements

Implementation report. Development and validation use isolated local data only; production behavior is unverified.

## Phase 0: architecture and confirmed code findings

- `customers.user_id` identifies the canonical Customer. Before this change, Customer had no primary employee field. Application ownership mirrored `application_workflows.assigned_to`; the transactional engine rotated per intake stream. Application creation could inherit an exact linked Lead but did not establish customer-wide ownership.
- `leads/assignment_engine.py` owns transaction retries, cursor updates and assignment audit. Customer ownership must serialize on the canonical Customer inside this transaction; deriving identity from name/mobile is unsafe.
- `daily_operations/service.py` and the documented identity architecture deliberately use `application:<id>` workspaces. Existing histories and commission/disbursement evidence reference those workspaces. Customer-level presentation must preserve the underlying application records and financial identities. Replacing these keys or deleting duplicate rows would lose required distinctions.
- `referral_partner_management/kyc.py` stores encrypted current answers and immutable submission snapshots. Previously, approved forms were locked and the approved-only UPI edit endpoint changed current answers directly. Versioned post-approval review now preserves a separately identifiable approved baseline, including payment-beneficiary reads.
- `referral_partner_management/finance.py` provides effective-dated, append-only portal financial rules, request fingerprints, scope overlap checks and a shared transaction fence. `matching_rule` already rejects ambiguous current rule scopes. Historical postings retain snapshots.
- `portal_service.py:eligible` previously enforced Partner activation/KYC/product permissions without commission coverage. Manual creation, links, claims, Customer submission and Partner release converge here; final submission/release now pass the product to coverage eligibility.
- Existing UI financial rule wizard is `PartnerFinancialRulesPage.tsx`; the older `CommissionRulesPage.tsx` is a separate legacy interface and must not replace the portal contract workflow.

## Implemented behavior and accepted business decisions

### Primary employee assignment

Customer ownership is serialized inside the existing allocation transaction with its source, mirrors, cursor and audit. A new unassigned Customer consumes one rotation slot. Further applications/products inherit that employee. Customer fields are additive: `primary_employee_id`, `assignment_version`, `primary_assigned_at/by`. Existing unambiguous assignments resolve automatically through exact Customer/User/Application/Lead references; no mobile/name-based identity merging or manual reconciliation prerequisite is introduced. Conflicting graphs are flagged, never assigned arbitrarily.

Mobile/PIN registration intentionally has no Customer profile initially. Private assignment metadata on the existing User bridges this period (`registration_primary_employee_id`, `registration_assignment_version`, `registration_primary_assigned_at/by`, internal fence). Profile completion adopts this ownership and binds the exact User's drafts to the actual Customer. No second identity, invented profile, PIN/login/OTP change, role grant or credential/version mutation is introduced.

Owner reassignment uses version comparison and per-Customer transactions, updates active application/lead/loan/Daily mirrors, and appends audit with actor, old/new employee, timestamp and version. History arrays, remarks and insurance Advisor ownership remain intact. Conflicting explicit foreign references cause rollback before mirror writes. Repeating a completed assignment does not add a second reassignment audit.

**User clarification:** existing Employee transfers and lead-only transfer options remain unchanged. Explicit Employee transfers are operational exceptions to primary ownership; automatic intake does not undo them. Explicit Owner Daily reassignment can synchronize them, recording the former transferred application employees. New Daily controls are Owner-only in both UI and backend; no new Owner-only restriction was added to existing Employee transfer APIs.

### Daily Follow-up

`POST /api/v1/daily-operations/customer-assignments` supports Owner row/page selection, selected count, employee choice, preview, confirmation and individual assigned/already-assigned/blocked/failed outcomes. Eligibility covers every actual product; stale previews cannot overwrite newer ownership. Partial outcomes remain explicit and retryable.

The Follow-up page uses `customer_view=true`: one Customer working row, including registered identities without profiles, all related application links and preserved application workspace status/date/history access. This is a customer-level read model over the existing application-specific operational/financial workspaces. Their physical IDs and financial receipts are preserved; they are not destructively merged. Financial subviews and exports retain application-level semantics. Old rows missing derived BSON references resolve automatically from exact relationships. No historical follow-up is deleted.

### Independent applications and request retries

**Latest user clarification:** separate intentional applications for the same Customer, Partner and Product are allowed while earlier applications remain Draft, Submitted or in Document Collection. Each retains its own ID, documents, status, timeline and finances. Reusing a request key returns the original; a different key creates a separate application. The Partner transaction touches a request fence and Customer/product fence. A fingerprint rejects changing an already-used request's payload. Existing receipts without fingerprints remain compatible. Another Partner's attribution conflict protections remain.

Link claims no longer always resume the latest application merely because the link/customer/product match. Customer Portal retains Continue/Resume and offers Start another application when a draft exists. Unresolved creation keys survive reload using opaque SHA-256 scope keys and random request values in session storage; names, mobiles and referral tokens are not stored in plaintext by this helper. Keys clear after successful navigation, with stale-completion protection. Backend idempotency is authoritative.

### Approved KYC versions

Approved Partners can begin a new version while an encrypted, unexpired approved baseline stays effective. Pending bank/UPI details do not become payable beneficiaries. Owner review exposes changed fields, reuses unchanged approved documents/verification and requires verification for changed protected values. Approval promotes; rejection restores the approved baseline while retaining candidate submission/review history. Legacy approved KYC missing an immutable snapshot is archived automatically on begin-update, preserving original approval metadata. Existing UPI editing now uses this review workflow. Retention also covers nested baselines under existing deadlines/holds; updates do not extend expired approvals.

### Commission coverage and product contracts

Current effective coverage gates new Partner manual applications, links, claims, Customer submission and Partner release. Existing links are checked against current coverage without rewriting their lifecycle; historical referral detail/history remains accessible. Owner approval/listing exposes current product coverage and setup actions.

Batch publication calls the existing append-only publisher in one transaction. Each selected product has independent type/basis/rate/fixed amount/minimum/maximum/dates/status and terms. Existing overlap checks, fingerprints, rule versions, financial fence and historical posting snapshots remain. Partner preselection works outside the first list page. Commission calculation and payment history semantics are unchanged.

No production connection, records, backfill, indexes, deployment, service restart, commit or push is authorized or performed. Ambiguous historical identities/assignments must be preserved and reported rather than guessed. Existing QR provider dependency remains external and unchanged.

## Validation

| Check | Observed result |
| --- | --- |
| Primary ownership, new/legacy journeys, referrals, KYC updates, coverage, assignment consistency and Employee transfers | 40 passed; 7 opt-in standalone Daily identity tests skipped without an external test URI. The unchanged tests are rerun through the owned-replica runner below. |
| Wider registration, assisted PIN, Partner finances/payments and Daily regressions | 115 passed; one old resume expectation failed, corrected to explicitly request resume; 17 opt-in checks skipped, including duplicate standalone PIN tests covered by the owned-replica assisted suite. Follow-up results below. |
| Full frontend, 140 files | 805 passed; one unrelated NativeConnectionsPanel 5-second timeout. Its unchanged isolated rerun passed all 4 tests. New fixture expectations were corrected without weakening production validation. |
| Production-bundle browser, 390 / 768 / 1366 / 1920 px | Passed all four: Owner preview/confirm, hidden Employee controls, old/new employee access, pending KYC beneficiary baseline and independent product contract form. No page errors or unexpected page overflow. |
| TypeScript | `tsc -b --noEmit` passed. |
| ESLint | 0 errors; 8 existing fast-refresh warnings. |
| Ruff, affected backend features/scenarios | Passed. |
| Production Vite build | Passed; existing Zod annotation and large-bundle warnings remain. |
| `git diff --check` | Passed. |

Additional runs (overlap with the table above; counts must not be added as unique tests):

- `assignment-additional-confirm.log`: 27 passed, 1 outdated Daily-history fixture failed, 1 optional registration-browser check skipped. The corrected resume test, deliberate same-product creation, concurrent same-key retries, profile-pending binding and corruption rollback all passed in this run. The Daily-history fixture was updated to supply mandatory disbursement fields and compare the exact post-link Application snapshot after the existing version fence; all original final history/data assertions remain.
- `assignment-graph-final.log`: 2 passed after final relationship validation changes (existing Employee transfer, explicit Owner synchronization and corrupt-reference transaction rollback).
- `assignment-final-ui-summary.log`: 3 files / 9 tests passed after the final result-count UI change (bulk assignment, persistent intents and product selection).
- `assignment-frontend-timeout-confirm.log`: all 4 unchanged NativeConnectionsPanel tests passed in isolation. The complete-suite run itself still records the timeout rather than being mislabeled fully green.
- `assignment-history-confirm.log`: all 8 Daily identity/history and Document Collection HTTP scenarios passed on the owned replica. This covers the seven previously skipped standalone Daily contracts without requiring an external database URI. The only fixture adjustment supplies existing mandatory disbursement data and accounts explicitly for the pre-existing source-version fence; final exact Application/history assertions remain.

Final TypeScript and ESLint checks passed; the final production bundle built successfully (600 modules, 21.09 seconds). Ruff and whitespace checks passed. Generated TypeScript build metadata was restored byte-for-byte to HEAD.

## Reproduction, artifacts and limits

- Backend uses `PYTHONPATH=backend;tests/api`, `AFS_PARTNER_MONGO_CHECK=1`, pytest `--asyncio-mode=auto -q --tb=line`. The existing fixture launches an owned disposable replica on an ephemeral loopback port. SMS/private storage are test doubles. No configured application database is used.
- Frontend checks use existing cached Node 22 (`frontend/node_modules/.cache/voice-node22/node.exe`) because installed Vitest requires it; dependencies/lockfiles were not changed. Run Vitest with `--maxWorkers=2`, TypeScript, ESLint and Vite build from `frontend`.
- Browser additionally uses `AFS_ASSIGNMENT_BROWSER_CHECK=1` and `tests/api/test_assignment_followup_partner_browser.py`. It serves the production bundle locally and blocks external requests. Screenshots/JSON: `frontend/node_modules/.cache/assignment-followup-partner/browser/`. Logs: `frontend/node_modules/.cache/assignment-*.log` (ignored artifacts).
- Real ambiguous/corrupted legacy graphs require authorized review. Ordinary unambiguous existing records need no manual reconciliation. Daily grouping preserves underlying application-specific workspaces and histories, rather than merging their financial identities.
- Existing transaction-capable MongoDB deployment remains required; no unsafe partial-write fallback was added. No new indexes or production migration are required by these additive fields.
- QR still requires an approved verification/payment provider. No false verification or payment QR is generated, and manual payment recording remains available.
- No production data/settings were inspected or modified. No commit, push, deployment, production restart, production backfill/index operation or configuration change occurred.

## Exact changed-file inventory

Paths relative to repository root. Generated TypeScript build metadata was restored to its original bytes.

| File | Reason |
| --- | --- |
| `backend/app/features/customer/mappers.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/customer/models.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/customer/ownership.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/customer/registered_accounts.py` | Display effective Customer primary employee, including historical/profile-pending identities. |
| `backend/app/features/customer/registration_ownership.py` | Customer ownership on the existing registration identity before profile submission. |
| `backend/app/features/customer/repository.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/customer/schemas.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/customer/service.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/daily_operations/customer_assignment.py` | Customer working-list ownership, preserved application histories, Owner bulk preview/confirm/results. |
| `backend/app/features/daily_operations/identity.py` | Customer working-list ownership, preserved application histories, Owner bulk preview/confirm/results. |
| `backend/app/features/daily_operations/router.py` | Customer working-list ownership, preserved application histories, Owner bulk preview/confirm/results. |
| `backend/app/features/daily_operations/service.py` | Customer working-list ownership, preserved application histories, Owner bulk preview/confirm/results. |
| `backend/app/features/leads/assignment_engine.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/leads/document_collection.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/leads/repository.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/leads/service.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/loan_management/service.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/features/referral_partner_management/finance.py` | Current coverage and independent product contracts through the existing rule publisher. |
| `backend/app/features/referral_partner_management/finance_router.py` | Current coverage and independent product contracts through the existing rule publisher. |
| `backend/app/features/referral_partner_management/kyc.py` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `backend/app/features/referral_partner_management/payment_beneficiary.py` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `backend/app/features/referral_partner_management/portal_router.py` | Current intake coverage gates and fingerprinted independent/referral request handling. |
| `backend/app/features/referral_partner_management/portal_service.py` | Current intake coverage gates and fingerprinted independent/referral request handling. |
| `backend/app/features/referral_partner_management/service.py` | Effective approved-baseline eligibility and candidate review compatibility. |
| `backend/app/features/workflow_engine/repository.py` | Canonical Customer assignment, effective reads/access, transactional mirrors and compatible existing assignment paths. |
| `backend/app/worker/tasks/partner_retention.py` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `docs/ASSIGNMENT_FOLLOWUP_PARTNER_COMMISSION_IMPROVEMENTS_REPORT.md` | Consolidated implementation, validation and limitations report. |
| `frontend/src/features/customer/api.ts` | Explicit new-application request with resume compatibility. |
| `frontend/src/features/customer/applicationIntent.test.ts` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `frontend/src/features/customer/applicationIntent.ts` | Deliberate independent application creation with reload-safe request retries. |
| `frontend/src/features/customer/pages/ProductSelectionPage.test.tsx` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `frontend/src/features/customer/pages/ProductSelectionPage.tsx` | Deliberate independent application creation with reload-safe request retries. |
| `frontend/src/features/customer/pages/RegisteredCustomersPage.tsx` | Display effective Customer primary employee, including historical/profile-pending identities. |
| `frontend/src/features/daily_operations/CustomerBulkAssignment.test.tsx` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `frontend/src/features/daily_operations/CustomerBulkAssignment.tsx` | Customer working-list ownership, preserved application histories, Owner bulk preview/confirm/results. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Customer working-list ownership, preserved application histories, Owner bulk preview/confirm/results. |
| `frontend/src/features/referral_partner_management/components/CommissionCoverage.tsx` | Current coverage and independent product contracts through the existing rule publisher. |
| `frontend/src/features/referral_partner_management/components/MultiProductRules.test.tsx` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `frontend/src/features/referral_partner_management/components/MultiProductRules.tsx` | Current coverage and independent product contracts through the existing rule publisher. |
| `frontend/src/features/referral_partner_management/components/PartnerPaymentDetails.tsx` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `frontend/src/features/referral_partner_management/kycApi.ts` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.tsx` | Current coverage and independent product contracts through the existing rule publisher. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.test.tsx` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.tsx` | Versioned approved KYC baseline, pending review, beneficiary safety and existing retention rules. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.test.tsx` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | Deliberate independent application creation with reload-safe request retries. |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Deliberate independent application creation with reload-safe request retries. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.tsx` | Current coverage and independent product contracts through the existing rule publisher. |
| `scripts/assignment-followup-partner-ui-check.mjs` | Isolated production-bundle browser validation and truthful pending-KYC expectations. |
| `scripts/commission-payment-ui-check.mjs` | Isolated production-bundle browser validation and truthful pending-KYC expectations. |
| `tests/api/test_assignment_consistency.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_assignment_existing_contracts.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_assignment_followup_partner_browser.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_assignment_followup_partner_journey.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_commission_payment_recovery.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_customer_primary_ownership.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_followup_resolution_batch.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_new_customer_registration_flow.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_partner_commission_coverage.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_partner_daily_commission_workflow.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_partner_finance.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_partner_kyc_updates.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
| `tests/api/test_partner_referrals.py` | Scenario/regression validation; adapt explicit resume, coverage or required disbursement fixture fields while preserving assertions. |
