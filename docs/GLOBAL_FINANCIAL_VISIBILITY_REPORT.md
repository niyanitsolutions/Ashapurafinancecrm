# Global Customer and Partner financial visibility

## Implementation plan

The initial Git working tree is clean. The prior implementation report and current
Customer projection/Loan serialization, Partner ledger/CSV paths, company-settings
singleton and Owner settings UI were inspected before editing.

1. Extend the existing financial visibility helper with independent Customer and
   Partner policies in the existing `company_settings` singleton. Use strict input,
   stable IDs, a dedicated version, atomic updates and the existing audit/session
   conventions. Missing policies default to Disbursed ON and Approved OFF.
2. Add Owner-only settings and searchable identity-option endpoints alongside
   existing Settings APIs. Preserve legacy application fields, remove their UI
   controls and reject obsolete per-application writes.
3. Apply one effective-policy evaluator to Customer projections/Loan APIs and to
   Partner ledger, historical commission and CSV responses. Filter monetary
   aliases according to the original saved calculation basis without altering
   calculations, history, ownership or staff responses.
4. Add two independent sections to existing Company Settings with searchable,
   removable multi-selections and explicit Save. Preserve selections when disabled.
   Revalidate affected active portal screens and clear stale financial payloads.
5. Validate rules, defaults, identity isolation, concurrency, unchanged financial
   records and active sessions using disposable MongoDB and production-bundle
   browser tests at 390/768/1366/1920px. Run relevant existing regressions, frontend
   tests, TypeScript, ESLint, Ruff, build and diff checks. Record actual results,
   skips, exact changed files and limitations below.

No production data/settings/configuration will be accessed or changed. No commit,
push, deployment or production service restart is authorized or performed.

## Implementation

Owner → Settings → Company Settings now contains **Financial Visibility Settings**,
with separate Customer and Partner sections. Each has global Approved/Disbursed
checkboxes and a selected-person exception checkbox. The exception opens a debounced,
searchable multi-select with removable selections, loading/error/empty states and
stable-ID persistence. Enter in the search field does not submit the settings form.
One explicit **Save financial visibility** action saves both independent sections;
**Reload saved settings** is an explicit discard/reload action. Other Company
Settings forms retain their existing behavior. The existing page does not have an
unsaved-navigation guard, so none was introduced.

Selections survive disabling and reopening the exception and can still be explicitly
removed while disabled. Selecting a Customer never selects or authorizes a Partner.
All applications of a selected Customer and all relevant ledger records of a selected
Partner use that person's independent policy.

### Storage, defaults and authorization

The existing `company_settings` singleton stores a private `financial_visibility`
object with separate `customer` and `partner` policies. Each policy contains:

- `show_approved_amount` (default false).
- `show_disbursed_amount` (default true).
- `selected_enabled` (default false).
- `selected_ids` (default empty).

`financial_visibility_version`, existing `updated_at`/`updated_by`, and an audit event
record changes. The general company-profile response does not expose these private
settings. No collection, index, dependency, production migration or backfill was added.

Owner-only APIs are GET/PUT `/company-settings/financial-visibility` and GET
`/company-settings/financial-visibility/options`. The options endpoint searches names,
mobile, public customer/Partner references and matching application references for
customers. It retrieves existing customer/Partner records without creating identities.
New selections are validated against the correct existing collection and deduplicated.
Saved IDs are retained if a person later disappears or enters Bin, so disabling an
exception or editing the other portal does not force their removal. Every exception
read independently verifies a non-deleted identity; stale IDs cannot grant access.

Writes use the existing MongoDB transaction/session architecture, a dedicated version
comparison and an audit event in the same transaction. Stale/concurrent writes return
409. Unsupported transactions have no unsafe partial-write fallback. Settings edits
do not overwrite company profile, invoice configuration or unrelated settings.

Defaults are applied without a database write when configuration is absent. Malformed
policy containers fall back to the defined defaults; invalid explicit booleans and
exception flags fail closed. Invalid selected IDs are ignored on read and rejected
on input. Duplicate legacy selections normalize without granting duplicate access.
An Owner can explicitly repair malformed legacy settings through the normal Save.

Historical application visibility fields remain stored and unchanged but no longer
participate in access decisions. The per-application controls were removed from the
staff details screen. The old Owner GET reports the effective global Customer policy;
its authorized Owner amount fields remain available. Its old PUT returns 409 directing clients to Company Settings and cannot override
the global policy. Existing application/model records were not deleted or migrated.

### Effective rules

For the authenticated person's own portal:

| Global Approved | Global Disbursed | Exception enabled and person selected | Effective amounts |
|---|---|---|---|
| OFF | OFF | No | Neither |
| OFF | ON | No | Disbursed only |
| ON | OFF | No | Approved only |
| ON | ON | No | Both |
| Either | Either | Yes | Both |

Disabled exceptions never grant access even if IDs remain saved. Existing application,
Case, Partner attribution, role and ownership checks run before financial serialization.
IDs supplied by the browser are not used as proof of identity. The public authenticated
`/portal-financial-visibility` endpoint returns only that actor's two effective flags;
it never returns other people, selections or Owner settings.

### Customer and Partner enforcement

Customer dashboard, application list/detail and existing Loan Management/offer
responses use the centralized policy. Hidden values are omitted from JSON, including
nested offered/approved/disbursed fields. Status, stage, progress, dates, documents,
timelines and existing offer actions remain available. Existing Loan Management
visibility gates remain; Daily-only cases are not newly made accessible.

Partner ledger and legacy commission-list responses and CSV statements filter the
approved snapshot, eligible disbursed amount and saved calculation-base aliases.
The original `amount_basis` determines whether a posting's calculation amount is
visible. An ambiguous legacy base is withheld unless both amounts are permitted.
Hidden CSV cells are blank rather than zero. Existing readable names, public
application references, rule names, basis, rates, dates, commission earnings, status,
decisions and payments remain. Commission totals/approved commission balances are
commission information, not the application's Approved Amount, and remain unchanged.
Existing uploaded documents and free-text correspondence are not rewritten or
redacted. These controls cover the official structured loan amounts and their
financial-base aliases; independently authorized earnings/rates remain available.

Partner referral DTOs contain no approved/disbursed application amounts; Partner
dashboard financial summaries contain commission earnings/balances. Those existing
safe projections retain their authorized information. No additional loan amounts
were added to those routes. Internal staff/Owner ledger responses remain unfiltered.

### Active sessions and caches

Portal shells revalidate their own effective flags every second and on focus.
Financial components gate already-loaded values with those live flags. A policy
change also triggers existing affected-view refresh hooks. Failed/invalid policy
reads hide amounts; background tabs hide them until focus revalidation succeeds.
Checks have a 2.5-second request timeout. The lightweight endpoint and financial
responses use `no-store`, and affected browser financial reads bypass HTTP caches.

Revocation is enforced on new API/CSV requests immediately after the settings commit.
An open foreground screen updates on its next policy check (normally within one
second), not through an instantaneous server-push channel. Data already viewed,
copied or downloaded cannot be retroactively erased. No permanent browser cache of
the policy or selected IDs is introduced. Earnings/rates remain authorized commission
information; the feature controls the explicit loan amounts and their base aliases.

Ledger background revalidation preserves expanded calculation details for the same
page instead of unmounting them while loading. Pagination changes retain their loading
behavior. This is needed for an open calculation view to update after access changes.

## Isolated test data and scenarios

`test_global_financial_visibility.py` creates **Global Partner A–D** through existing
approved Partner/KYC APIs and **Global Customer A–D**, each with two supported product
applications. It uses actual Partner draft/upload/final submission, Employee PAN
verification, Daily disbursement and one full Loan Management offer/verification/
approval/disbursement pipeline. There are four Customer identities, eight applications
and eight commission ledgers. Existing IDs are reused for each customer's second
application. No final stage, financial amount or commission is forced directly in the
database. Only old visibility metadata is seeded to prove it cannot override policy.

| Customer | Approved INR, products 1 / 2 | Disbursed INR, products 1 / 2 | Referring Partner |
|---|---|---|---|
| A | 210,000 / 220,000 | 198,000 / 203,000 | A |
| B | 260,000 / 270,000 | 238,000 / 243,000 | B |
| C | 310,000 / 320,000 | 278,000 / 283,000 | C |
| D | 360,000 / 370,000 | 318,000 / 323,000 | D |

Product 1 uses the stored disbursed-amount rule and product 2 the stored approved-amount
rule; Partner rates vary from 1% to 4%. Both products create independent saved ledger
postings. The tests compare complete Application, Case, Daily Follow-up and commission
documents before/after policy operations; visibility does not modify them.

Executed checks cover defaults, all four global combinations, A then A+B then B
selections, removal, disable/re-enable retention, both global amounts OFF with an
exception, cross-portal independence, all applications per Customer, multiple ledger
records per Partner, nested Loan/offer responses, historical lists, CSV bases, exact
saved amounts, stale/concurrent writes, unauthorized Owner API calls, foreign record
access and obsolete per-application writes. Another real-Mongo test checks malformed
legacy configuration repair, audit version and database-per-company isolation.
Thirty-two focused truth-table cases cover every global/exception/selection combination
for each independent portal. Two more cases verify missing/deleted IDs never grant
exceptions. The real-Mongo repair test also verifies saved unavailable IDs survive
disable/re-enable without granting rights or blocking independent Partner edits.
The API journey performs actual logout and fresh PIN login to verify persistence.
Synthetic storage and SMS are test doubles; no real
cloud-object or physical SMS delivery is claimed.

## Validation results

| Check | Result |
|---|---|
| New global policy suite | 37 passed: 2 real-Mongo journeys, 1 malformed/default case, 32 truth-table cases and 2 missing/deleted-ID cases |
| Complete per-portal visibility truth tables | 32 passed; included in the 37 above |
| Existing Customer/dashboard/document/Loan/Partner/finance/PIN regressions | 163 passed; 1 setup interruption; exact interrupted case rerun passed (164 distinct cases validated) |
| Existing Company Settings and legacy Partner management regressions | 41 passed |
| Frontend Settings/Customer/Partner/authentication/Loan tests | 289 passed in 49 files |
| Focused multi-select, error-state and live-revocation UI tests | 4 passed |
| TypeScript | Passed after the final frontend adjustment |
| ESLint | No errors; 8 existing Fast Refresh warnings |
| Ruff on affected backend/API tests | Passed |
| Production build | Passed after the final frontend adjustment |
| Four-width production-bundle browser suite | 1 passed; all four viewport journeys completed |
| `git diff --check` | Passed |

Prior-task baseline evidence is recorded in
`PARTNER_EMPLOYEE_CUSTOMER_SYNC_AND_COMMISSION_VISIBILITY_REPORT.md`; this task's
fresh regression runs are against the changed implementation, not a separately
re-run checkout of HEAD. Skipped tests are not counted as passes.

The final backend coverage is **242 distinct test cases** (164 + 41 + 37), with
no skipped cases in these commands. The 13-test initial portal smoke run and
32-case standalone truth-table run are subsets and are not added again. The broad
command retained one setup error when MongoDB cancelled an index operation during
an observed environment pause; its exact test,
`test_partner_commission_scope.py::test_owner_correction_preserves_paid_partner_history`,
passed on a fresh disposable replica. An earlier API-fixture setup also encountered
an expired test token after that pause. Fresh full policy runs passed. No token
lifetimes, assertions, permissions or production configuration were changed to
obtain these results. These initial interruptions are not reported as passes.

| Browser width | Customer global combinations | Partner global combinations | Selection/save/reload/removal | Open-session revocation | Layout result |
|---|---:|---:|---|---|---|
| 390px | 16 | 4 | Passed | Passed | New sections and portal pages fit; existing Logo-row overflow retained |
| 768px | 16 | 4 | Passed | Passed | Passed |
| 1366px | 16 | 4 | Passed | Passed | Passed |
| 1920px | 16 | 4 | Passed | Passed | Passed |

Each width tests four Customer identities × four global combinations with actual
PIN login and dashboard/list/details/timeline navigation. Partner calculations are
opened for all four independent Partner combinations. The exception journey tests
two customer selections, independent Partner selections, removal, disable/re-enable
retention, and already-open Customer and Partner views. The fixture restores defaults
through explicit Owner UI actions between viewport journeys; it does not reset
production settings. Test-only rate counters are isolated per viewport, not production
limits. Snapshot totals, rates, identity isolation and hidden CSV/JSON aliases are
additionally checked by the real API suite.

Screenshots and structured results are local ignored artifacts in
`frontend/node_modules/.cache/global-financial-visibility/browser/`. Validation logs
are archived in the sibling `validation/` directory. The report and source/tests are
the reviewable tracked changes. Physical SMS/cloud storage and production deployment
remain unverified; the fixture uses synthetic transports and its own loopback replica.
The existing deprecated configuration/AnyIO/mongomock warnings, 8 Fast Refresh ESLint
warnings, Vite dependency annotations and large-bundle warning remain unsuppressed.

Backend runs use `PYTHONPATH=backend;tests/api` and `--asyncio-mode=auto`.
`AFS_PARTNER_MONGO_CHECK=1` opts into fixture-owned MongoDB. The existing
`AFS_SYNC_BROWSER_CHECK=1` gate runs the production-bundle browser harness. Frontend
validation uses existing local Node 22, Vitest, `tsc -b --noEmit`, ESLint and Vite.

### Responsive limitation retained under the strict scope

At 390px, the existing **Company Logo file/upload row** extends the overall Company
Settings page to 423px. The HEAD source and current diff confirm that row was not
changed by this task. Your instruction forbids fixing unrelated Settings sections,
so it is preserved and documented. The browser test identifies only that existing
Upload button as the exception and separately checks every new financial-settings
descendant fits the viewport. It does not claim the complete pre-existing Company
Settings page is overflow-free. Portal pages retain their full page-level checks.

## Exact changed files

| File | Reason |
|---|---|
| `backend/app/features/customer/financial_visibility.py` | Reuse helper for central policy, Owner save/search, defaults, actor-effective flags and basis-aware filtering |
| `backend/app/features/customer/portal_projection.py` | Resolve Customer amounts through the central policy |
| `backend/app/features/customer/router.py` | Own effective-policy endpoint and no-store financial responses |
| `backend/app/features/system_settings/router.py` | Owner-only policy/options routes on existing Settings APIs |
| `backend/app/features/system_settings/models.py` | Preserve private policy fields in the existing model while tolerating legacy malformed values |
| `backend/app/features/referral_partner_management/finance_router.py` | Filter only Partner ledger/CSV responses, preserve Owner output |
| `backend/app/features/referral_partner_management/router.py` | Filter legacy Partner commission DTOs before response |
| `backend/app/features/referral_partner_management/schemas.py` | Optional hidden historical base in response contract |
| `frontend/src/features/system_settings/components/FinancialVisibilitySettings.tsx` | Two Owner Settings sections and searchable multi-selections |
| `frontend/src/features/system_settings/components/FinancialVisibilitySettings.test.tsx` | Explicit save, selections, disabled retention and errors |
| `frontend/src/features/system_settings/pages/CompanySettingsPage.tsx` | Mount the new section without changing existing settings forms |
| `frontend/src/features/customer/financialPolicyContext.ts` | Shared effective-flag context, separate from component exports |
| `frontend/src/features/customer/components/PortalFinancialVisibility.tsx` | Live fail-closed actor policy revalidation |
| `frontend/src/features/customer/components/PortalFinancialVisibility.test.tsx` | Cached amount revocation and failed-check hiding |
| `frontend/src/features/customer/components/CustomerPortalLayout.tsx` | Scope live policy to Customer portal |
| `frontend/src/features/customer/components/PortalFinancialAmounts.tsx` | Hide cached amounts when live flags revoke them |
| `frontend/src/features/customer/pages/LoanOffersPage.tsx` | Gate existing offers and confirmation values with live policy |
| `frontend/src/features/customer/pages/PortalHomePage.tsx` | Gate existing offer banner and refresh dashboard on policy change |
| `frontend/src/features/customer/pages/StaffApplicationDetailsPage.tsx` | Remove obsolete per-application controls |
| `frontend/src/features/customer/usePortalRefresh.ts` | Reuse affected-view refresh on policy-change event |
| `frontend/src/features/customer/api.ts` | Bypass financial HTTP caches |
| `frontend/src/features/loan_management/api.ts` | Bypass Customer Loan/offer HTTP caches |
| `frontend/src/features/referral_partner_management/api.ts` | Optional filtered legacy base type |
| `frontend/src/features/referral_partner_management/financeApi.ts` | Optional disbursed posting value and no-store ledger reads |
| `frontend/src/features/referral_partner_management/components/ReferralPartnerPortalLayout.tsx` | Scope live policy to Partner portal |
| `frontend/src/features/referral_partner_management/components/CommissionCalculationDetails.tsx` | Gate explicit values and formula bases without zero fallbacks |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | Preserve open calculations during same-page revalidation |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.test.tsx` | Open calculation revalidation regression |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerCommissionHistoryPage.tsx` | Omitted base handling, live gate and revalidation |
| `frontend/src/features/referral_partner_management/pages/CommissionLedgerPage.tsx` | Null-safe shared response type; authorized Owner values unchanged |
| `tests/api/test_global_financial_visibility.py` | Four-person real workflows, immutable records, matrix and security tests |
| `tests/api/test_portal_sync_visibility.py` | Existing sync assertions now use replacement global controls/defaults |
| `tests/api/test_portal_sync_browser.py` | Reuse owned browser/replica harness with four-person global fixture |
| `scripts/portal-sync-ui-check.mjs` | Global/exception Settings UI, open-session revocation and responsive browser checks |
| This report | Plan, implementation, exact scope and validation evidence |

No authentication, role, permission-grant, commission-engine, repayment, onboarding,
document-workflow or processing-transition file was changed. No production record or
setting was read or modified. No commit, push, deployment or production restart was
performed. Existing unrelated reports and generated artifacts are preserved.
