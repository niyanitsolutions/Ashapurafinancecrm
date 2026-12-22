# Common Registration QR and Google Reviews — Implementation Report

## Scope and status

Implemented both features in the existing FastAPI/React CRM. Registration and review QRs have separate permanent identities and separate public flows. They share only QR persistence/rendering utilities. No environment file, production database, existing role grant, deployed service, or financial record was changed. Nothing was committed, pushed, or deployed.

## 1. Permanent customer-registration QR

- **Leads header → QR Generate**, beside the existing Add New controls. Access uses the existing `leads:leads:view` permission. Only Owners can disable/reactivate the QR.
- The first generation atomically creates one database-scoped `registration` identity. MongoDB's unique `_id` and `$setOnInsert` prevent concurrent duplicates. Further generation/download requests preserve the ID, URL and disabled state. No QR expiry or rotation job exists.
- A QR scan issues an opaque, database-scoped entry ticket, then opens the existing Customer Login/Register and product-selection routes. Existing session restoration finishes before routing a signed-in customer.
- Registration still requires the existing OTP/PIN checks. Application creation, draft recovery, profile handling, uploads, submission and assignment continue through existing services.
- The server validates the entry ticket. Clients cannot set the source by supplying an arbitrary `submission_source`. Valid QR registrations store `registration_source=qr_customer` and the common QR reference; new applications store the existing `submission_source=qr_customer` field.
- QR applications use the existing integrated profile form. This is necessary because its previous source check accepted only `customer_portal`.
- Document Collection displays **QR Customer** for registration-only accounts, drafts and submitted applications. Its existing source filter supports `submission:qr_customer`. The legacy application-to-lead-list mapper also preserves the label. Resuming an older draft preserves that draft's original provenance.
- **Workflow placement:** Customer Portal intake already enters Document Collection. This remains unchanged. No duplicate Fresh Lead is manufactured, and no existing Lead's historical source is rewritten. Fresh Leads and lead-only source-performance reports continue reporting actual Lead entities; this implementation does not redefine portal applications as Leads or add their counts to lead-only reports.
- Disabling blocks new QR entries. Previously issued short-lived entry tickets may finish their existing authenticated journey; historical source data remains intact. The tickets expire after two hours; the common QR itself does not expire.

### Artwork

PNG, SVG and PDF downloads use the same stored destination. Artwork is **110 × 40 mm**, with a real QR on the left, four-module quiet zone, white background and orange branding. Registration text is:

> SCAN TO APPLY  
> Ashapura Financial Services  
> Loans designed for your success.

PDF page dimensions are checked numerically. SVG uses physical millimetre dimensions. PNG includes 300 DPI metadata. Print PDF opens the PDF for printing; instructions specify Actual Size / 100%, without Fit to page. Software decoding validates the encoded destination. A physical printer/phone scan remains a rollout check.

## 2. Google Reviews module

The permission-backed **Google Reviews** sidebar entry opens six functional sections:

| Section | Implemented behaviour |
|---|---|
| Overview | CRM feedback total/average, all five rating counts, recent feedback, daily trends, public page opens and unique sessions with Google clicks |
| Feedback | Search, rating/date/campaign filters, pagination, details, internal notes, follow-up required/status and active-employee assignment |
| QR Codes | Permanent business review QR, preview, downloads and Owner disable/reactivate controls |
| Campaigns | Create/edit/enable/disable campaigns and obtain campaign links referencing the same permanent business review QR identity |
| Comment Suggestions | Create/edit/delete/enable prompts; CSV/XLSX preview, validation, duplicates, row errors and import summary |
| Settings | Business/profile names, existing company logo, colour, headings, description, thank-you message, Google destination, optional name/mobile/questions, privacy notice and consent rules |

This is a **business-wide** configuration, matching the existing database-isolated CRM. It does not introduce branch-specific QRs, branch filtering or another tenant-selection mechanism.

### Public experience

The responsive branded page accepts ratings **1–5 under identical rules**. Neutral prompts are optional and editable/removable. The customer authors and confirms the final text. Submission saves private CRM feedback, then displays the configured thank-you dialog.

The same optional Google link appears before submission and in the thank-you dialog for every rating. It never depends on sentiment. No Google review is automatically posted, and link clicks are never described as published reviews. Original comments are immutable through staff management APIs; follow-up notes are separate.

Review links are restricted to HTTPS `g.page/r/<identifier>/review` and `search.google.com/local/writereview?placeid=<identifier>` destinations. Arbitrary redirect parameters, other hosts, credentials, fragments and unsafe schemes are rejected. No fabricated Google API integration was added. See [Google's review-link guidance](https://support.google.com/business/answer/16816815?hl=en).

Owner settings default to Ashapura branding and an **empty Google destination**. The Owner must enter the genuine Business Profile review link. There is no invented production review link. The existing Company Settings logo upload is reused.

### Feedback, imports and analytics

- Records contain the scope/QR/campaign references, original rating/comment/optional contact fields, question answers, submission timestamp/status, consent and the privacy notice accepted at submission.
- Public visits store anonymous session metadata, without IP addresses or customer login identities. One feedback record per visit prevents repeated submissions; conflicting resubmission is rejected.
- If privacy rules or questions change while a form is open, submission requires a reload rather than recording answers against different questions or an unseen notice.
- Date filters and daily trends use the existing configured business timezone; timestamps remain UTC. Frontend dates use shared CRM formatters.
- Public page opens are measured rather than claiming verified physical scans. Google click statistics count sessions with a recorded click, not published reviews.
- CSV/XLSX imports accept UTF-8 CSV or XLSX, up to 1 MB and 500 rows. Columns: `prompt`, optional `language`, optional `category`. XLSX expanded size is capped at 8 MB. A unique scope/content key prevents concurrent duplicate imports; edited prompts are checked too.
- CSV/XLSX exports use active feedback filters, neutralize spreadsheet formulas and enforce a 10,000-row bound. Larger exports require narrower filters.

## 3. Authorization and security

- Existing Owner superuser behaviour remains unchanged. New `google_reviews:feedback` permission definitions offer `view`, `edit` and `export`. No Employee receives a new grant automatically.
- Owners control settings, review QR generation/lifecycle, campaigns and suggestions. Employees can view/manage/export feedback only with the corresponding explicit existing-style grants. Customer/Partner identities cannot access staff APIs.
- Staff and public queries use the server-selected database scope. No request body supplies a trusted business/tenant ID. Foreign-scope records/QRs are rejected. This MongoDB project uses database isolation; it has no SQL/forced-RLS implementation to enable or modify.
- Public endpoints use existing Redis rate limiting, with separate page-open and submission counters. Submission also requires an issued visit ticket, privacy consent where enabled, a blank honeypot and bounded validated fields.
- Public JSON and import request envelopes are bounded before parsing. Public responses expose only approved branding/settings/prompts and a random visit ticket, never CRM feedback or internal staff data.
- React renders user text as text; stored HTML is not executed. Imports are parsed as data, XLSX formulas are not executed, regex searches escape user input, and exports protect against spreadsheet formulas.
- No new feedback retention duration is invented. Feedback is not financial/KYC data and no existing retention or Bin cleanup rules were changed. Anonymous registration tickets have a two-hour TTL; permanent QR identities have none.

## 4. APIs

All paths below are under the existing `/api/v1` prefix.

| Method | Path | Purpose |
|---|---|---|
| POST / PATCH | `/common-qr/{registration|reviews}` | Get/create permanent QR / Owner toggle |
| GET | `/common-qr/{registration|reviews}/artwork?format=png|svg|pdf` | Authenticated download |
| POST | `/public/registration-qr/{uuid}` | Resolve active registration entry |
| GET / POST | `/public/reviews/{uuid}` | Public branded page data / submit genuine feedback |
| POST | `/public/reviews/{uuid}/google-click` | Track voluntary Google-link interaction |
| GET / PUT | `/google-reviews/settings` | Owner configuration |
| GET | `/google-reviews/overview` | Filtered internal analytics |
| GET | `/google-reviews/feedback` | Filtered/paginated feedback |
| PATCH | `/google-reviews/feedback/{uuid}` | Internal follow-up only |
| GET | `/google-reviews/export?format=csv|xlsx` | Authorized filtered export |
| GET | `/google-reviews/people` | Active internal follow-up assignees |
| GET / POST | `/google-reviews/campaigns` | List/create campaigns |
| PUT | `/google-reviews/campaigns/{uuid}` | Edit/enable/disable campaign |
| GET / POST | `/google-reviews/suggestions` | List/create prompts |
| PUT / DELETE | `/google-reviews/suggestions/{id}` | Edit/delete prompt |
| POST | `/google-reviews/suggestions/preview` | Bounded multipart CSV/XLSX preview |
| POST | `/google-reviews/suggestions/import` | Import validated rows with duplicate protection |

Existing registration-completion and application-start requests accept the optional `qr_entry_token`. Existing callers that omit it retain their existing behaviour.

Frontend public routes are `/register-qr/:identity` and `/review/:identity`; staff route is `/google-reviews`. Existing login/register/product/application routes are reused.

## 5. Database additions

New collections: `permanent_public_qrs`, `qr_registration_entries`, `google_review_settings`, `google_review_visits`, `google_review_feedback`, `google_review_campaigns`, `google_review_suggestions`.

The new catalog installer follows existing startup conventions. It adds only the feature's navigation/permission definitions and indexes:

- Mongo `_id` uniqueness fences permanent identities, visit/feedback identities and settings.
- Scope/date and scope/campaign/date indexes on feedback and visits.
- Scope/rating/date index on feedback.
- Unique scope/deduplication-key index on suggestions.
- Two-hour TTL index on anonymous registration tickets.

Existing applications reuse `submission_source`. QR registration provenance is additive user metadata. No historical backfill, customer migration, production index command, permission-grant migration or existing-record reconciliation was performed.

## 6. Exact changed files

### New files

| Files | Reason |
|---|---|
| `backend/app/features/public_qr/__init__.py`, `service.py`, `artwork.py` | Purpose-separated permanent identities, source tickets, print artwork |
| `backend/app/features/google_reviews/__init__.py`, `schemas.py`, `service.py`, `router.py`, `catalog.py`, `upload_limits.py` | Review domain, validated APIs, permissions/nav definitions, imports/exports, bounded bodies |
| `frontend/src/features/public_qr/CommonQR.tsx`, `registrationContext.ts`, `ui.ts` | Leads/modal QR UI, downloads, authentication-aware scan entry and temporary entry context |
| `frontend/src/features/google_reviews/GoogleReviewsPage.tsx`, `PublicReviewPage.tsx`, `types.ts`, `GoogleReviews.test.tsx` | Six staff sections, public feedback page and UI/security tests |
| `tests/api/test_common_qr_reviews.py` | Real-Mongo feature/API tests and artwork/decoder checks |
| `tests/api/test_registration_qr_onboarding.py` | Existing OTP/PIN/application/document submission composition |
| `tests/api/test_common_qr_reviews_browser.py`, `test_registration_qr_browser.py` | Disposable real API/production-bundle browser drivers |
| `scripts/common-qr-reviews-browser-check.mjs`, `registration-qr-browser-check.mjs` | Four-width review journeys and full new/existing customer QR journeys |
| `docs/AFS_COMMON_QR_AND_GOOGLE_REVIEWS_IMPLEMENTATION_REPORT.md` | Consolidated implementation/validation report |

### Modified existing files

| File | Reason |
|---|---|
| `backend/app/main.py` | Register new routers, catalog installer and bounded-body middleware |
| `backend/app/features/customer/schemas.py` | Optional validated-entry request fields |
| `backend/app/features/customer/service.py` | Validate QR context and persist registration/application provenance |
| `backend/app/features/customer/application_onboarding.py` | Reuse integrated profile handling for QR applications |
| `backend/app/features/leads/document_collection.py` | Preserve/filter/display QR provenance, including registration-only rows |
| `backend/app/features/leads/mappers.py` | Correct QR source label in existing application list projection |
| `backend/app/features/leads/service.py` | Include QR origin in the existing portal-origin insurance intake check |
| `frontend/src/app/router.tsx` | New public/staff routes with existing route guard |
| `frontend/src/components/layout/Topbar.tsx` | Leads-only QR Generate placement |
| `frontend/src/components/layout/navConfig.ts` | Existing-style Google Reviews sidebar entry |
| `frontend/src/features/customer/api.ts` | Attach valid, unexpired QR entry only to relevant existing requests |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Preserve integrated profile experience for QR origin |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Exact QR source label without fabricating an application |

## 7. Validation results

Counts below are per run and overlap; they must not be added together as unique tests.

| Check | Actual result |
|---|---|
| Broader backend registration/customer regression group | **69 passed, 1 skipped**; skipped test is the separately opt-in legacy registration browser driver |
| Dedicated feature/onboarding/print tests | **32 passed**, including six independent PNG/SVG/PDF decode checks |
| Latest consent/body/origin/profile/filter/rating regressions | **9 passed**, 23 deselected |
| Full frontend suite | **143 files / 833 tests passed** |
| Latest affected frontend group | **5 files / 42 tests passed** |
| Final review/QR UI and security tests | **16 passed**, including stored-HTML rendering and staff-note separation |
| Four-width real API/browser reviews | **Passed**: 390 / 768 / 1366 / 1920 px, five ratings each, 20 saved feedback records, same optional Google choice |
| Full registration browser | **Passed**: real mocked-provider OTP/PIN, product, draft/resume, document upload/confirmation, submission, source in Owner collection, repeat authenticated scan and separate new draft |
| TypeScript | **Passed** |
| ESLint | **0 errors; 8 existing fast-refresh warnings**; no new feature warnings |
| Ruff, changed files | **Passed** |
| Whole-backend Ruff | One existing `I001` in `backend/app/worker/worker_settings.py`; unrelated file left unchanged |
| Production build | **Passed**; existing Zod annotation and large-bundle warnings remain |
| Diff whitespace check | **Passed** |

The final browser verification additionally decodes downloaded registration/review PNG files against their stored URLs and opens those exact URLs in fresh browser contexts. Final results are recorded in the ignored validation cache.

Test coverage includes concurrent/repeated QR generation; disable/reactivate stability; forged/foreign entries; explicit Employee grants and denied settings/export; all ratings; identical Google choice; idempotent/conflicting submissions; campaign lifecycle; import preview/duplicates/errors/XLSX/oversize; follow-up notes; original-comment protection; escaped search; spreadsheet-formula safety; privacy/consent changes; request bounds/rate limiting; registration-only accounts; normal non-QR applications; profile and document handling; print dimensions and decodability.

All database integration tests used owned disposable loopback MongoDB. Browser tests used local Vite preview and local FastAPI with startup jobs disabled. SMS transport and synthetic S3 uploads were mocked. External production API/Google/S3 requests were blocked. These tests do not claim validation of live SMS delivery, production storage, actual Google posting or physical phones/printers.

### Reproduce feature validation

Use the existing backend virtual environment and cached Node 22 executable. The generator uses existing runtime libraries; no runtime dependency was added. QR decode validation used **zxing-cpp 3.0.0** installed only into the ignored `frontend/node_modules/.cache/qr-decoder` test directory.

```powershell
$env:PYTHONPATH='backend;tests/api;frontend/node_modules/.cache/qr-decoder'
$env:AFS_PARTNER_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest tests/api/test_common_qr_reviews.py tests/api/test_registration_qr_onboarding.py --asyncio-mode=auto -q

# Build frontend first; run these against the disposable fixtures only.
$env:AFS_QR_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest tests/api/test_common_qr_reviews_browser.py tests/api/test_registration_qr_browser.py --asyncio-mode=auto -q -s
```

Without the optional decoder module, the six standalone decode tests explicitly skip. The browser download-decoding check requires it. Screenshots, test logs, dummy artwork and browser result JSON files are under `frontend/node_modules/.cache/common-qr-validation/` and adjacent ignored cache logs. Dummy test artwork is not a production QR.

## 8. Setup and limits

1. Before first production QR generation, confirm the deployed `FRONTEND_BASE_URL` is the intended public HTTPS frontend origin. The stored public URL is intentionally immutable. Production generation rejects HTTP/loopback destinations; development test origins are permitted only outside production.
2. Owner → Google Reviews → Settings: configure the genuine Google review link and appropriate business/privacy text. Review QR active state and public-feedback enabled state are separate controls.
3. Use the existing Company Settings upload to configure a logo. Employee feedback access requires explicit existing-style grants; none was silently assigned.
4. Verify Actual Size printing on the chosen printer and scan the print with physical phones before distribution.
5. Lead-only Fresh Leads/source-performance reporting remains about actual Leads, as described above. Branch-specific review configuration and any SQL/RLS architecture are outside this business-wide MongoDB implementation.

No live root cause, production provider delivery, deployment readiness of external routing, or physical-device result is claimed. No production action was performed.
