# Partner KYC document review, reupload and submission history

Date: 8 December 2026 (Asia/Kolkata). Local implementation and validation only.

## Root causes

1. KYC reads returned all uploaded document rows, mixing abandoned selections, draft replacements and submitted documents. Both Partner and Owner pages rendered that list directly.
2. The existing `version` is an optimistic edit/review revision. Showing it as a submission number confused saves/reviews with actual submissions.
3. Submitted snapshots preserved IDs and answers, but document review statuses lived on reusable document rows. Reading those rows alone could attribute a later decision to an earlier submission.
4. Owner document actions shared the overall remark input. Individual errors/statuses were not presented beside each document, and the document update did not check its compare-and-set result.
5. The original tablet two-column file inputs exceeded their available content width beside the sidebar.

## Draft uploads: before and after

Before: every upload was retained as a document row, and the UI could display multiple uploads for the same field. Unsaved recovery depended on scanning historical upload metadata in the frontend.

After: `partner_kyc_drafts` stores one current pointer per field under the authenticated Partner ID (`_id`). Uploading another PAN replaces only the PAN pointer. Other fields remain unchanged. The current Partner form renders one document per field; the Owner review reads only the latest submitted document map, not draft replacements. Before any submission, the Owner sees no submitted documents or draft answers.

The physical upload rows and upload audit events remain intact for security/retention purposes. They are explicitly labelled **Upload audit (not submitted versions)** in the separate history selector. They do not become submitted-version entries. No existing document, submitted snapshot or audit entry is deleted or overwritten by draft selection.

The existing file decoder, PDF/image security validation, MIME/content checks, size limits, encryption, random private object keys, S3 server-side encryption and document authorization are unchanged. The UI retains uploading/error/retry behavior and entered scalar values. On success it uses the server's processed file size and filename. A failed upload does not replace the current pointer. Uploads recheck the current KYC/account state in the commit transaction and participate in a KYC write fence.

Older unsaved uploads are recovered using the previous latest-compatible-pending-upload behavior when no draft-slot record exists. This fallback does not rewrite historical rows. The next successful upload initializes the slot map while retaining the other recovered fields. Expired/purged draft references are excluded, while valid new renewal uploads remain recoverable.

## Submission versions and immutability

Only successful Submit KYC inserts a snapshot into the existing `partner_kyc_submissions` collection. The displayed `submission_number` counts real submissions: first submission is Version 1; resubmission is Version 2. Draft saves, uploads, replacements and reviews do not increase that number. The original `version` remains the concurrency token used by existing API callers and indexes.

Snapshots now also contain safe document metadata and the document review state at submission. Submitted document IDs, submitter, submission timestamp, encrypted answers, form configuration ID, retention deadline and agreement evidence remain preserved. Approved unchanged documents carry forward; new replacement documents begin Pending. Existing configuration compatibility and required-document/consent/agreement checks remain active.

Review outcomes are appended to the existing audit log with their submission ID. History combines the immutable snapshot with the corresponding append-only review evidence. It never rewrites a snapshot to update a badge. Legacy snapshots without embedded document metadata are projected from retained document metadata and their historical review audit evidence; no backfill modifies them.

The existing Partner revision compare-and-set, unique Partner state/submission indexes and Mongo transactions prevent duplicate submissions on double-clicks or concurrent requests. A stale retry returns HTTP 409 rather than creating another version. Upload and submission operations share the draft-slot transaction fence. Reused document revision tokens are advanced for a new submission, so a stale old review screen cannot review a carried-forward document as though it were still the prior version.

## Owner review and remarks

The current review list has one card per document in the latest submitted version. Successful reviews also synchronize the Owner queue row with the selected KYC status, avoiding stale contradictory statuses. It shows the configured document label, submitted filename, View Document, a colored status badge, individual remark, review timestamp and nearby Approve/Reject/Reupload Required controls.

Approval persists immediately and shows green Approved after the API response. Reject and Reupload Required require a specific remark (at least three characters, including an alphanumeric character); whitespace and punctuation-only explanations are rejected by the backend. Exact accepted remarks are retained. API failures display beside the affected card and leave the prior displayed decision intact. A successful decision followed by a refresh failure is explicitly reported as saved-but-not-refreshed.

Document compare-and-set updates must modify exactly one row. The frontend sends the current submission ID with the document revision. The backend rejects stale submission IDs/revisions and records reviewer, timestamp, decision and remark in the audit trail. Concurrent owner decisions cannot silently replace each other. Unsubmitted scalar/document draft corrections do not replace what the Owner is reviewing; audited sensitive-value reveal also reads the submitted snapshot.

Overall KYC status and the separate Approve Complete KYC action remain distinct from per-document badges. Required documents must all be approved, required scalar controls verified, agreement acceptance complete and KYC unexpired. Complete approval is additionally blocked while unsubmitted draft corrections exist. Account activation remains a separate, unchanged Owner workflow.

## Partner feedback and history UI

Above the form, the Partner sees the latest actual submission number and overall status, or Draft - not yet submitted. Rejected/reupload-required items display prominently under Action Required, including each exact Owner remark and an Update button that scrolls/focuses the affected field. Approved files are identified as retained and do not require replacement. Draft uploads are explicitly labelled not submitted. After correction submission, the next numbered version displays Awaiting Owner review.

The old repeated document list at the bottom is removed. Each current file has one local preview action beside its field. KYC Submission History is a separate expandable section on Partner and Owner screens and is the default historical view. Each entry shows its actual submission number, date/time, overall result, document outcomes, remarks and review timestamps. Raw uploads/review audits remain available as clearly labelled separate categories. The history section has an explicit loading state.

Tablet/mobile KYC fields use one column until the desktop breakpoint; file controls are constrained to their container width. No shared CRM layout or shared signature component was changed.

## API, data and migration changes

- Existing URLs and request concurrency fields are retained.
- Document review accepts an optional `submission_id` for compatibility; current frontend callers supply it. The response adds the persisted review state/revision metadata for immediate display.
- KYC reads add `submission_number`, `submission_id`, `submitted_document_ids`, `submitted_documents` and `draft_document_ids`. Their `documents` list now represents the current field slots or current submitted version, according to the caller.
- Existing submission-history reads add projected document decisions and a human-facing submission number.
- Additive state/snapshot metadata includes `submission_number`, `submitted_document_ids`, `document_metadata`, `has_draft_changes` and internal review/upload fence revisions.
- New draft-slot documents use MongoDB's existing unique `_id` behavior. No new manually managed index, destructive migration or historical-record rewrite is required. The collection is initialized lazily by normal successful upload operations.
- Existing published KYC forms, security validation, ownership boundaries and retention jobs are unchanged. Existing retention redaction/deletion rules still apply to expired content; historical metadata remains auditable.

## Exact changed/new files

| File | Reason |
|---|---|
| `backend/app/features/referral_partner_management/kyc.py` | Draft-slot persistence/recovery, current/submitted separation, submission numbering/metadata, immutable history projection, review CAS/fences and submitted sensitive-value reads. |
| `backend/app/features/referral_partner_management/kyc_schemas.py` | Optional submission ID on existing document-review request. |
| `backend/app/features/referral_partner_management/portal_router.py` | Enrich existing submission-history responses through the submission-scoped projection. |
| `frontend/src/features/referral_partner_management/kycApi.ts` | Type additive document/submission fields and send submission-scoped review requests. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | Replace repeated upload rows/shared document remark usage with individual submitted-document review cards and separate submission history. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.tsx` | One current slot per field, canonical upload metadata, top correction feedback, local previews, numbered submission/history and tablet sizing. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycHistoryPage.tsx` | Default to actual submissions and distinguish raw upload/review audits. |
| `frontend/src/features/referral_partner_management/components/KycDocumentStatus.tsx` | Shared accessible colored status presentation. |
| `frontend/src/features/referral_partner_management/components/KycDocumentReviewCard.tsx` | Individual remarks, immediate persisted decisions, stale/error feedback and current submission scoping. |
| `frontend/src/features/referral_partner_management/components/KycSubmissionHistory.tsx` | Shared read-only, paginated submission history with version-specific outcomes and authorized previews. |
| `frontend/src/features/referral_partner_management/components/KycDocumentReviewCard.test.tsx` | Approval color/persistence, individual mandatory remarks and API-failure/stale-status regression tests. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.test.tsx` | Top feedback, exact reasons, approved carry-forward and single-slot draft replacement regression. |
| `tests/api/test_partner_kyc_document_versions.py` | Slot replacement, compatibility recovery, immutable V1/V2, approved carry-forward, mandatory remarks, draft isolation and real Mongo concurrent submission/review checks. |
| `tests/api/test_partner_kyc_review_browser.py` | Isolated real API/Mongo browser setup for the complete two-version correction journey at three widths. |
| `scripts/partner-kyc-review-ui-check.mjs` | Authenticated browser interactions, exact-feedback assertions, green persisted approval, correction uploads, V2 history and overflow checks/screenshots. |
| `scripts/partner-portal-ui-check.mjs` | Update existing KYC action selectors for the clarified Approve label and synchronize the stale publish-success selector with the existing numbered success message. No regression assertion was removed. |
| `docs/AFS_PARTNER_KYC_DOCUMENT_REVIEW_VERSION_REPORT.md` | Implementation, validation, compatibility limits and review evidence. |
| `docs/screenshots/partner-kyc-review-2026-12-08/*.png` | Synthetic Owner/Partner correction, version-history and approval evidence at each viewport. |

## Validation results

Overlapping runs are listed independently; totals are not additive.

| Check | Result |
|---|---|
| Initial existing KYC/configuration API selection | 25 passed, 2 skipped (real-Mongo opt-ins initially disabled). |
| Expanded KYC/API + real Mongo selection | 34 passed, 0 failed, 0 skipped. |
| Broad backend regression selection | 82 passed, 0 failed, 0 skipped: document versions, KYC, upload/publish, referrals, finance, Partner management, Employee actions and Insurance employee visibility. |
| Focused final correction/draft/retention rerun | 8 passed, 0 failed; includes real concurrent submission/review and renewal behavior. |
| Compatibility/updated KYC rerun | 20 passed, 0 failed, 0 skipped; includes legacy unsaved recovery and real Mongo checks. |
| Focused Partner frontend suite | 41 passed across 8 files, 0 failed; includes new review/feedback tests and existing Partner/configuration behavior. Repeated after the tablet correction. |
| TypeScript | Passed: production `tsc -b` and the earlier no-emit check. |
| Frontend ESLint | Full run: zero errors, eight existing Fast Refresh warnings. Final scoped Partner run: passed. |
| Production build | Passed: 571 modules; existing dependency-annotation and large-bundle warnings remain. |
| Backend scoped Ruff | Passed for changed source and both new API/browser test files. New Python test formatting checks pass. |
| Full backend Ruff | Existing unrelated I001 in `backend/app/worker/worker_settings.py`; left unchanged. |
| Git diff/whitespace | Passed; only KYC, related tests/scripts, evidence and this report. Generated TypeScript cache restored. |
| Full repository/frontend suite | Not run for this task; relevant Partner frontend and backend selections are above. |
| Live S3/production/UAT | Not run. Browser/API storage is synthetic private object storage, not a live customer bucket. |

Backend checks use `backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml`, `PYTHONPATH=backend;tests/api`, `DEBUG=false`. Real Mongo checks enable `AFS_PARTNER_MONGO_CHECK=1`, create loopback-only disposable replica sets and clean them through the existing fixtures. Frontend checks use cached Node 22 at `frontend/node_modules/.cache/voice-node22/node.exe` with Vitest, TypeScript, ESLint and Vite from frontend.

## Browser verification

The final correction journey passed **3 tests, 0 failed, 0 skipped in 51.66 seconds** at **390, 768 and 1366px** against the production frontend build, real local API and disposable MongoDB. It verifies six current document cards, persisted green approval, mandatory individual reasons, two different correction reasons at the top of the Partner page, replacement of only Selfie and Passbook, unchanged approved PAN, Version 2 pending review, retained Version 1 outcomes, final complete approval and no horizontal overflow/browser exceptions. The fixture checks that exactly two submission records exist and the original snapshot is byte-for-byte unchanged as a database document.

Run with `AFS_KYC_REVIEW_BROWSER=1`, `AFS_PARTNER_MONGO_CHECK=1` and the environment above: `pytest -c backend/pyproject.toml tests/api/test_partner_kyc_review_browser.py`. The harness starts only owned loopback API/preview processes and closes them afterward.

Screenshots under `docs/screenshots/partner-kyc-review-2026-12-08/`, each at widths 390, 768 and 1366:

- `owner-version1-corrections-<width>.png`: one card per submitted document, approved/rejected/reupload statuses and individual remarks.
- `partner-version1-feedback-<width>.png`: prominent exact correction feedback above the form.
- `partner-version2-history-<width>.png`: new submission awaiting review and previous submitted outcomes.
- `owner-version2-approved-<width>.png`: retained approvals, corrected-document approvals and complete KYC result.

[Owner review](screenshots/partner-kyc-review-2026-12-08/owner-version1-corrections-1366.png) ? [Partner feedback](screenshots/partner-kyc-review-2026-12-08/partner-version1-feedback-390.png) ? [Version history](screenshots/partner-kyc-review-2026-12-08/partner-version2-history-1366.png)

An initial tablet run found the file-input overflow and failed that assertion; after the local KYC layout correction, all three correction scenarios passed. A new frontend test's cleanup accidentally returned the rejected mock function; its fixture setup was corrected, alongside invalid Testing Library option types. Existing test assertions were not weakened. The existing broad portal browser regression initially stopped at an outdated KYC publish-success text assertion even though publication returned 200; its selector was updated to assert the current numbered success message. The corrected broad portal journey and two final draft/legacy smoke checks passed together: 3 passed, 0 failed (61.42 seconds). This additionally exercised account activation, manual referrals, customer-link submission, disbursement, commission/payout history and suspension against isolated local data.

## Limits, rollback and scope confirmation

Submission numbers are distinct from API concurrency revisions and published configuration versions. Raw upload audit rows still exist by design and remain separately accessible. Legacy historical outcomes depend on retained audit evidence; missing old evidence is not fabricated into an approval. Existing published retention policies can redact expired personal content, so immutable version metadata does not guarantee indefinite file availability.

No destructive migration or production backfill is needed. For rollback, restore these frontend/backend source changes together while retaining the additive draft-slot and submission metadata. Do not delete snapshots, audit events or historical storage objects to roll back the UI. The original fields and concurrency revisions remain present for older code.

No unrelated CRM module, Employee permission ID/definition/grant/role mapping, Employee page/navigation/access behavior, Insurance Management, Partner insurance readiness, loan commission calculation, payout workflow or authentication mechanism was changed. Existing private storage security and KYC configuration requirements remain intact. No commit, push, deployment, production restart, production migration or production-data modification was performed. This is a local review result, not a production release claim.
