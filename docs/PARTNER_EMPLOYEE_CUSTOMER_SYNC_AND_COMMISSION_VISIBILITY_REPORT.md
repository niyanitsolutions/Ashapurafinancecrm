# Partner, Employee and Customer synchronization and financial visibility

Implementation date: 16 December 2026. Development workspace only. No commit,
push, deployment, production service restart, migration or production data change.

## Findings confirmed in code

- The Application, its existing `application_workflows` Case and its canonical
  `daily_follow_ups` row are separate existing records. Daily Follow-up is a working
  record, not a second loan workflow. Customer dashboard/list/detail reads did not
  consistently include both sources. The list omitted Case context, and the
  dashboard ignored saved Daily Follow-up outcomes. Partner referrals had their
  own partial status projection. This allowed the same application to show stale
  New Customer/approval/disbursement information between portals.
- Customer document summaries counted optional/hidden requirements and did not
  consistently account for current rejected versions, two-sided documents or
  mid-processing requests. Some screens loaded the current product schema rather
  than the application's actual frozen schema.
- Commission posting snapshots already contain immutable calculation values and
  reference IDs. The existing normal ledger presentation and statement exposed
  technical references rather than resolving related display names.
- There were no independent per-application Customer financial visibility flags.
  Customer Loan Management detail and bank-offer endpoints also expose financial
  amounts, so hiding a dashboard label alone would not enforce this requirement.

These are code-level findings verified with isolated tests. No production records
were read; the cause or state of a particular live customer is unverified.

## Implementation

### Shared read projection

The new `customer/portal_projection.py` reads existing records only. Customer
dashboard, application list/detail and Partner referrals use its status view.
Actual terminal Case outcomes take precedence. Saved Daily Follow-up state is
used for its existing intake/final-outcome context, without changing a Case's
workflow, assignment or transition history. Business-date Follow-up Pending/Next
Follow-up behavior uses the existing helper. Custom Follow-up options use their
saved option identity and label; labels do not trigger loan approval/disbursement.

Submitted progress derives from the existing workflow catalog; disbursement is
100%. Draft form completion keeps its existing calculation. The Customer timeline
uses real application/Case/Daily history and timestamps, without inventing completed
verification or approval stages for Daily-only processing. Status, stage, dates
and history remain available when both monetary fields are hidden.

Affected views refresh on focus and every 30 seconds while visible, using the
existing portal convention. Draft editing and document uploads are protected from
background form reloads. Application-specific schema queries refresh independently
of the existing cached product catalog. No shared cache architecture was replaced.

### Documents

The dashboard counts visible, mandatory, currently outstanding requirements.
Optional documents remain visible without creating mandatory warnings. Rejected
current uploads remain actionable; a replacement and verification clear the old
warning while preserving document history. Front/back requirements need both
accepted sides. Existing Not Available behavior remains intact.

The effective checklist adds actual requested document types and marks explicitly
requested optional types required in the read response only. It does not write
Product Schema definitions or change upload/verification gates. Named additional
documents retain the existing dedicated case-document upload page and are counted
and linked from the dashboard. Hidden types retain existing upload restrictions.

### Readable commissions

Display resolution uses the existing application, customer, Partner, product and
the snapshot's original rule reference. The normal ledger shows `AFS-APP-*`, names,
rule/version, basis, original amounts/rate/result/time, and readable commission and
payment status. Missing related records show explicit unavailable text. The
explanation identifies the recorded result after existing rule limits rather than
recalculating capped/tranche earnings in the browser.

CSV statements use readable references, labels and IST dates and escape spreadsheet
formula prefixes. Legacy statement rows use stored historical base/rate/commission
values and identify missing basis instead of guessing. Historical paid status is
preserved. Technical references remain in authorized backend data for audit and
action payloads; they are not normal snapshot/CSV labels. Existing historical
settlement controls, approval, hold, adjustments, payment and payout behavior remain.

No calculation, eligibility, attribution, approval or payout code was changed.
Display reads do not update a commission record or select a replacement rule.

### Independent Customer financial visibility

Two booleans are added to the existing Application model:

- `show_approved_amount_to_customer`
- `show_disbursed_amount_to_customer`

Both default OFF for new/legacy missing values. Only actual boolean `true` enables
visibility; malformed historical strings/numbers fail closed. Explicit valid
booleans are preserved. No backfill, index or collection is required.

Owner controls appear on existing staff application details, with an explicit Save.
The new GET/PUT preference endpoint hard-checks Owner on the backend. PUT accepts
strict booleans plus the observed application version, uses the existing MongoDB
session adapter and a transaction, compares versions, and records an audit event.
A stale save returns 409 rather than overwriting a newer setting.

Customer dashboard/list/detail serialization omits hidden monetary keys entirely.
Existing Customer Loan Management list/detail, bank offers and offer-action detail
responses also remove hidden approved/offered/disbursed fields, including nested
fields. Those endpoints retain their existing ownership and Loan Management access
gates; Daily-only cases do not become newly accessible. Loan workflow status codes
are preserved. Customer financial responses are not a client-only mask.

The controls affect the two official financial values, not the customer's requested
loan amount, existing uploaded document contents or arbitrary correspondence.
Employee and Partner authorized financial views retain their existing access.

## Disposable test journey

The new integration fixture creates three approved Partners and nine customers
through supported Partner creation/KYC/referral and final-submission APIs. It
uploads synthetic PAN documents, verifies them through the Employee API and checks
that all nine applications reach Document Collection. The normal loan pipeline
uses actual offers, offer selection/confirmation, document verification, RV/OV,
e-sign/NACH/KYC, final evaluation and disbursement actions. No business-stage or
financial-state database shortcuts are used. Catalog/employee fixture seeding uses
the project's existing test helpers.

| Partner/customer | Product | Actual tested result | Approved INR | Disbursed INR | Commission INR |
|---|---|---|---:|---:|---:|
| P1-C1 | Personal Loan | Daily Disbursed | 200,000 | 198,000 | 1,980 at 1% disbursed |
| P1-C2 | Business Loan | Full loan pipeline Disbursed | 300,000 | 275,000 | 6,000 at 2% approved |
| P1-C3 | Personal Loan | Document Collection | — | — | None |
| P2-C1 | Personal Loan | Daily Disbursed | 500,000 | 480,000 | 9,600 at 2% disbursed |
| P2-C2 | Business Loan | Approved, awaiting disbursement | 350,000 | — | None |
| P2-C3 | Personal Loan | Document Collection | — | — | None |
| P3-C1 | Personal Loan | Rejected through loan workflow | — | — | None |
| P3-C2 | Business Loan | Follow-up Pending | — | — | None |
| P3-C3 | Personal Loan | Additional Documents | 600,000 | — | None |

Synthetic names are `Sync Partner P1`–`P3` and `Sync P1-C1`–`Sync P3-C3`.
Customer mobile numbers use the disposable `970003{index}501` range. Actual
Customer IDs and AFS application references use existing generators. No test
credentials or live identifiers are included in this report.

All four visibility combinations are exercised on P1-C1, P1-C2 and P2-C1:

| Approved flag | Disbursed flag | Customer API/UI result |
|---|---|---|
| ON | ON | Both actual amounts |
| ON | OFF | Approved amount only |
| OFF | ON | Disbursed amount only |
| OFF | OFF | Neither amount; status/stage/date/history remain |

Tests cover actual PIN login, dashboard/list/detail, original Loan Management gates,
nested financial payloads, bank offers, saved versions, non-Owner denial and foreign
Customer/Partner access denial. They compare complete stored commission documents
before and after the visibility/read operations, and keep the application count at
nine. Historical missing-customer/missing-rule display uses explicit fallbacks
while preserving the original posting amount and database snapshots.

Document checks exercise rejection → replacement upload → verification, named
additional request → upload → rejection → verification, explicitly requested
optional/ad-hoc types, and unchanged frozen Product Schema. A focused model test
covers missing/malformed flag defaults and partial/completed front/back documents.
Existing direct-source regressions verify that direct customers never consult
Partner rules or generate Partner commission.

## Validation results

| Check | Result |
|---|---|
| New real-Mongo synchronization/visibility suite | 2 passed, including the nine-customer journey and safe legacy/front-back unit case |
| Customer dashboard/redesign/documents regression | 66 passed |
| Workflow/Loan/Partner/finance/PIN/security regression | 150 passed, 17 gated tests skipped; no failures |
| Customer offer API contract regression | 6 passed, 25 unrelated tests deselected |
| Customer + Partner frontend | 191 passed |
| Authentication + Loan Management frontend | 73 passed |
| New production-bundle browser journey | 1 passed; all four viewport journeys completed |
| TypeScript (`tsc -b --noEmit`) | Passed |
| Frontend ESLint | No errors; 8 existing Fast Refresh warnings |
| Ruff on affected backend sources and new API tests | Passed |
| Vite production build | Passed |
| `git diff --check` | Passed |

| Browser width | Visibility combinations | Owner save/reload | Customer surfaces | Partner readable snapshot | Page errors/overflow |
|---|---:|---|---|---|---|
| 390px | 12 | Passed | Passed | Passed | None |
| 768px | 12 | Passed | Passed | Passed | None |
| 1366px | 12 | Passed | Passed | Passed | None |
| 1920px | 12 | Passed | Passed | Passed | None |

Each width tests three applications × four combinations, through real login and
the production frontend bundle. Customer dashboard, applications list, details
and full timeline are opened for every combination. Owner saves are reopened and
Customer sessions start afresh. Backend tests inspect hidden JSON keys, not only
visible text. Screenshots were also inspected at mobile width. Internal timeline
scrolling remains available, with no page-level horizontal overflow.

Browser evidence: `frontend/node_modules/.cache/portal-sync-visibility/browser/`.
The four `*-result.json` files and 52 screenshots are local ignored artifacts.
Password/PIN test-rate counters are isolated between independent viewport journeys
inside the disposable fixture only; production authentication/limits are unchanged.

The broad backend run covered `test_workflow.py`,
`test_loan_management_redesign.py`, `test_loan_management_visibility.py`,
`test_partner_finance.py`, `test_partner_commission_scope.py`,
`test_partner_daily_commission_workflow.py`, `test_partner_referrals.py`,
`test_partner_link_management.py`, `test_partner_shared_workflow.py`,
`test_customer_pin_registration.py`,
`test_assisted_pin_registration_regression.py`, `test_partner_portal_security.py`
and `test_partner_portal_access.py`.

The 17 skips are 16 standalone registration variants requiring
`AFS_PIN_TEST_MONGO_URI` and one separately opt-in pre-existing PIN browser journey.
No external MongoDB URI was used. The existing assisted-registration wrapper runs
the unchanged PIN/OTP, expiry, retry, rollback, single-use and concurrency contracts
against its test-owned replica; those executed successfully. The new four-width
browser suite also exercises real Customer PIN login. Skipped standalone/browser
variants are not counted as passes. This task did not change authentication code.

Final logs are local ignored artifacts under
`frontend/node_modules/.cache/portal-sync-visibility/validation/`.
The customer/Partner frontend run has 191 passes in 32 files; authentication/Loan
Management adds 73 passes in 12 files (264 total). The new API suite has 2 passes;
Customer dashboard/redesign/documents has 66. The six focused offer-contract checks
are a subset of the broad run, not six additional unique tests.

Reproduction uses `PYTHONPATH=backend;tests/api`, pytest `--asyncio-mode=auto`,
`AFS_PARTNER_MONGO_CHECK=1` for disposable-replica suites, and
`AFS_SYNC_BROWSER_CHECK=1` for `tests/api/test_portal_sync_browser.py`. The browser
requires the locally built frontend bundle and the existing Chrome/Playwright setup.
Frontend commands use the existing local Node 22 executable. No new dependency is
introduced.

Warnings are pre-existing: pytest-asyncio fixture-loop configuration, AnyIO's pytest
deprecation, mongomock datetime behavior where applicable, the 8 Fast Refresh lint
warnings, Vite dependency annotation warnings and the existing bundle-size warning.
They were not suppressed or repaired by unrelated refactoring. No new lint warning
remains. Physical SMS/cloud storage and live production state are outside this
isolated validation; there is no claim that live deployment has been verified.

## Exact changed files

Paths below are relative to the repository root.

| File | Reason |
|---|---|
| `backend/app/features/customer/models.py` | Two fail-closed preference booleans |
| `backend/app/features/customer/schemas.py` | Public projection fields, amount omission, document/request summary |
| `backend/app/features/customer/router.py` | Apply Customer read projection, effective checklist and Owner preference endpoints |
| `backend/app/features/customer/service.py` | Accurate dashboard documents and real timeline/Daily projection |
| `backend/app/features/customer/portal_projection.py` | Shared read-only canonical status/financial/document projection |
| `backend/app/features/customer/financial_visibility.py` | Owner transaction/audit and Customer financial serialization boundary |
| `backend/app/features/loan_management/router.py` | Enforce flags on existing Customer-only financial endpoints |
| `backend/app/features/loan_management/schemas.py` | Describe the optional Customer offer amount in the API contract |
| `backend/app/features/referral_partner_management/portal_router.py` | Shared referral status read projection |
| `backend/app/features/referral_partner_management/finance.py` | Readable historical reference/status resolution only |
| `backend/app/features/referral_partner_management/finance_router.py` | Readable, formula-safe saved-value statements |
| `frontend/src/features/customer/api.ts` | Types for public projection and effective documents |
| `frontend/src/features/customer/usePortalRefresh.ts` | Affected-view focus/visible polling helper |
| `frontend/src/features/customer/useProductSchema.ts` | Fresh application-specific schema reads |
| `frontend/src/features/customer/timelineSummary.ts` | Actual backend timeline and disbursed summary |
| `frontend/src/features/customer/components/CustomerFinancialVisibility.tsx` | Existing Owner details control |
| `frontend/src/features/customer/components/PortalFinancialAmounts.tsx` | Render only permitted returned values/date |
| `frontend/src/features/customer/components/PortalApplicationCard.tsx` | Accurate status/progress and permitted amounts |
| `frontend/src/features/customer/components/PortalOverview.tsx` | Refresh affected recent applications |
| `frontend/src/features/customer/pages/ApplicationListPage.tsx` | Fresh application listing |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Frozen/effective schema, actual stage, permitted amounts, submitted refresh |
| `frontend/src/features/customer/pages/ApplicationTimelinePage.tsx` | Fresh existing timeline |
| `frontend/src/features/customer/pages/DocumentsPage.tsx` | Effective application checklist and safe refresh |
| `frontend/src/features/customer/pages/LoanOffersPage.tsx` | Omit hidden offer amounts, keep actions/status |
| `frontend/src/features/customer/pages/PortalHomePage.tsx` | Accurate alerts, additional-document link, permitted values, fresh summary |
| `frontend/src/features/customer/pages/StaffApplicationDetailsPage.tsx` | Mount preference controls for Owner only |
| `frontend/src/features/loan_management/api.ts` | Customer offer amount may be omitted |
| `frontend/src/features/referral_partner_management/financeApi.ts` | Readable snapshot display metadata types |
| `frontend/src/features/referral_partner_management/components/CommissionCalculationDetails.tsx` | Saved-value readable snapshot |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | Names/reference/status labels and refresh, original actions preserved |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Refresh saved referral status |
| `frontend/src/features/customer/components/CustomerFinancialVisibility.test.tsx` | Owner payload and four independent display combinations |
| `frontend/src/features/customer/pages/DocumentActionAlerts.test.tsx` | Optional/rejected optional warning regression |
| `frontend/src/features/customer/pages/DocumentsPage.test.tsx` | Mock actual application-specific schema API |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.test.tsx` | Assert readable labels, retain existing payment/action assertions |
| `tests/api/test_portal_sync_visibility.py` | Nine-customer real Mongo/API, privacy, document and immutable history checks |
| `tests/api/test_portal_sync_browser.py` | Owned loopback API + production-bundle browser harness |
| `scripts/portal-sync-ui-check.mjs` | Owner save/reload, actual Customer login/surfaces, readable Partner snapshot at four widths |
| `scripts/partner-portal-ui-check.mjs` | Existing browser selectors match new readable snapshot labels |
| This report | Consolidated implementation and validation evidence |

## Boundaries

All real MongoDB tests start a fixture-owned local replica set with a temporary
database path and clean it up. SMS and object storage are synthetic test doubles.
Browser API traffic is proxied only to the fixture-owned loopback API; unrelated
external requests are blocked. This verifies production-bundle browser behavior,
not live production, physical SMS delivery or real cloud-object delivery.

Visibility writes require the existing transaction-capable MongoDB architecture;
there is no unsafe standalone partial-write fallback. No production backfill is
performed. No employee permission, role mapping, registration/PIN/OTP workflow,
commission calculation or unrelated CRM module was changed.
