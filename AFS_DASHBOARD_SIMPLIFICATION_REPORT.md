# Dashboard simplification and business overview

25 December 2026. Baseline: `784c9b7`. Local implementation and validation only. No commit, push, deployment, production restart, production query, migration, index change or production data change.

## Scope and reference

The working tree was clean before editing. Existing dashboard components, aggregations, date context, role scoping, employee report plans, financial validators and destination filter support were inspected first. The attachment contains the written requirements but no handwritten sketch or dashboard screenshots. Section order therefore follows the written specification; matching an unavailable handwritten image is NOT TESTED.

## Original-to-new mapping

| Original presentation | Existing source | New position / treatment |
| --- | --- | --- |
| Business overview header and duplicate date panel | `DashboardFiltersContext`, global `HeaderControls`, employee directory | Keep heading/subtitle/Refresh; remove internal date panel. Employee immediately precedes Refresh. Global context remains the only date state. |
| Attention required | Selected-period authorised analytics cards | Preserve original JSX, styling, alert keys, count source and matching-record handlers. Browser compares rendered HTML with the original frontend. |
| Lead pipeline, persisted-stage/source charts, trend | `LeadService` predicates, `LeadRepository` ownership/placement, grouped Document Collection pipeline | Three compact cards: Fresh Leads, Document Collection, Assigned. Remove charts and duplicate cards from presentation. |
| Daily operations and priorities | Existing `DailyOperationsService` count plans and active transfer reader | Six main cards, four follow-up breakdown cards, and consistent Disburse summary. Remove trend/priorities presentation. |
| Detailed Employee Performance table and disbursement charts | Existing grouped `employee_performance` aggregation | One existing authorised count per employee, horizontal comparison bars, paginated existing employee cohort, and normal Daily status donut. |
| Partner network cards, KYC graph | Canonical referral pipeline and partner registration cohorts | Retain every available card with three cohort values; remove extra chart. Preserve actual application/partner units. |
| Invoice overview | `InvoiceService.scope`, existing decimal invoice aggregation | Retain all existing card definitions and values with invoice-date cohorts. |
| Commission and partner payments / top partners | Unchanged `partner_finance.finance_overview`, provenance validation and stored financial events | Retain event summaries and top partner amounts. Current ledger balances retain one explicitly labelled selected-cohort balance. |
| Separate Applications, Loan Performance, Insurance Performance, employee approvals body, recent activity | Existing analytics/case/approval/activity readers | Remove dashboard rendering and unused section reads from the new overview. Approval alerts remain in Attention. All modules, legacy APIs and shared components remain available. |

## Implementation

The existing `/dashboard/analytics` and `/dashboard/analytics/records` contracts remain available. New `/dashboard/overview` composes existing authorised calculations for selected, all-time and IST Today cohorts. It is one browser request, not one request per card. Identical date bounds reuse the same result within a request. Existing product/source/employee constraints apply across all cohorts. Cohort reads are bounded, sequential aggregates to avoid a three-way database burst; records are not downloaded into Python to count them.

`only_sections` is an internal optional reporting argument, not a client permission control. Legacy callers default to the original complete report. The overview omits unused Applications/Loan/Insurance reads and unused trend/priority branches. Compact employee performance uses existing Leads/Daily read plans and omits unused loan-money/activity columns and activity reads. The existing full performance endpoint still defaults to its established columns and sort options. No source modules, financial validators or ledger calculations were rewritten.

One pre-existing dashboard adapter defect was exposed by an unchanged regression: pending transfer actions were added again to employee active-transfer stock. The transfer reader now nests status constraints in `$and`; the dashboard's old top-level-only check missed the subset. The dashboard-only adapter now recognises nested exact pending predicates. The original assertion of one transfer passes. Transfer creation, immediate assignment, acceptance, rejection policy, placement and history were not changed.

## Metric cohorts and units

| Metric family | Date and population |
| --- | --- |
| Fresh / Assigned | Existing authoritative lead predicates, ownership and placement; lead creation date. Assigned preserves assignment-presence/rejected exclusion. |
| Document Collection | Existing intake pipeline, creation-date constraints before customer grouping; customer groups, never application counts substituted for customers. |
| Daily total / pending / next / overdue | Existing normal workflow and customer/standalone grouping, record-date cohort. Overdue is the existing open-status/due-date subset compared with IST Today. |
| Re-Eligible / Rejected / Top-up | Existing workflow/readiness/rejection/top-up predicates and record-date cohorts, matching documented existing dashboard definitions. These are not newly invented status-change event counts. |
| Daily Disburse | Existing saved Daily disbursement records and `disbursed_at`; not Loan Case totals and never added to another disbursement source. Both requested Disburse placements use the same metric object. |
| Transferred | Existing current active-transfer population/recipient scope, by transfer creation date. Sender history remains separate. |
| Employee bars | Existing normal Daily customer/standalone count when authorised; otherwise existing owned-lead count. Same definition for all employees in that viewer's comparison; no new score/ranking formula. Twenty profiles per existing report page. |
| Status donut | Exclusive statuses of one selected-period normal Daily cohort. Sum equals that cohort total. Overdue/due-today subsets are not added as overlapping slices. Existing active/historical status labels replace internal IDs; unresolved IDs are labelled Historical status. |
| Partner cards | Existing canonical application-creation and partner-registration cohorts. Current KYC/approval states within registration cohorts are not mislabelled as approval events. Partner profile totals remain unavailable for employee/product/source scopes where no authoritative relationship exists. |
| Invoice cards | Existing invoice date, current status, overdue rules and exact decimal values. Invoice values are not cash receipt amounts. |
| Commission event cards | Existing posting, decision, payment and confirmed-disbursement event dates with unchanged provenance checks. Unknown/undated evidence remains unavailable where existing rules require it. |
| Commission pending/payable/outstanding | Existing current balance of the selected ledger cohort; rendered once with its existing INR unit and explicit balance label. No fictional Today payment/balance calculation is introduced. |

Total means all-time within the same authorised employee/product/source constraints. The middle column follows the global selected period: **This Month** for that preset, **Selected period** otherwise. Today always uses the existing Asia/Kolkata calendar boundaries. No second range state or dropdown was added. The header, employee report and records queries share the global context; pagination resets by filter key.

## Navigation and permission boundaries

- Existing matching-records drill-down remains available, with selected dates, canonical employee ID, optional partner and page scope. Detail links open existing CRM records.
- Daily destinations consume the existing `employee` identifier parameter. Minimal destination wiring now reads that parameter and resolves the name through the existing lookup. Editing the name clears the old hidden ID, avoiding conflicting filters. Backend action and ownership enforcement is unchanged.
- Direct Daily links preserve supported record-date, employee, status, workflow and overdue parameters. Employee name clicks select that ID and open an authorised record-action menu. Documents Pending appears only if an existing configured status supplies it; Rejected with Reason uses the actual configured value.
- **Native destination limitations:** Lead lists do not consume dashboard date/employee filters, grouped intake does not consume a complete date interval in its UI, Daily Disburse filters record date rather than disbursement date, and Transferred filters workspace date rather than transfer creation date. Those incompatible cases open the existing precisely filtered dashboard records view; no invented or silently ignored URL parameters are sent. Product/source scopes also stay in the exact drill-down when a native Daily page cannot express them.
- Owner-only employee directory, partner and commission data remain Owner-only. Employees are forced to their existing assignment and cannot broaden reporting to another employee. The same role/user/filter cache keys preserve isolation. No permission grants or authentication rules were changed.

## Exact files

| File | Purpose |
| --- | --- |
| `backend/app/features/dashboard/overview.py` | Three authorised cohorts, reused identical bounds, status labels and period metadata. |
| `backend/app/features/dashboard/analytics.py` | Optional retained-section/compact read selection; existing default metric definitions retained. |
| `backend/app/features/dashboard/performance.py` | Compact existing count projection and nested pending-subset recognition. |
| `backend/app/features/dashboard/router.py` | Overview endpoint and optional compact performance flag; existing routes preserved. |
| `frontend/src/features/dashboard/analyticsApi.ts` | Typed overview response and optional compact request. |
| `frontend/src/features/dashboard/components/AnalyticsDashboard.tsx` | Required compact sections, original Attention, global filters, employee links and existing record modal. |
| `frontend/src/features/dashboard/components/OverviewCards.tsx` | Compact Total/selected/Today cards and clearly separate balances. |
| `frontend/src/features/dashboard/overviewFormat.ts` | Exact decimal formatting with the established numeric formatter. |
| `frontend/src/features/dashboard/overviewNavigation.ts` | Supported native filters; precise drill-down fallback for incompatible routes. |
| `frontend/src/features/dashboard/overviewNavigation.test.ts` | Employee/status wiring and refusal to invent date parameters. |
| `frontend/src/features/dashboard/components/AnalyticsDashboard.test.tsx` | Existing coverage updated for explicit new layout/global control; section, cohort, decimal and cache assertions retained/extended. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Consume preselected employee ID, resolve visible name and clear ID upon manual name editing. No workflow change. |
| `frontend/src/features/daily_operations/DailyOperations.test.tsx` | Employee deep-link and subsequent name-filter regression. |
| `tests/api/test_dashboard_overview.py` | Real MongoDB cohort parity, no-write snapshots, compact performance equality and employee isolation. |
| `tests/api/test_dashboard_simplification_browser.py` | Owned real CRM fixture, financial/invoice parity, record snapshots and local static application host. |
| `frontend/scripts/dashboard-simplification-browser.mjs` | Original/new screenshots, nine widths, roles, global filters, employee navigation and timings. |
| `AFS_DASHBOARD_SIMPLIFICATION_REPORT.md` | Consolidated mapping, evidence and limitations. |

No database schema, migration, worker, production environment, sidebar navigation, invoice/payment/commission processing, registration, employee management, loan/insurance workflow or shared design-token file was modified.

## Validation status

| Requirement | Status / evidence |
| --- | --- |
| One global date control; employee adjacent to Refresh | PASS component and real browser checks at all requested widths. |
| Attention rendering/calculations/handlers | PASS original JSX retained; selected-cohort values equal existing reads; exact rendered HTML equals the original frontend at every Owner width. |
| Three Leads, six Daily, four breakdown, Disburse summary | PASS component tests and real-source cohort parity. |
| Compact employee bars and exclusive status distribution | PASS count projection equality and actual donut sum/labels checks in the browser. |
| Native employee-filtered Daily navigation | PASS supported parameter/unit tests and destination regression. |
| Native Lead/date-incompatible list links | BLOCKED by existing destination filter support; accurate authorised matching-records navigation implemented instead, as permitted by the assignment's limitation rule. |
| Partner, invoice and commission correctness | PASS existing real financial regressions; browser fixture additionally compares all three cohorts with existing calculations on nonzero data. |
| Legacy modules/APIs preserved | PASS unchanged legacy dashboard/financial regression assertions; source scope check. |
| Frontend tests | 112 passed across 17 files; `dashboard-simple-tests.log`. |
| Backend tests | 25 passed; `dashboard-simple-backend.log`. No assertions weakened/deleted. |
| TypeScript, lint, production build | Zero exit codes in `dashboard-simple-exits.json`; ESLint retains eight existing warnings in unchanged files. |
| Ruff | PASS: all changed Python files; output under `dashboard-simple-ruff.log`. |
| Browser responsive/role checks | PASS: one integrated 59.79-second real-data run, nine Owner widths and two Employee widths, plus two original-frontend captures. Native Daily link opens with the employee ID in its actual API request and the employee name visible. |
| Handwritten-image visual match | NOT TESTED: reference image was not attached. |

All database tests run on an owned temporary MongoDB replica set. The browser compares all three Partner/Invoice/Commission cohorts to existing read definitions on actual test records, including invoices created through the existing API. Snapshots of commission ledgers, application workflows, exceptions, invoices, applications, customers, referral partners, daily follow-ups and leads remain identical across report/navigation reads. SMS/storage transports in existing fixture setup are captured test doubles; browser/API report data and persistence are real. No production connection is used. Browser financial-record snapshots must remain identical before/after reads. Test-only CSP prevents external network calls. Builds with a relative local API base are isolated under ignored cache directories; production environment files were not edited.

The original frontend was materialised from local Git HEAD into an ignored directory for comparison, without altering the worktree or Git history. Both browser presentations use the same disposable backend/data; this isolates presentation comparison and is not a claim about production before/after latency or a separate deployed old backend. The legacy adapter's corrected transfer count is shared by that test backend.

## Screenshots and performance

Artifacts: `frontend/node_modules/.cache/dashboard-simplify/browser/`. Original Owner screenshots at 390/1440 px; requested new layout at 320, 375, 390, 480, 768, 1024, 1280, 1440 and 1920 px; Employee at 390/1440 px. The browser asserts no horizontal page overflow and compares Attention HTML with the original frontend. Initial readiness waits for the overview and compact employee-performance report; date/employee timings measure the corresponding real report response. Measurements from the successful final run follow. Database state was warmed by fixture setup/parity checks; repeated widths share a browser context/cache within each phase. This is local navigation readiness, not a cold-disk or production-concurrency benchmark.


| Presentation | Role | Width | Initial readiness |
| --- | --- | ---: | ---: |
| before | owner | 390 px | 1143 ms |
| before | owner | 1440 px | 735 ms |
| after | owner | 320 px | 1588 ms |
| after | owner | 375 px | 902 ms |
| after | owner | 390 px | 1201 ms |
| after | owner | 480 px | 859 ms |
| after | owner | 768 px | 790 ms |
| after | owner | 1024 px | 823 ms |
| after | owner | 1280 px | 948 ms |
| after | owner | 1440 px | 807 ms |
| after | owner | 1920 px | 908 ms |
| after | employee | 390 px | 1596 ms |
| after | employee | 1440 px | 1440 ms |

| Filter response | Role | Time |
| --- | --- | ---: |
| Employee | owner | 722 ms |
| Global Today | owner | 956 ms |
| Global Today | employee | 745 ms |

The new overview supplies three cohorts versus the old single-period report. Even where rendering is lighter, no performance improvement is claimed without these local measurements. No production concurrency or large-record-volume SLO is established; the previously deferred 10,000-record test remains deferred.

## Deployment and remaining limitations

Deploy the backend additions and frontend together. No migration, index operation or background job is required. The user handles deployment separately.

Reporting uses the existing read consistency model, not a new transactional cross-period ledger snapshot. Cohort totals describe current status/ownership within their documented business-date populations; they are not historical as-of reconstructions or newly inferred transition events. Current financial evidence gaps continue to produce Unavailable rather than fabricated numbers.

Employee comparison remains paginated and donut totals describe the whole authorised normal Daily cohort, rather than only the current employee page. Existing installation scoping is preserved; no new tenant schema was introduced. Native route limitations and the absent handwritten image are explicitly noted above.


Screenshot review links (local artifacts):

- [Original desktop](frontend/node_modules/.cache/dashboard-simplify/browser/before-owner-1440-viewport.png)
- [New desktop](frontend/node_modules/.cache/dashboard-simplify/browser/after-owner-1440-viewport.png)
- [Original mobile](frontend/node_modules/.cache/dashboard-simplify/browser/before-owner-390-viewport.png)
- [New mobile](frontend/node_modules/.cache/dashboard-simplify/browser/after-owner-390-viewport.png)

Reproduction uses the existing local Node/Python runtimes. Frontend: Vitest over `src/features/dashboard`, `src/features/daily_operations`, and `src/components/layout/HeaderControls.test.tsx`; `tsc -b`; `eslint .`; and `vite build`. Backend: `pytest -c backend/pyproject.toml tests/api/test_dashboard_overview.py tests/api/test_dashboard_analytics.py tests/api/test_dashboard_finance.py` with `AFS_PARTNER_MONGO_CHECK=1` and `PYTHONPATH=backend;tests/api`. Browser: additionally `AFS_DASHBOARD_SIMPLE_BROWSER=1` and `tests/api/test_dashboard_simplification_browser.py`, after building the ignored local bundles. These opt-ins create their own MongoDB process; do not substitute a production URI.

No functional tests were deleted or assertions weakened. Existing component expectations for the explicitly removed internal date selector/legacy Total Leads card were updated to exercise the global selector and new Fresh Leads card instead. Existing decimal-sign, role/cache, invalid-date and record-navigation checks remain. The setup's accumulated login counter is reset only in the fixture's in-memory Redis before test browser login; no production auth rule is changed. Generated TypeScript build-info is restored to baseline after validation. `git diff --check` passes. Existing dependency/build warnings and eight pre-existing ESLint warnings remain documented in the local logs.
