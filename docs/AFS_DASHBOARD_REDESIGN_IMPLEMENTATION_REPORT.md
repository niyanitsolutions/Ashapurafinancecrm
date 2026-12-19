# Dashboard redesign: implementation and verification

Status: implemented and locally validated; changes remain uncommitted and undeployed. No deployment, production reads, data changes,
migrations, commits or pushes are authorized or performed by this work.

## Source and navigation audit (before implementation)

| Existing element | Source of truth and unit | Existing destination / limitations |
| --- | --- | --- |
| Total Leads / Assigned Leads | Non-deleted leads; canonical ownership and transfer placement; lead creation date | `/leads`, `/leads/assigned`; destination filter support must be verified before forwarding dashboard context |
| Converted Customers | Distinct customer identities on submitted applications; submission date | No existing filtered customer-conversion destination; do not label applications as customers |
| Disbursed Amount | Actual disbursement records and dates, separately from approved/offered amounts | `/loan-management/disbursements`; legacy widget falls back to offered amount, which is unsuitable for a new actual-payment KPI |
| Policies Issued | Insurance cases with policy-issued status/date | `/insurance-management/policy-issued` |
| Lead overview / sources | Leads, source catalog, creation date, canonical ownership | `/leads`; never add customer and application counts to lead totals |
| Loan / Insurance pipeline | Existing case statuses; cases, not applications or customers | Actual case-list child routes; legacy chart reads a status property not guaranteed by its item shape |
| Revenue trend | Existing widget combines financial concepts | Replace ambiguous revenue terminology with separately defined disbursements/invoices/commission |
| Recent activities | Authorized resource activity, safe allowlisted references | Record detail routes only after resource permission and ownership scoping |
| Daily summary | Existing Daily list predicates, workflow and customer grouping | `/daily-operations/follow-ups`; existing panel is all time and ignores global period |
| Operational monitor | Existing Leads / Daily / transfer predicates | Existing separate endpoint mixes period cohorts and current-stock counts |
| Partner metrics | Existing referral attribution and validated commission ledger reporting | Owner-only partner reports; existing panel is all time and performs per-ledger/case reads |
| Invoices (new) | Non-deleted, non-archived invoices, invoice date and actual stored status | `/invoices`; list does not consume dashboard query parameters. No invented date/employee/status deep links |
| Employee performance (new) | Canonical customer ownership plus current operational transfer exceptions | Dashboard reporting only; do not infer permission or change assignment |

### Confirmed semantic limitations

- Daily Follow-up has no canonical Completed status. Do not manufacture completed
  counts, completion ratios or pending-versus-completed charts from unrelated states.
- Application persistence uses draft/submitted; approvals and disbursements belong
  to the case workflow. Show explicit units and date bases.
- Invoice storage has payment status but no payment ledger or partial payment
  amount. Exact outstanding/received amounts cannot be inferred for partially paid
  invoices. Status totals are not actual payment-period cash receipts.
- No production cause, production index suitability or production performance is
  established by local source inspection or disposable data tests.

## Change plan

1. Dashboard filter primitives/context: complete IST date presets and employee
   selection; validate custom ranges and employee access independently on the server.
2. Dashboard-only read reporting endpoint: reuse existing scoped read predicates;
   database facets and bounded result sets; no writes, reconciliation or index hooks.
3. Dashboard page/components/API: coherent global filters, explicit definitions,
   permission-scoped sections, accessible responsive charts and honest drill-downs.
4. Shared header date labels only if necessary to keep the existing dashboard
   filter control compatible with the expanded date range union.
5. Dashboard-specific backend/frontend/real-database/browser tests and report.

## Implementation

### Dashboard sections and visual choices

The dashboard now uses an orange/white analytics layout with a compact global date
and employee toolbar, metric cards with explicit units, attention items, lead-stage
bars, status donuts, adaptive time-series lines, employee performance, disbursement
charts, Partner/KYC/referral reporting, commission/payout reporting, invoices and a
recent-activity timeline. Definitions remain available on each card. Empty,
unavailable, loading and error states are distinct.

The employee table scrolls inside its container on narrower screens. Charts expose
text values, keyboard-selectable time points and tooltips. Clicking a time point
sets the shared custom date range. Employee-name buttons select that employee in
the dashboard. Employee charts explicitly describe the current table page rather
than claiming that a paginated subset is the whole organization.

### Metrics, units and date bases

| Family | Definition / source | Business date |
| --- | --- | --- |
| Total leads | Non-deleted leads; existing canonical ownership, own unassigned drafts and transfer placement | Lead creation |
| Fresh leads | Existing Fresh-tab assignment-presence predicate intersected with dashboard scope | Lead creation |
| Assigned leads | Existing Assigned-tab predicate, excluding rejected leads | Lead creation |
| Assigned-stage/rejected leads | Persisted stage in the permitted lead cohort | Lead creation |
| Document Collection | Existing application/lead/account intake pipeline grouped by its exact customer-group key | Intake record creation, before grouping |
| Applications created / draft | Independent application records; draft is current stored state | Application creation |
| Submitted applications | Current submitted applications, not unique customers | Submission timestamp |
| Daily Follow-up | Existing normal workflow and customer grouping; standalone rows remain separate | Daily record date |
| Pending / next follow-up | Existing current status labels, within the same Daily population | Daily record date |
| Overdue / today / upcoming | Existing open statuses and due-date rules; selected period still applies to Daily record date | Record date, then due date relative to today IST |
| Re-eligible / rejected | Existing Daily workflow predicates and customer grouping | Record date |
| Daily disbursements | Existing financial eligibility predicate; actual saved amount, never approved amount | Disbursement date |
| Top-up | Existing reached-eligibility predicate; remains a separate Daily population | Record date |
| Transferred / pending actions | Existing active-transfer and participant rules; acceptance still uses Save | Transfer creation timestamp |
| Loan stages | Existing Loan Management gate and allowed current stages | Case creation |
| Disbursed cases / amount / average | Current disbursed loan cases and actual numeric amount; no offered-amount fallback | Recorded case disbursement date |
| Policies issued | Permitted current policy-issued cases | Recorded policy issue date |
| Partner network / KYC | Registration cohort, current account and KYC states | Partner registration |
| Referral applications | Canonical attributed applications; existing referral/case classification, no legacy-lead addition | Application creation |
| Partner confirmed disbursements | Positive confirmed events passing existing provenance rules, including missing-rule cases without ledgers; unique cases for counts | Event confirmation timestamp |
| Commission activity | Stored earning postings plus authorized adjustment deltas; no rule recalculation | Posting calculated_at; decision created_at; legacy ledger created_at |
| Partner payments | Confirmed embedded payment records; legacy paid rows without dates make bounded-period totals unavailable | Payment date |
| Commission balances | Current earned/approved/paid/held balance projections of whole validated ledgers with an earning in the selected period; NOT period cash flow | Ledger earning-cohort selection |
| Commission exceptions | Existing open rule/attribution exception records, no reconciliation | Exception creation |
| Invoice counts/status/value | Existing non-deleted/non-archived invoice scope; canonical decimal strings | Invoice date |
| Invoice overdue | Issued/partially-paid status and due date before today | Invoice-date cohort plus due date |
| Invoice outstanding | Issued face value only if no partially-paid invoice makes the balance unknowable | Invoice-date cohort, current status |
| Employee approvals | Owner-only pending_verification profile state | Onboarding submission |
| Recent activity | Allowlisted Lead, case, Daily, transfer, invoice and validated Partner financial events | Actual activity/event timestamp |

All date bounds use inclusive IST calendar dates converted to half-open UTC bounds.
Default is This Month. Today, This Week, Last Month, Last 3/6 Months, This Year,
All Time and Custom are supported; the prior Last Week/Last Year options remain
compatible. All Time omits business-date predicates rather than imposing an
arbitrary historical cutoff. Custom bounds reject reversed/incomplete ranges and
unsafe minimum/maximum calendar conversions.

A previous equal-length-period comparison is shown for Total Leads only, using
current ownership in both periods. No historical ownership, completion or approval
conversion rate is inferred. Time buckets adapt to daily (up to 93 days), monthly
(up to 730 days), or yearly history. Missing intervals between observed points are
rendered as zero; the server does not truncate earlier events.

### Navigation and exact drill-downs

`View records` opens a dashboard-owned, server-paginated read view built from the
same authorized pipeline and metric branch. It preserves the date, employee,
product/source and selected stage/Partner context. Pages contain 20 allowlisted
record summaries; they do not expose raw documents, notes, passwords or audit
metadata. Existing detail routes remain responsible for their own authorization.

| Record / metric destination | Verified route |
| --- | --- |
| Lead record | `/leads/:leadId` |
| Application record | `/applications/:applicationId` |
| Loan case | `/loan-management/cases/:caseId` |
| Insurance case | `/insurance-cases/:caseId` |
| Daily record | `/daily-operations/follow-ups?record=:id` |
| Invoice | `/invoices/:invoiceId` |
| Employee verification | `/employees/:employeeId/onboarding` |
| Fresh / Assigned / Rejected module links | `/leads`, `/leads/assigned`, `/leads/rejected` |
| Document Collection module link | `/leads/document-collection` |
| Daily workflow module links | `/daily-operations/follow-ups?workflow=reeligible`, `?workflow=disburse`, `?workflow=topup` |
| Daily Rejected / Transferred | `/daily-operations/rejected`, `/daily-operations/transferred` |
| Loan ready / rejected / disbursements | `/loan-management/send-for-disbursement`, `/loan-management/rejected`, `/loan-management/disbursements` |
| Insurance issued | `/insurance-management/policy-issued` |
| Partner / KYC / reporting | `/referral-partners`, `/referral-partners/kyc-review`, `/referral-partners/reports` |
| Invoice module | `/invoices` |

Broad `Open module` links are separately labelled and do not pretend to preserve
unsupported destination filters. Total Leads and generic application metrics have
no misleading broad-list link. Grouped intake and transfer summaries have no
invented detail route. Transfer actions remain in the existing Transferred view.

### Authorization and privacy

- Existing staff authentication is reused; Customers and Partners cannot call these
  internal dashboard endpoints.
- Each report checks existing module permissions. Case reporting also checks
  catalog child-stage permissions with the existing child-if-present/parent-fallback
  policy, so an explicitly denied disbursed stage cannot leak via a total or chart.
- Employees are restricted to their own canonical/operational assignments and
  cannot select another employee by directly calling the API. Transfer participant
  visibility and incoming pending actions keep their existing rules.
- The employee directory, employee verification queue and Partner finance are
  Owner-only. No grants, roles, role mappings, sidebar entries or approvals change.
- React Query caches include user identity AND effective role. An Employee role
  ignores a previous Owner employee selection. It cannot reuse Owner financial data
  from a same-identity role switch.
- Activity returns safe references and actor labels, never event before/after notes,
  credentials, uploaded documents, full audit metadata or payment remarks. Employees
  see their own actions on permitted records. No private raw ID is used as a visible
  fallback reference.

### Backend and database architecture

New additive endpoints are under `/dashboard/analytics`: summary, paginated records,
Owner employee options and employee performance. Existing dashboard/catalog/nav/
search/layout/operations endpoints remain available; unrelated workflow APIs are
unchanged.

Daily read-plan adapters reuse the existing count-only service and its filters,
status derivation, canonical ownership, grouping and transfer placement. They fail
closed if the expected pipeline shape changes. Employee performance captures those
read plans without executing their reporting aggregates, then uses MongoDB
union/group/sort/pagination. Canonical ownership is projected in the database and
compared against the existing batched ownership reader in oracle tests. Standalone
rows bypass identity-graph resolution. No per-employee count loop is used.

Commission reporting aggregates stored postings/decisions/payments only. It mirrors
and tests against the existing financial provenance validators; it does not publish
rules, run reconciliation, post commissions or record payouts. Financial integer
paise aggregate as BSON decimals and serialize as decimal strings. Invoice decimal
strings also remain exact through serialization/display. Malformed financial
reporting produces an unavailable state rather than an approximate balance.

Database/schema/index changes: NONE. No migration or startup hook was added. No
configured production database was read or modified. Real-database tests own their
loopback MongoDB replica instance and disposable database. Browser server lifespans
are disabled to avoid startup jobs. Existing fixture index installers operate only
on that disposable database. Existing data, IDs, assignments and business history
are not reconciled or backfilled.

### Exact changed files and reasons

| File | Reason |
| --- | --- |
| `backend/app/features/dashboard/filters.py` | Complete IST presets and safe custom boundaries |
| `backend/app/features/dashboard/router.py` | Additive authorized reporting/directory/drill-down endpoints |
| `backend/app/features/dashboard/analytics.py` | Dashboard metrics and reuse of existing scoped read plans |
| `backend/app/features/dashboard/read_filters.py` | Exact-reference source/transfer reporting filters |
| `backend/app/features/dashboard/report_reads.py` | Bounded safe metric record drill-downs |
| `backend/app/features/dashboard/ownership_projection.py` | Database grouping counterpart of existing ownership reader |
| `backend/app/features/dashboard/performance.py` | Paginated grouped employee report, no employee count loop |
| `backend/app/features/dashboard/partner_finance.py` | Read-only stored financial-event/provenance aggregation |
| `backend/app/features/dashboard/activity.py` | Bounded allowlisted authorized activity references |
| `frontend/src/features/dashboard/pages/DashboardPage.tsx` | Render the coherent analytics page |
| `frontend/src/features/dashboard/components/AnalyticsDashboard.tsx` | Responsive toolbar, reports, charts, alerts, employee table and drill-downs |
| `frontend/src/features/dashboard/components/DonutChart.tsx` | Optional exact-value formatter for disbursement distribution |
| `frontend/src/features/dashboard/analyticsApi.ts` | Typed dashboard reporting contracts and shared filter query encoding |
| `frontend/src/features/dashboard/DashboardFiltersContext.tsx` | New date presets and employee selection |
| `frontend/src/components/layout/HeaderControls.tsx` | Minimal shared dashboard-header compatibility for added presets/incomplete custom label |
| `frontend/src/features/dashboard/components/AnalyticsDashboard.test.tsx` | Filters, refresh, drill-down, role cache isolation and validation tests |
| `tests/api/test_dashboard_analytics.py` | Disposable MongoDB, authorization, date, grouping, decimal, pagination and ownership-oracle checks |
| `tests/api/test_dashboard_finance.py` | Financial validator/balance oracle and tampered-posting rejection |
| `tests/api/test_dashboard_browser.py` | Owned local API/bundles, synthetic data, query-command and explain measurements |
| `scripts/dashboard-browser-check.mjs` | Four-width browser navigation/filter/security/performance journeys |
| `docs/AFS_DASHBOARD_REDESIGN_IMPLEMENTATION_REPORT.md` | Pre-implementation audit, definitions and consolidated verification report |

## Validation results

- Full frontend regression: 142 files / 819 tests passed before the final role-cache
  test addition; latest focused dashboard/header run: 5 files / 15 tests passed (13.31 seconds), including role-cache, record-dialog and signed-decimal regression checks.
- Integrated backend run: 81 passed, including existing Dashboard, Daily, transfer
  and Partner finance regressions (180.45 seconds). Latest dashboard-only run after
  the final activity projection: 21 passed (31.24 seconds). An additional actual-transfer dashboard lifecycle check passed (2.81 seconds): current stock belongs to the recipient, outgoing history is not sender workload, incoming pending actions match existing rules, and the employee report does not double-count the pending subset.
- TypeScript and production build passed. Build retains existing Zod annotation and
  large-chunk warnings. No new dependency is installed.
- ESLint: zero errors, eight existing fast-refresh warnings.
- Dashboard backend/tests Ruff: passed. Full `backend/app` Ruff has an existing
  I001 import-order error in `worker/worker_settings.py`; reproduced from unchanged
  HEAD bytes. It is unrelated and intentionally not modified.
- Final four-width browser run passed at 390, 768, 1366 and 1920: eight journeys
  per width (32 total), including stage drill-downs and keyboard time-series
  filtering, exact record pagination, record detail navigation, browser-back filter
  retention, custom date/employee changes, refresh, layout overflow checks and
  forbidden Employee API requests. Pytest driver: 1 passed in 68.31 seconds.
- The initial browser run exposed a select accessible-name issue and a later run
  exposed a retained record dialog on return navigation. Both were corrected and
  covered by the final passing run. No failure is being presented as a pass.

### Remaining semantic limitations / unsupported categories

1. Completed Daily Follow-up is not a stored canonical status. No Completed card,
   pending/completed ratio, completed employee column or invented completed chart is
   introduced. Existing status meanings remain unchanged.
2. Invoice payment dates and partial-payment amounts do not exist. Paid-status face
   value is labelled as such. Exact outstanding is unavailable whenever partially
   paid invoices exist; it is never mislabelled as period cash receipts.
3. Partner profiles have no employee/product/source ownership. Network registration
   and KYC cohort counts are shown only for All Employees with no product/source
   selection; financial/referral records use their actual application relationship.
4. Standalone Daily records cannot be assigned an invented product/source.
   Product/source reporting includes only exactly linked records.
5. Activity is an allowlisted timeline, not a complete audit-log export. It includes
   Lead, application submission, case transition, Daily, transfer, invoice and
   validated Partner financial events; unrelated or sensitive audit categories are deliberately excluded.
6. Grouped Document Collection and transfer summaries lack a standalone existing
   detail route. Their exact dashboard summaries remain available, with separately
   labelled links to the corresponding existing modules rather than fabricated URLs.
7. No production index or performance claim is made from disposable data. Existing
   legacy ownership and permission helpers can still perform multiple bounded reads.
   No production index operation was run.
8. No production deployment, commit, push, service restart or production data change
   has been performed.

## Measured local performance and query plans

The previous committed UI (`36caaf9`) and redesigned production bundles were run
on the same owned loopback API/database with 1,000 synthetic leads, eight Partner
applications/ledgers, seven Daily disbursement records and the existing fixture
relationships. Timings include local browser rendering and request completion,
not just database execution. These are four observations, not a production SLA or
statistically controlled load test. The redesign computes more detailed reports.

| Width | Previous load ms | Redesign load ms | All Time change ms | Employee change ms | Previous / new report requests | Previous / new DB read commands |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 390 | 756 | 584 | 338 | 347 | 7 / 3 | 232 / 89 |
| 768 | 690 | 573 | 249 | 353 | 7 / 3 | 232 / 89 |
| 1366 | 918 | 596 | 261 | 340 | 7 / 3 | 232 / 89 |
| 1920 | 766 | 599 | 254 | 351 | 7 / 3 | 232 / 89 |

Median observed initial load: 761 ms to 590 ms (22.5% lower).
Report requests decreased from seven to three (summary, employee report and
Owner directory), with two reporting requests per date/employee change. Total
initial API requests, including shared header/auth/navigation, decreased from 13
to nine. Database read commands decreased from 232 to 89 in these observations.
The largest captured aggregation pipeline was 42 stages (41 for the employee
filter), below the existing 50-stage compatibility target in this exercised fixture.

The first implementation was slower because standalone leads unnecessarily went
through identity-graph resolution. Separating standalone and identity-linked
aggregation branches removed that avoidable work; final timings above include the
correction. Larger real-world legacy graphs still require deployment-environment
profiling. No claim is made that every larger dataset or every production query is
faster merely because network command counts decreased.

Synthetic `explain(executionStats)` checks (existing fixture indexes only):

| Collection / test query | Chosen index | Returned | Documents examined | Keys examined |
| --- | --- | ---: | ---: | ---: |
| leads | Collection scan in fixture | 500 | 1000 | 0 |
| applications | intake_scope_page | 8 | 0 | 8 |
| application_workflows | case_type_1_current_status_1 | 1 | 1 | 1 |
| daily_follow_ups | is_deleted_1_assigned_to_1_date_-1 | 7 | 7 | 7 |
| commission_entries | Collection scan in fixture | 8 | 8 | 0 |

These explain checks cover representative base filters, not every correlated
lookup in the complete reporting pipeline. The fixture does not install every
production index (notably the lead assigned_to index), so a fixture scan is not
evidence that production lacks an index. No index creation/change is part of this
implementation. Index suitability and execution plans must be verified separately
in the approved deployment environment before making a production performance claim.

Validation artifacts are under the ignored local directory
`frontend/node_modules/.cache/dashboard-validation/`: full frontend test log,
per-width browser screenshots/results and `browser/synthetic-query-plans.json`.
The report contains no credentials, connection strings or production customer data.

## Execution restrictions

No commit, push, deployment, production restart, production migration/index operation
or production data modification was performed. The generated TypeScript build-info
file was restored to its original committed bytes after validation.
