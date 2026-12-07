# Partner KYC upload and configuration publishing fix report

Date: 7 December 2026. Scope: existing Partner KYC uploads, Owner configuration publication, and synchronization of open KYC forms.

## Root causes

### PDF rejection

`validate_file` rejected every link in a Partner document, including normal HTTP links created by scanners and PDF editors. Only agreement PDFs could contain those links. Its raw-byte/object-text checks also treated ordinary `OpenAction` and `AA` structures, and security-like words inside metadata strings, as active payloads without distinguishing their meaning.

The fix inspects parsed/decompressed PDF object syntax, excludes metadata strings/comments from action checks, and recognizes escaped PDF names. Normal web/email and internal navigation links are accepted and removed. Annotation/widget appearances are preserved as static content. Open/additional actions are removed. JavaScript, launch actions, embedded files, rich media/XFA, external-file navigation and submission/import actions remain rejected. Unsafe link schemes remain rejected. Parsing never executes document JavaScript or launch actions.

### Missing upload state

The file input was cleared immediately after selection, with no independent per-field filename, size, progress or failure state. Only a general page message and document-ID flag indicated completion. Failures used the page-level error banner, making PAN/photo failures hard to associate with a field. Existing content inspection already supported JPEG and PNG; the missing UI state was independent of the PDF-link rejection.

Each upload now has field-specific selected filename, size, uploading, confirmed-success and failure states. Existing saved document metadata populates the corresponding field on reopening. The page also recovers the newest compatible confirmed pending upload that completed before Save Draft; locked submissions and historical records are unchanged. A synchronous operation guard prevents overlapping uploads/submissions. Failures retain answers, previously confirmed document IDs, and the selected file in memory for a Retry Upload action. Files are not persisted in browser storage. Field errors clear when corrected; scrolling/focus happens after React has re-enabled controls.

Generic or missing browser MIME values now use content signatures to select a decoder. Explicit MIME/content mismatches remain rejected; full PDF/image decoding still follows signature detection.

### Publish concurrency

Publication had no request key, completed-operation receipt, expected-base-version check or transaction retry. It blindly incremented a counter and inserted a uniquely indexed `form_version`. A missing/stale counter can therefore generate a duplicate version during a sequential publish. The shared route handler translated every duplicate-key exception into the reported concurrent-Partner-request message, hiding that distinction. Transient transaction conflicts also reached that handler without a service-level retry.

The missing/stale-counter case is reproduced in synthetic regression coverage. Production database/index state was not inspected; the exact index involved in the reported production occurrence cannot be independently confirmed. No previously completed publish key was being reused by the old UI: that UI did not send a publish key at all.

The fix reconciles the counter with the highest existing version inside the publish transaction, then allocates the next version. Each new UI operation uses a UUID; unchanged uncertain retries reuse that UUID. An atomic receipt in `partner_kyc_publish_requests`, keyed by its built-in unique `_id`, binds the actor, configuration fingerprint and result. Reusing a completed key with different content returns a controlled conflict. Transaction contention is retried within the service. The expected base ID prevents silently publishing over a newer configuration. Real edit conflicts offer an explicit load-current action that warns it replaces unsaved edits.

## Files changed

| File | Reason |
| --- | --- |
| `backend/app/features/referral_partner_management/kyc.py` | PDF validation/sanitization, MIME fallback and processed-size enforcement; transactional publish receipts/retries/version allocation; structured field errors; active-version submission check; compatible document reuse across configuration versions. |
| `backend/app/features/referral_partner_management/kyc_schemas.py` | Added a publish-only request schema with optional UUID request key and expected base ID. Existing configuration/submission schemas remain intact. |
| `backend/app/features/referral_partner_management/portal_router.py` | Bound the existing publish endpoint to the publish request schema. Authentication and authorization dependencies are unchanged. |
| `frontend/src/features/referral_partner_management/kycApi.ts` | Sends publish request/base IDs and types already-returned document size/version metadata. |
| `frontend/src/features/referral_partner_management/kycFormState.ts` | KYC-only state compatibility, change summaries and error mapping; reuses the existing scalar-field validator without modifying it. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.tsx` | Field upload states/errors, first-error scrolling/focus, operation guard and configuration polling/review prompt. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | Publish operation keys, duplicate-click guard, retry behavior, current published version and conflict recovery. |
| `frontend/src/features/referral_partner_management/kycFormState.test.ts` | Changed requirements/options/agreements, retained compatible documents, reopening confirmed uploads and consent renewal. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.test.tsx` | Filename/progress/confirmation, upload failure recovery, preserved values and new-version notification/application. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.test.tsx` | Duplicate-click blocking, sequential operation keys, uncertain retry and edit conflict recovery. |
| `tests/api/test_kyc_targeted_configuration.py` | Updated the old expectation that normal Partner PDF links must be rejected. |
| `tests/api/test_partner_kyc_upload_publish.py` | PDF/image/content/size coverage, publish idempotency and counter recovery, active-version validation, compatible uploads and real MongoDB publish races. |
| `scripts/partner-kyc-upload-publish-ui-check.mjs` | Reproducible desktop/mobile browser checks using synthetic API responses and a temporary local component harness. |
| `docs/PARTNER_KYC_UPLOAD_AND_PUBLISH_FIX_REPORT.md` | Consolidated findings and verification. |

## Upload rules and protections

- PDF, JPG/JPEG and PNG are accepted only where the configured field permits that MIME/type. PDF-only, image-only and signature requirements remain enforced.
- Both original and processed content must fit the configured field limit. The existing configuration range of 1–10 MB, PDF limit of 1–30 pages and image limit of 20 megapixels remain in place.
- PDF parsing rejects malformed/repaired documents and invalid passwords. Ordinary annotations are flattened; clickable navigation/actions are not retained. Password protection is removed only after successful authentication, as before.
- JPEG/PNG files must fully decode and are re-encoded, stripping image metadata and unrelated trailing data. Unsupported files and executables renamed as PDFs are rejected. Explicit MIME/content mismatches are rejected.
- Uploads remain authenticated multipart files, not external URL references. Private storage still uses random server-generated keys, application encryption and server-side encryption. No private storage URLs or credentials were added to browser responses.
- Existing Partner ownership checks, Owner-only review, consent, document expiry, retention/deletion protections and immutable document/history records remain in place. Filename basename handling is unchanged; React renders filenames as text.
- Replacing an upload adds a new document and retains the existing records. An upload failure does not replace an already-confirmed document ID.

## Open-form synchronization and history

The Partner page checks the active configuration every 30 seconds and on window focus. Editable forms show a new-version notice with changed/removed fields, agreement changes and retention changes. No form state is replaced silently. The Partner explicitly applies the new version; compatible answers and document IDs remain. Removed/type-incompatible fields or uploads that no longer meet size/type rules need review or replacement. Their stored document/history records are not deleted.

The applied version is revalidated using the existing scalar validator plus KYC document/consent/agreement requirements. Changed retention requires renewed consent. New agreement IDs are not auto-accepted, and opening each agreement remains required. The final API submission checks the active configuration inside a transaction serialized with publication; stale forms return a review-and-update conflict. Cross-version document reuse independently checks Partner ownership, field identity/type, current MIME/size restrictions and expiry.

Submitted/locked KYC retains its original form, document and agreement references. Existing current-agreement renewal remains separate for locked submissions. Publishing never rewrites old configurations, submissions or agreement PDFs.

## Verification

All commands use local files and synthetic test data. A cached Node 22 runtime was used; no dependencies were installed or upgraded.

| Check | Actual result |
| --- | --- |
| Backend: `AFS_PARTNER_MONGO_CHECK=1`, pytest with `backend/pyproject.toml`, `test_kyc_targeted_configuration.py`, `test_partner_kyc.py`, `test_partner_kyc_upload_publish.py` | 38 passed. Includes the disposable local replica-set audit rollback test, duplicate simultaneous publishes and conflicting simultaneous edits. |
| Frontend: Vitest for `src/features/referral_partner_management` | 36 passed across 7 files, including relevant existing Partner regressions. |
| Browser harness: `scripts/partner-kyc-upload-publish-ui-check.mjs` | Passed at 390 px and 1366 px: selected filename/size, uploading and confirmed states, field errors/focus, preserved answers/uploads, version prompt/application, distinct sequential publish keys and no horizontal overflow. Uses mocked API responses; backend validation is tested separately. |
| TypeScript | Passed. |
| Frontend production build | Passed. Existing dependency annotation and bundle-size warnings remain. |
| Scoped frontend ESLint and backend Ruff | Passed. |
| Browser script syntax | Passed. |
| Final diff/whitespace checks | Passed; no unrelated feature files are included. |

After the final PDF annotation-flattening hardening, the focused parser/upload suite ran again: **25 passed, 1 skipped**. The skipped opt-in MongoDB concurrency test had already passed in the full run with `AFS_PARTNER_MONGO_CHECK=1`; concurrency code was unchanged by the PDF hardening.

## Limits and change control

- Live S3 and production browser sessions were not used. Storage integration tests use an encrypted in-memory object store; real transaction/concurrency tests use an isolated, disposable MongoDB replica set.
- New publication receipts are created by normal API transactions using MongoDB's existing `_id` uniqueness. No migration, new dependency or historical-data rewrite is needed. Legacy API callers may omit the two new optional publish fields; those callers do not gain request-key idempotency/expected-base protection until they supply them.
- Notification timing is up to 30 seconds or the next focus event; network failures keep local form values and retry on the next check. No new realtime infrastructure was added.
- Incompatible fields/documents require review after explicitly applying a newer version. Historical documents remain available under existing access and retention rules.
- PDF normalization changes interactive annotations into static appearances and removes links/actions. It does not preserve cryptographic PDF signature validity.
- Test output includes existing pytest/AnyIO and mongomock deprecation warnings. No tests are claimed against production data or live storage.
- Employee permissions/pages/workflows/date utilities, Loan applications, referral/commission calculations, Partner account creation/login, Insurance Management and other CRM modules were not modified.
- No commit, push, deployment, production migration, production service restart or production-data change was performed. The local browser harness uses a separate development server and removes its temporary harness files.
