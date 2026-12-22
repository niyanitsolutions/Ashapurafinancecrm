# Rating-specific feedback flow update

22 December 2026. This report supersedes the equal-invitation UI behaviour described in the earlier correction report, following the user's latest explicit instruction.

## Result

- **1–3 stars:** the form shows **Submit feedback**. Successful storage opens a centered **Thank you!** popup containing only the thank-you and received messages. There is no copy action, Google invitation or Google navigation.
- **4–5 stars:** the form button changes to **Copy Review & Continue**. Clicking saves the exact rating/comment first, then copies the saved comment and navigates to the existing configured Google destination. The customer pastes, chooses a Google rating and publishes independently. No publication is claimed.
- The click reserves a blank window before asynchronous storage to avoid losing the browser gesture. That window navigates only after success; save failure closes it without copying or navigating. Blocked windows, clipboard denial and missing destinations retain manual-copy/direct-link recovery after successful storage.
- The submitted rating/comment are snapshotted, duplicate submission guards and stable retry keys remain, and every rating is still stored through the existing API. Consent and privacy protections remain unchanged.

This is rating-based review gating and conflicts with the policy requirement in the earlier prompt. That conflict was disclosed before implementation; this update follows the latest requested behaviour and is not described as Google-policy compliant.

## Scope and preservation

The workspace already contained the prior UI correction. No existing uncommitted changes were reverted. No backend, database, configuration, permissions, QR generation, registration or dashboard implementation was changed by this follow-up.

Files changed by this follow-up:

| File | Purpose |
|---|---|
| `frontend/src/features/google_reviews/PublicReviewPage.tsx` | Rating-specific submit labels and post-save flow, centered popup, safe reserved-window cleanup |
| `frontend/src/components/overlays/Modal.tsx` | Optional `centered` prop; defaults preserve all other callers' existing mobile bottom-sheet layout |
| `frontend/src/features/google_reviews/GoogleReviews.test.tsx` | All ratings, low-rating suppression, high-rating copy/navigation, failed-save window cleanup and existing regressions |
| `scripts/common-qr-reviews-browser-check.mjs` | All-rating actions, centered-dialog geometry, exact saved/copy text and high-rating fallback checks |
| `docs/AFS_GOOGLE_REVIEWS_RATING_FLOW_UPDATE_REPORT.md` | This report; new file |

Pre-existing changes to `backend/app/features/google_reviews/schemas.py`, `tests/api/test_common_qr_reviews_browser.py` and `docs/AFS_GOOGLE_REVIEWS_FINAL_UI_CORRECTION_REPORT.md` were preserved without further edits. The earlier Google URL default/configuration behaviour remains; existing saved settings are authoritative.

## Validation

| Check | Result |
|---|---|
| Google Reviews + shared Modal frontend tests | **32 passed** |
| TypeScript | Passed, exit 0 |
| Repository ESLint | Passed, no errors; eight existing fast-refresh warnings |
| Production build | Passed, exit 0; existing annotation/chunk-size warnings |
| Backend/QR/registration regression | **37 passed**, no skips; 140.12 seconds |
| Four-width Chrome/API checks | **1 passed**, 69.48 seconds; all five ratings at 390/768/1366/1920 px |
| Git whitespace/scope review | Passed |

The first frontend run exposed a mock returning `undefined` for a blocked popup; window reservation now normalizes a missing handle to `null`, preventing an unnecessary second attempt. The corrected run passed all 32 tests. Existing modal focus-retention tests pass. Browser screenshots verify that the low-rating popup is centered on mobile and has no Google controls, and the high-rating form displays the requested copy/continue button. Browser geometry assertions verify centering at all four widths. The test saves 20 disposable feedback records and checks exact example comments, real clipboard read/write for five stars, copy fallbacks, popup failure recovery, API error recovery, QR lifecycle/download/decode and registration entry. The full frontend suite was not rerun; affected component and shared-modal tests were run.

Test logs are under the ignored `frontend/node_modules/.cache/reviews-rating-*.log` paths; screenshots are under `frontend/node_modules/.cache/common-qr-validation/browser/`. Tests use disposable loopback MongoDB and local production frontend/API with external hosts blocked. They do not certify live Google availability or publication.

No commit, push, deployment, production service restart or production data change was performed.
