# Registered Customers and account Bin implementation

Implementation and validation: 14 December 2026 (IST). No commit, push, deployment, production restart, production database access, migration or production data change was performed.

## Delivered behaviour

- Owner-only **Registered Customers** navigation and route. Every API endpoint independently enforces the existing Owner policy; no employee grants or role mappings changed.
- Listing starts from existing registered customer login identities and joins existing profiles. It includes historical registrations, portal registrations and registrations awaiting a profile. It searches name, mobile and Customer ID, paginates, refreshes, and reports total and active application counts. Accounts in Bin and irreversibly closed accounts are excluded.
- **+ Add Customer** validates name/mobile/email, rejects existing mobile identities, Bin reservations and conflicting historical profiles, and reuses the existing profile service and Customer ID counter. It creates no application and does not link historical same-mobile leads. The pending account uses the existing first-time Create PIN/OTP activation flow; no credentials or OTP are supplied by the Owner form.
- Explicit typed `DELETE` confirmation moves the account and eligible linked draft applications/documents into a single parent entry in the existing Bin. Original record IDs, credentials, history, assignments, timestamps and relationships remain recoverable. Active sessions are revoked and PIN challenges invalidated. Customer login is blocked while in Bin.
- Processed applications, workflows and partner-attributed applications remain retained internally. The customer profile remains available to internal retained references, marked `in_bin` and excluded from active customer listings. It is not copied into a new customer store.
- Bin adds the Registered Customers module and mobile/batch counts. Existing modules, application deletion, file-cleanup queue and 30-day retention duration are unchanged.
- Restore uses the parent batch manifest and restores only that operation's lifecycle changes. Earlier individually deleted applications remain deleted. Original account status and credentials return; revoked sessions do not. Expired, purged, shared or altered batches fail safely.
- Permanent deletion requires typed `DELETE`, checks dependencies and retention evidence again inside the transaction, and atomically removes only eligible batch members. A successful eligible purge releases the old mobile identity. Re-registration uses new user/profile IDs and a new Customer ID.
- The existing customer deletion-request setting remains default OFF. OFF rejects new requests but does not block direct Owner management. ON uses the existing request/review/history implementation; approval now moves to Bin, rejection leaves the account active. Existing direct account closure remains a separate operation.

## Consistency and storage

Account creation, deletion, restoration and purge use the existing MongoDB transaction wrapper and session-bound database adapter. Transaction support is required; there is no partial nontransactional fallback. Concurrent writes retry through the existing wrapper. Tests cover concurrent deletion and creation, rollback on audit failures, lifecycle integrity changes, and idempotent retries.

The existing `bin_entries` collection receives an account member manifest containing collection/record IDs and prior/expected lifecycle fields, parent account ID, actor, timestamps, batch version, linked/retained counts and mobile. Password/PIN hashes are not copied into Bin. Recoverable credentials stay in the original disabled user record. Restore/purge timestamps and audit events record the outcome. Purged Bin tombstones and existing audit/session/request evidence remain subject to existing retention; this is not a claim to erase every trace of the customer.

The only new index is `one_active_registered_account_bin`: unique `(resource_key, document_id)` for active Registered Customers Bin entries. It is installed through the existing customer index startup path, together with the Owner-only navigation item. It was exercised only on disposable local test databases. No production index operation or backfill ran. Existing documents need no migration; absent optional batch fields preserve existing behaviour.

## Retention limitations and blockers

No approved account-level document/KYC storage-erasure policy was found. The implementation therefore does **not** erase application documents, customer KYC evidence or storage objects through this workflow. Document references can move into the recoverable batch and restore, but their presence blocks permanent account purge. Existing unrelated Bin file cleanup is untouched.

Purge also refuses processed/non-draft applications, application workflows, financial/payment/disbursement/repayment/commission records, daily financial/history dependencies, shared identities, historical same-mobile leads or profiles, communication dependencies, embedded financial/document/source evidence, retention holds and unrecognized profile evidence requiring review. It reports the blocker, retains the batch, and reserves the mobile. An application deleted individually before account deletion is outside the batch: it is neither restored nor silently erased, and must be handled separately through existing rules before eligible identity erasure.

Consequently, permanent deletion is supported for dependency-free basic accounts and eligible bare draft batches. Accounts with protected dependencies can move into Bin and restore, but cannot be fully erased or release their mobile until an approved retention decision is implemented. The existing cleanup worker applies the same guards after 30 days; it does not bypass them. Restoring an expired batch is blocked pending review.

Registration identities without a submitted profile are listed with their existing user ID and a “profile pending” indication; the implementation does not fabricate or backfill a Customer ID. Orphan customer profiles without a registered login are not represented as registered accounts; Add Customer rejects same-mobile orphan profiles for review rather than creating duplicates.

## Changed files

Paths below are relative to the repository root.

| File | Reason |
|---|---|
| `backend/app/features/customer/registered_accounts.py` | Owner APIs, list/create, batch lifecycle, retention guards, audit, navigation/index installer |
| `backend/app/features/customer/router.py` | Mount new Owner endpoints |
| `backend/app/features/customer/indexes.py` | Register new index/navigation through existing startup |
| `backend/app/features/customer/repository.py` | Exclude account batches from active customer search |
| `backend/app/features/customer/service.py` | Exclude account batches from employee-scoped active customer listing |
| `backend/app/features/customer/account_deletion.py` | Route request approval to recoverable Bin and correlate request history |
| `backend/app/features/bin/registry.py` | Register Registered Customers module |
| `backend/app/features/bin/models.py` | Optional account batch display metadata |
| `backend/app/features/bin/schemas.py` | Serialize optional account metadata |
| `backend/app/features/bin/router.py` | Display metadata; require typed account purge confirmation |
| `backend/app/features/bin/service.py` | Specialized account restore; reject unconfirmed generic account deletion |
| `backend/app/features/bin/permanent.py` | Dispatch only account batches to guarded transactional purge |
| `frontend/src/features/customer/pages/RegisteredCustomersPage.tsx` | Owner list/search/refresh/add/details/delete UI |
| `frontend/src/app/router.tsx` | Add route inside existing Owner guard |
| `frontend/src/components/layout/navConfig.ts` | Add Owner-only sidebar item |
| `frontend/src/features/customer/components/AccountDeletion.tsx` | Truthful request-approval label/message and refresh |
| `frontend/src/features/bin/api.ts` | Optional batch metadata and typed account confirmation |
| `frontend/src/features/bin/pages/BinPage.tsx` | Account metadata, confirmation and visible retention errors |
| `frontend/src/features/customer/pages/RegisteredCustomersPage.test.tsx` | Listing, pagination, role access, create and confirmation tests |
| `frontend/src/features/bin/pages/BinPage.test.tsx` | Account metadata, cancel, typed purge, retention errors and ordinary purge regression |
| `tests/api/test_registered_customer_bin.py` | Disposable real-Mongo lifecycle, authorization, concurrency, OTP/mobile reuse and browser integration |
| `tests/api/test_customer_account_deletion.py` | Update two approval assertions to the required recoverable Bin contract; preserve separate closure coverage |
| `scripts/registered-customers-ui-check.mjs` | Real browser journeys at three widths |
| `scripts/customer-account-deletion-ui-check.mjs` | Existing browser selector follows new approval label |
| `docs/REGISTERED_CUSTOMERS_BIN_IMPLEMENTATION_REPORT.md` | Consolidated implementation and validation report |

No Dev Tracker, assignment engine, employee role/grant, application processing, registration or OTP endpoint implementation was changed.

## Validation results

| Check | Result |
|---|---|
| Backend regression: new account batches, existing Bin/cleanup, auth, registration, customer/portal and deletion requests | **117 passed**, 7 deselected; 363.22 seconds |
| Real browser integration at 390, 768 and 1366 px | **3 passed**, 10 nonbrowser cases deselected; 68.75 seconds |
| Frontend customer and Bin suites | **133 passed**, 21 files; 34.65 seconds |
| TypeScript | Passed |
| ESLint on changed frontend files and Bin feature | Passed |
| Ruff on affected backend features and tests | Passed |
| Production frontend build | Passed; Vite build 26.29 seconds |

Backend tests use the project's owned, disposable, loopback real MongoDB replica-set fixture, dummy customers/applications and mocked Redis. The feature tests exercise actual transactions and indexes. The OTP/mobile-reuse test calls the existing PIN activation, registration start, OTP verification and application submission APIs, mocking only the external SMS transport; no real SMS is sent. It verifies duplicate registration after individual application deletion and while in Bin, original login after restore, and fresh user/profile/Customer IDs after eligible purge. Old retained references are not reattached.

Browser journeys exercise Owner navigation, historical name/mobile/ID search, Refresh, Add Customer without an application, cancellation, deletion, duplicate-mobile refusal in Bin, restore and original password login, visible retention blocking, eligible purge and same-mobile creation with a new Customer ID. Tests assert no page errors/document overflow. Horizontal scrolling is retained for the wide table on mobile. Representative screenshots are in the ignored `frontend/node_modules/.cache/registered-customers-{390,768,1366}.png` files.

The first browser attempt hit an ambiguous test selector for the customer's separate application and account Bin rows. The selector was corrected to identify the customer-account row, and all three journeys then passed. A frontend invocation using the host's older Node failed Vitest startup; the completed 133-test run used the project's cached Node 22. No assertion was removed to obtain a passing run.

Nonblocking toolchain warnings remain: pytest dependency deprecations, a third-party Zod annotation warning and the existing large frontend chunk warning. No full-repository test/lint pass is claimed: checks covered the affected features and their listed regressions. Production configuration, production retention approvals and production data were not verified or altered.
