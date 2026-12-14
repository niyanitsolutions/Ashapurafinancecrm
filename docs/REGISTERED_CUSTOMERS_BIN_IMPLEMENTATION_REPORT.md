# Registered Customers ? application-aware Bin deletion and mobile reuse

Updated 14 December 2026 (IST). This consolidated report supersedes the earlier requirement that individually deleted applications must be purged separately before account purge.

## Confirmed root cause and production evidence boundary

The previous `registered_accounts.move_inside` skipped every application with `is_deleted=True`, correctly preserving earlier individual Bin entries. Its permanent purge then rejected **any** associated application absent from the current account manifest, before evaluating that application's deletion state or retention eligibility. Thus one individually deleted draft could prevent deletion of an otherwise eligible identity indefinitely. This code-level cause and the reported zero-moving/one-linked pattern were reproduced on disposable real MongoDB data.

The specific reported production customer was **not queried**. No approved read-only production connection was available in this session; no credentials were requested. Its actual application/Bin IDs, financial dependencies, deletion state and deployed code version remain unverified. An individually deleted application is a confirmed local reproduction, not a claim about that customer's unseen records. Missing or conflicting historical Bin entries will still require integrity review.

The mobile reservation is the existing `users.mobile` unique index and existing identity-availability checks, including deleted/legacy-formatted identities. Customer creation also checks existing same-mobile profiles. Application deletion alone never removes this authentication identity. The fix releases the reservation only by successfully deleting the eligible old identity/profile in the same transaction as eligible applications. Registration, OTP and login implementations and indexes are unchanged.

## Current implementation

The existing Owner-only Registered Customers listing, historical fetch, name/mobile/Customer ID search, pagination, Refresh and Add Customer remain in place. Owner authorization is enforced by the backend. No employee permissions or role mappings changed.

### Account deletion preview and move

- Inspect all linked applications by existing user/profile foreign keys, without filtering out deleted records. Deletion flags, rather than business status, determine whether an application is already deleted.
- Show total/active/previously deleted counts, drafts, submitted/rejected/approved/disbursed breakdown, IDs, product names, statuses and protected reasons. Business outcomes come from linked workflow status; the existing application model itself supports draft/submitted states. No new application statuses are introduced.
- Zero applications, no profile, no email and incomplete registration are valid. Zero-app confirmation contains no application-deletion warning. Accounts whose applications are all already deleted move alone; no duplicate application Bin entries are created.
- Move eligible active draft applications and recoverable document references with the account, retaining original IDs and lifecycle snapshots. Existing processing/financial/partner policy boundaries remain conservative. Processed applications remain internally retained, rather than being treated as deleted solely because their workflow outcome is rejected/approved/disbursed.
- Preserve earlier individual Bin entries, actors, deletion dates and restore history. Store the deletion-time overview on the account batch for an accurate result message.
- Disable login, revoke sessions and invalidate old PIN challenges through the existing account-batch mechanism. Mobile remains reserved.
- The existing customer deletion-request setting and pending-request completion still use this workflow. Direct irreversible closure stays separate.

### Permanent preview and execution

The new Owner-only `GET /bin/{id}/account-erasure-preview` is additive. Existing individual application APIs and their payloads are unchanged.

A shared read-only eligibility planner is used by preview and again inside the actual purge transaction. It examines current batch members and every associated application. An earlier individually deleted application with one active, unpurged application Bin entry is independently assessed using that entry's **original status**, not its soft-deleted status. A different deletion batch is no longer itself a retention reason.

Eligible historical applications are included only in the permanent operation; the recoverable account manifest and prior Bin history are not rewritten. Current and earlier application records, the eligible customer profile and authentication identity are deleted together. Consumed individual Bin entries receive `purged_at` and the parent purge reference, preserving their original deletion metadata. They can no longer be restored. The parent audit event records erased application counts and the consumed Bin entry IDs.

The Owner confirmation displays name/mobile, total applications, eligible application count, protected records/reasons and whether mobile release is permitted. The confirmation button requires the completed preview, permitted mobile release and typed `DELETE`. The backend independently rechecks eligibility, including changes since preview. Protected business records are not partially erased when identity erasure is blocked.

The completed response confirms identity erasure, erased application count and mobile release. The UI shows success only when both identity erasure and mobile release are explicitly confirmed. Failure remains visible in the modal; it never displays a full-success message for an unconfirmed release.

### Transaction, retries and restoration

MongoDB transactions and the existing retry wrapper cover all identity/application deletes, parent and individual Bin finalization, and the success audit. Every delete checks the expected deletion state and affected count. A failed audit rolls back both batches and identity. Repeated successful purge returns the recorded result. Existing account move/restore idempotency and uniqueness remain unchanged.

A competing individual application restore writes the same application and Bin entry as purge. Transaction conflict/revalidation prevents an erased identity with a restored orphan application. Existing account restore still restores only its own manifest, leaving earlier individual deletions untouched.

The 30-day policy is unchanged. Manual Owner purge uses existing explicit early-confirmation semantics. Scheduled account purge additionally refuses to consume an earlier application entry whose own retention deadline has not elapsed. No production index, schema migration, backfill or data operation is needed for this fix; new fields are optional batch outcome metadata.

## Remaining retention and integrity blockers

There is no approved account-level KYC/document storage-erasure or processed-application anonymization policy in the repository. These protections were not bypassed:

- Financial/repayment/disbursement/payment/commission dependencies, application workflows and required daily history.
- KYC/profile evidence, customer/application documents, embedded storage objects and source/partner attribution evidence.
- Retention holds/deadlines, shared identities, conflicting profiles, historical same-mobile leads and communication dependencies requiring policy review.
- Active applications outside the recoverable batch, missing/ambiguous original Bin ownership, altered lifecycle snapshots or conflicting account-batch ownership.

Known protected dependencies are reported with collection and record ID and retention reason. Several reasons for the same record can be shown. Mandatory business/audit information is preserved. No identifiers on retained financial records are anonymized without an approved rule, and no new account is attached to them. Where identity erasure is blocked, the complete account purge is deferred and the mobile remains reserved.

Document-bearing account purges stop **before storage deletion**. No new S3 deletion path or unsafe partial-storage fallback is introduced. The storage-unavailable scenario verifies that protected documents, identity and mobile remain intact without calling storage. It is not a claim that document erasure is now policy-approved or that an account-level storage retry workflow was implemented. The existing independent Bin cleanup queue and its failure regression tests remain unchanged.

Historical Bin tombstones, audit records, revoked sessions and deletion-request history remain under existing retention by old identifiers; successful deletion does not claim erasure of all system evidence. Successful mobile reuse is restricted to accounts whose business dependencies permit identity erasure. Ambiguous historical account-batch ownership still needs review rather than speculative repair.

## Exact files changed for this fix

| File | Reason |
|---|---|
| `backend/app/features/customer/registered_accounts.py` | Full-state overview, shared erasure planner, eligible cross-Bin purge, exact blockers, atomic outcome/audit metadata and worker deadline guard |
| `backend/app/features/bin/router.py` | Add Owner-only account-erasure preview endpoint |
| `frontend/src/features/bin/api.ts` | Preview and enriched purge-result types |
| `frontend/src/features/bin/pages/BinPage.tsx` | Eligibility summary, protected reasons, guarded confirmation and truthful completion message |
| `frontend/src/features/customer/pages/RegisteredCustomersPage.tsx` | Application-state breakdown and accurate account-move result |
| `frontend/src/features/bin/pages/BinPage.test.tsx` | Preview guards, retention errors, unconfirmed-release behaviour and ordinary purge regression |
| `frontend/src/features/customer/pages/RegisteredCustomersPage.test.tsx` | Application-aware response fixtures and existing listing/confirmation regressions |
| `tests/api/test_registered_customer_bin.py` | 18-scenario matrix, cross-Bin rollback/concurrency/deadline tests; strengthen existing mobile/OTP journey for automatic eligible earlier-Bin purge |
| `scripts/registered-customers-ui-check.mjs` | Real responsive cross-Bin purge/mobile-reuse journey |
| `docs/REGISTERED_CUSTOMERS_BIN_IMPLEMENTATION_REPORT.md` | Consolidated current report |

No individual application deletion service, financial/repayment record implementation, registration/OTP/login implementation, role mapping, retention setting or unrelated module was changed.

## Scenario acceptance matrix

The named matrix runs against the project's disposable loopback MongoDB replica-set fixture. Each applicable case checks preview counts, move, no duplicate/prior-history mutation, mobile reservation while in Bin, restore boundaries, permanent eligibility and unrelated-customer isolation. Eligible cases additionally verify fresh identity and Customer ID after mobile reuse.

| # | Scenario | Expected and tested result |
|---|---|---|
| 1 | Zero applications | Account-only Bin/restore/purge and mobile reuse |
| 2 | No submitted profile | Account-only lifecycle works without profile dependency |
| 3 | One active draft | One eligible application moves/restores/purges |
| 4 | Two active drafts | Both move and purge atomically |
| 5 | One individual Bin + one active | Old Bin entry untouched on move/restore, consumed only by confirmed eligible purge |
| 6 | Two individual Bin entries, no active | Account-only move; both earlier drafts evaluated and purged with identity |
| 7 | Draft + submitted | Correct breakdown; processed record retained; identity purge blocked |
| 8 | Rejected workflow + active draft | Actual deletion flags respected; rejected workflow retained |
| 9 | Approved/disbursed workflows | Accurate business outcomes; protected records and mobile retained |
| 10 | Repayment history | Exact repayment record reason; no protected erase |
| 11 | KYC/document dependency | Exact document reason; recoverable references preserved |
| 12 | Multiple historical Bin entries | Earlier application entries independently assessed and finalized in one purge |
| 13 | Pending deletion request | Existing request correlated/completed by account move |
| 14 | Restored account batch | New batch works; restored history not reused as current ownership |
| 15 | Shared identity | Existing shared-identity security guard refuses unsafe move |
| 16 | No email/incomplete profile | Optional details do not block account-only lifecycle |
| 17 | Storage unavailable + protected document | Refuses erasure before storage access; document and identity retained |
| 18 | Concurrent deletion attempts | One account batch; no duplicates; ordinary lifecycle remains consistent |

Additional tests inject cross-Bin audit failure, race individual restore against account purge, and verify worker retention deadlines. The full existing PIN/OTP test verifies duplicate registration remains blocked after individual application deletion and while in account Bin, original login after restore, automatic eligible cross-Bin purge, successful fresh OTP registration and a new Customer ID/application identity. External SMS is mocked; no real SMS is sent.

## Validation results

| Check | Result |
|---|---|
| Backend: account batches, Bin/cleanup, account-deletion requests, auth and existing customer registration | **84 passed**, 7 deselected; 300.76 seconds |
| Focused final safety suite: 18-scenario matrix, cross-Bin audit rollback, restore/purge race and worker deadline | **21 passed**, 13 deselected; 124.32 seconds (overlaps the broader suite; counts are not additive) |
| Frontend customer and Bin suites | **135 passed**, 21 files; 21.99 seconds |
| Real Chrome browser at 390, 768 and 1366 px | **3 passed**, 29 deselected; 55.51 seconds |
| TypeScript project build/check | Passed |
| ESLint on all changed frontend source/test files | Passed |
| Ruff on changed backend source/test files | Passed |
| Final production frontend build | Passed; Vite build 9.49 seconds |
| Git whitespace check | Passed |

All 18 matrix scenarios passed. The browser uses the production build against an isolated loopback test API, verifies no page errors or page overflow, and covers Owner navigation, search, add without application, cancel, duplicate refusal, restore/original login, cross-Bin purge and fresh same-mobile identity. Existing search/pagination tests and ordinary application Bin regression assertions remain in place. Earlier purge assertions that required separate manual application purge were replaced by the new stronger automatic cross-Bin contract; no financial-retention assertions were removed.

The scoped checks above are not a claim that the entire repository test suite or global lint is clean. Nonblocking existing warnings include pytest/dependency deprecations, third-party Zod comment annotations and the large frontend bundle warning. The build is local only. The report and screenshots use dummy test accounts.

All testing uses dummy accounts and disposable databases. Production records were not read, exported, altered or deleted. No commit, push, deployment or production restart was performed.
