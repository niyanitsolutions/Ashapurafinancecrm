# Product Schema Synchronization and Partner KYC Publishing

Completed locally on 22 December 2026. No commit, push, deployment, production restart, production database access, or production data changes were performed.

## Outcome and evidence boundary

Both workstreams are implemented and validated with disposable data. The exact cause of the deployed KYC HTTP 409 remains **unverified**: production database error details, backend logs and index evidence were unavailable. No production draft was reset or published, no publishing lock was removed, and no newer configuration was overwritten. The findings below are confirmed code-level defects and isolated reproductions, not claims about the production database.

## Product schema synchronization

Confirmed causes:

- Partner Add Customer fetched product metadata but did not render its dynamic product fields.
- Partner link preview rendered only the first schema section.
- Partner link continuation fetched the latest product schema instead of the application's pinned version.
- Partner-link applications fell back to the older profile flow rather than the integrated application flow.
- Application schema reads did not consistently verify that the stored schema belonged to the application's product/category.

The existing shared schema renderer and validators now serve these paths consistently. Required, hidden, conditional and validation metadata remain authoritative. Product changes clear obsolete product answers/errors. Linked preview renders all schema sections, and continuation uses the pinned application schema. Older drafts remain pinned even after a new version is activated. Mismatched application/schema relationships fail without changing data.

Separate existing account identity, contact, DOB and consent controls remain in place. Product Schemas settings, field definitions and business rules were not rewritten. Source attribution, assignment, uploads and deliberate application creation remain intact. Tests use newly created synthetic Personal, Business and Vehicle schemas; live product-schema values were neither accessed nor certified.

## KYC publishing

The existing lifecycle is: validate configuration → transaction → completed-request receipt check → base-version comparison → counter allocation → immutable version → receipt → notification job → audit → commit. There is no persistent application publishing lock in this path.

Confirmed defects and reproductions:

- Every duplicate-key failure was treated as temporary contention. A persistent unique constraint therefore produced misleading retryable conflicts. A disposable-database constraint reproduces this condition.
- Uncertain commit results were not handled as an explicit same-transaction commit retry. A lost acknowledgement can occur after the server has committed.
- During implementation, a real MongoDB fault test showed that the installed Motor helper's auto-committing transaction context could raise before its later commit-retry loop. The implementation therefore uses an explicit KYC-only transaction runner, without an auto-committing context.

Transactions use snapshot reads, majority writes and primary reads. A transient transaction failure can retry the callback; an unknown commit result retries the same transaction's commit. The 15-second retry budget is not a lock lease and cannot reset or steal another publication. On an exhausted uncertain commit, a matching completed receipt can establish success without rerunning writes. Actor/fingerprint validation remains enforced.

Persistent uniqueness failures now receive a non-retryable conflict. Safe diagnostics include an operation reference, lifecycle phase, database code/type and conflicting field names only. Raw database messages, key values, secrets and KYC field contents are not logged. Unexpected database errors no longer masquerade as ordinary concurrent edits.

Existing base-version checks prevent stale clients from overwriting a newer version. Immutable versions, old submissions and draft payloads are preserved. Configuration reads are non-cacheable. The Owner page refreshes after publication without downgrading a confirmed version or misreporting refresh failure as publication failure.

## Validation results

These runs overlap and should not be added together:

| Check | Result |
|---|---|
| Broad backend schema/customer/registration/Partner/KYC regression | 108 passed, 1 skipped |
| Final targeted real-Mongo recovery, schema and QR onboarding regression | 17 passed |
| Browser/API integration against local production frontend bundle and disposable MongoDB | 1 passed; 12 application consumer scenarios plus KYC publication/submission |
| Full frontend suite | 144 files, 850 tests passed |
| Final affected frontend suite | 4 files, 23 tests passed |
| TypeScript | Passed, exit 0 |
| ESLint | 0 errors; 8 existing fast-refresh warnings |
| Ruff, all Python files changed by this assignment | Passed |
| Production frontend build | Passed; annotation/chunk-size warnings |
| Git whitespace check | Passed |

The backend suite's skipped opt-in browser test was exercised separately by the successful browser run. Repository-wide Ruff has an existing unrelated import-order issue in `backend/app/worker/worker_settings.py`; that file was not modified.

Coverage includes all four consumers across three synthetic products; required/hidden fields; forged client validation flags; product switching; archived schema pinning; invalid schema relationships; repeated publication; simultaneous identical/different requests; immutable history; unique constraints; rollback; cancellation; lost abort acknowledgements; lost commit acknowledgements; exhausted retry budget and receipt reconciliation; and separate-database isolation.

The browser test uses actual Employee, Partner and Customer sessions, disposable OTP registration, application creation and link consent/claim. It publishes a reordered KYC version through the Owner UI, reloads it, verifies the new Partner field order, and submits dummy documents against the new version while checking old submissions remain unchanged. External hosts are blocked. Existing referral-attribution guards were preserved; separate dummy customers exercise direct and partner-linked paths.

## Exact files for this assignment

| File | Reason |
|---|---|
| `backend/app/features/customer/application_onboarding.py` | Include partner-link integrated onboarding |
| `backend/app/features/customer/service.py` | Validate pinned schema/product relationship |
| `backend/app/features/customer/router.py` | Use validated pinned schema reads |
| `backend/app/features/referral_partner_management/portal_service.py` | Use validated application schema |
| `backend/app/features/referral_partner_management/kyc.py` | Publication diagnostics, error classification and receipt reconciliation |
| `backend/app/features/referral_partner_management/kyc_publish_transaction.py` | Explicit transaction and commit retry ownership; new file |
| `backend/app/features/referral_partner_management/portal_router.py` | Prevent configuration caching |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | All-section preview and partner-link integrated profile |
| `frontend/src/features/customer/pages/StaffAddCustomer.tsx` | Clear obsolete product errors |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Render and validate existing dynamic schema |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | Pinned schema continuation |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.test.tsx` | Mock the pinned schema endpoint |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | Safe post-publication refresh |
| `frontend/src/features/referral_partner_management/kycApi.ts` | Non-cacheable configuration fetch |
| `frontend/src/features/customer/schemaConsumers.test.tsx` | Consumer and product-switching regressions; new file |
| `tests/api/mongo_unit_transactions.py` | Match transaction session interface in test adapter |
| `tests/api/test_product_schema_consumers_sync.py` | Real-database schema consumer matrix; new file |
| `tests/api/test_schema_kyc_publish_recovery.py` | Real-database concurrency/failure/recovery; new file |
| `tests/api/test_schema_kyc_browser.py` | Disposable local browser/API driver; new file |
| `scripts/schema-kyc-browser-check.mjs` | Browser scenarios; new file |
| `docs/AFS_SCHEMA_KYC_BASELINE.md` | Pre-change findings and scope; new file |
| `docs/AFS_PRODUCT_SCHEMA_AND_KYC_PUBLISH_FIX_REPORT.md` | Consolidated report; new file |

## Preservation and outstanding items

No production migration, index operation, environment-file change or permission change was made. A test-only index is created solely inside the disposable database to reproduce uniqueness failure. Existing configuration definitions were not changed by implementation.

The workspace already contained uncommitted QR/Google Reviews work. Baseline hashes preserve 33 of those files byte-for-byte. Three shared files required additions for this assignment: customer onboarding, customer service and ApplicationPage. Their prior QR behavior remains covered by regression tests. Prior changes were not reverted or included as new work in the file table above.

Production follow-up remains necessary: collect the new sanitized publication phase/code/field-name diagnostics and correlate them with the failing operation before identifying the live cause. Do not reset locks, delete indexes or replay a publication with a new request key merely on the basis of HTTP 409. Production operation and deployment remain with the user.
