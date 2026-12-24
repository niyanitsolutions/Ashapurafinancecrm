# Data loading investigation and optimisation

Investigation: 23 December 2026. Final validation continued on 24 December 2026.
Baseline revision: `b37ea88`.

## Acceptance status

Targeted read optimisations are implemented. The 10,000-record first-page target
of two seconds is **not met**. The Dashboard employee report also retains a
10,000-record timeout. This report must not be used as a declaration that all CRM
performance acceptance criteria have passed. Passed validations and remaining
failures are distinguished below.

No production database was accessed. No production indexes, migrations, records,
configuration or services were changed. No commit, push or deployment was performed.
The initial working tree was clean; previous UI/assignment changes were already in
HEAD and have been preserved.

## Changed files and reasons

| File | Reason |
|---|---|
| `backend/app/features/customer/performance_indexes.py` | Add the reviewed string application-reference index to the existing explicit-only operator tool |
| `backend/app/features/daily_operations/service.py` | Build private lightweight badge count plans and share compatible prefixes; keep ordinary list and Dashboard grouping contracts |
| `backend/app/features/daily_operations/router.py` | Use the shared badge-count method; retain the transferred service |
| `backend/app/features/leads/document_collection.py` | Conditional metadata joins, selected-page decoration, record-kind-safe IDs, explicit concurrent-change retry, unchanged filter-choice values |
| `backend/app/features/dashboard/analytics.py` | Reuse the light Document Collection plan for counts; retain full decoration for its document drill-down |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Prioritise initial records before the secondary badge aggregation |
| `frontend/src/features/daily_operations/DailyOperations.test.tsx` | Verify record-first badge scheduling |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Prioritise records before filter choices and add independent visible retry controls |
| `frontend/src/features/leads/pages/DocumentCollectionPage.test.tsx` | Verify scheduling/retries and await deferred choices without removing their value assertions |
| `tests/api/test_loading_contracts.py` | Compare responses with trusted HEAD, including advanced filters, historical identities, child rows, cross-collection ID collisions, registration-only accounts, Dashboard drill-down, badge scan count and index idempotency |
| `tests/api/test_loading_scale.py` | Owned MongoDB scale measurements, query plans, permission totals, full pagination traversal and optional Dashboard/browser measurements |
| `tests/api/loading_browser_support.py` | Serve the real app and built frontend over isolated fixture data |
| `scripts/loading-scale-ui-check.mjs` | Browser timing, real request/payload/heap evidence, SPA cache return and responsive screenshots |
| `docs/AFS_DATA_LOADING_PERFORMANCE_REPORT.md` | Consolidated evidence, procedures, limitations and acceptance status |

No dependencies, database schemas, authentication rules, assignment rules,
employee grants, financial calculations, retention rules or existing records were
changed. The generated TypeScript build-info file is restored to its initial bytes
after checks; it is not an implementation change.

## Findings supported by local execution

### Daily Follow-up

Before this change, `DailyOperationsPage.tsx` independently requested records, badge counts, lookups and
status/transfer metadata. Its user-scoped React Query key already includes the user,
area and filters. The global query stale time is 30 seconds. The layout and record
loading indicator do not wait for all secondary requests. Default pagination is
200; it has not been reduced to make the timings look better.

Browser traces confirmed that the expensive count request overlapped the main
record request. Badge fetching now starts after the first record request settles.
The same user-scoped query keys, values, invalidation and 30-second refresh remain.
Counts show their existing loading indicator until fetched; no substitute counts
are invented. Existing cached records remain available on normal SPA returns.

`DailyOperationsService.list_records` resolves live case, lead, application and
customer references before applying final ownership/search predicates and grouping
customer workspaces. Those checks are necessary: moving pagination ahead of them
would produce incorrect counts, missed search matches or incorrect visibility.
At 10,000 rows the original explain showed approximately 55 ms for the root cursor,
but cumulative lookup estimates of 2,176 ms (cases), 3,079 ms (leads), 3,806 ms
(applications), 4,833 ms (customers), and 5,291 ms through the final facet.
These are cumulative estimates, not independent stage durations.

Badge counts unnecessarily repeated the item presentation's sort, complete row
selection and workspace arrays. The private badge plan now groups on exactly the
original customer identity expression without constructing unused rows. Ordinary
list and Dashboard count plans retain their original presentation grouping:
Dashboard adapters also use those rows for status/date/employee reporting, so
changing their shared plan structure would be incorrect.

The badge endpoint previously performed five sequential list-count aggregations.
It now builds the original count plans and shares structurally identical prefixes
in two compatible batches. Normal/re-eligible/rejected retain their customer-view
semantics; disburse/top-up retain their distinct legacy financial-reference rules.
Transferred continues using its existing separate service. There is no nested
facet and no count of only the visible page.

The isolated measurements do **not** establish the exact cause of the reported
14-second production delay. They establish expensive local joins and repeated
count work. Production topology, network, contention and actual execution plans
remain unverified. Daily Follow-up has not shown a convincing large-dataset
record-endpoint improvement; see the measured table rather than assuming success.

### Document Collection

The page previously started grouped records and filter choices independently and already
debounces search by 350 ms. Its main bottleneck in the synthetic tests is backend
aggregation, rather than waiting for filter choices in the frontend.

The final UI prioritises the initial grouped-record request before starting the
expensive filter-choice query. Subsequent page/filter changes do not reload all
choices. Choices still load after an initial record error, and both requests have
independent visible retry controls. This changes request scheduling, not filters
or their meaning.

The original query performed document, schema, assignment-history, employee,
product, partner, source and label lookups for the complete matching cohort before
returning a page. It also joins Daily Follow-up using string `application_id`,
while the existing follow-up reference index covers ObjectId `application_oid`.
Those two fields are not interchangeable index keys.

Changes:

- Fetch documents only when a document filter needs them.
- Fetch assignment audit fallback only for assignment filters and filter choices;
  skip the fallback when saved assignment actor/time already suffice.
- Keep filter-choice label joins in the existing filter-options endpoint.
- Keep ownership, placement, workflow eligibility, search, advanced filters,
  grouping and full counts before pagination.
- Load display details for the selected page's original record IDs using the same
  pipeline and original response formatters. Draft schema/name visibility rules
  still apply, and selected records are rechecked for eligibility.
- Return an explicit conflict/retry error if records disappear between selection
  and hydration, rather than silently returning an incomplete successful page.
- Add separate customer-list and filter-choice retry controls; errors remain visible.

The exact production 5–8-second delay remains unverified. The local baseline did
reproduce much slower Document Collection requests at 5,000 and 10,000 records.

## Measurement method and limitations

`tests/api/test_loading_scale.py` uses the project's owned, temporary MongoDB
replica-set fixture on a random loopback port. It seeds 100, 1,000, 5,000 and 10,000
applications/follow-ups, three employees, two products, draft/submitted states,
dates, assignment audits, eight history entries per follow-up, and approximately
10% registration-only identities. All records are synthetic. No test records are
introduced into the CRM product or an existing database.

Requests use real ASGI handlers, authentication, authorization, MongoDB queries,
serialization and the unchanged 200-row default. Owner sees the full cohort;
employee zero sees every third application. The benchmark asserts exact totals.
The ASGI transport omits production network/TLS/proxy costs.

"First" means first endpoint request in that fixture/role, not a flushed OS/disk
cache. Seeding already warms MongoDB. "Repeat" is another real API request, not a
cached application response. True cold-disk measurements were not collected.
The initial baseline used two test workers. The reported `final` list run used one and
no concurrent test workload. Consequently these are engineering observations,
not statistically controlled p95 results or an exact causal speedup estimate.

Each measured aggregation has a **test-only** 15,000 ms deadline. Timeouts are
reported explicitly and never counted as successful record loads. This deadline
was not added to product queries. Final measurements include the proposed string
reference index in the disposable database; production will not have its benefit
until an approved operator applies it.

Raw measurements and explain output are in the ignored local directory
`frontend/node_modules/.cache/loading-scale/`. The reproducible harness is tracked
as source; large temporary artifacts and screenshots are not committed.

## Index proposal and operator procedure

One new, non-unique, additive definition was added to the existing explicit-only
`customer/performance_indexes.py` tool:

`daily_follow_ups: {application_id: 1}`, name `perf_followup_application_string`.

The disposable explain uses this index with zero foreign collection scans. At
1,000 matching follow-ups it examined 1,000 documents. The disposable catalog made
by the existing index installers lacked an equivalent string-reference index.
Production's actual index catalog was not read. Existing code/test audit and
reference index definitions were inspected;
no speculative duplicates or startup index operations were added.

For a separately approved deployment, using the project's normal secure runtime:

1. Run `python -m app.features.customer.performance_indexes --plan` from the backend
   runtime, review existing key patterns and confirm capacity/maintenance timing.
2. Only after approval, run
   `python -m app.features.customer.performance_indexes --apply perf_followup_application_string`.
3. Capture whether this operation actually created a new index; verify the relevant
   explain and application health. The tool detects equivalent existing key patterns
   and does not recreate them. A conflicting name fails for manual review.
4. Roll back only an index newly created by this change, after a separate operational
   review, using `drop_index("perf_followup_application_string")` on that collection.
   Never drop a pre-existing equivalent index or any other index.

These operational commands have **not** been run against production. Index creation
does not change data or uniqueness rules, but still consumes server resources and
requires the user's separate operational approval.

## Whole-CRM source inspection

| Area | Inspected loading path / finding | Validation boundary |
|---|---|---|
| Fresh, My, Assigned and other Leads lists | Lead list component, repository search/pagination and tab-count service; bounded reads already present | Existing API/transfer regressions; not independently scale-benchmarked for every tab |
| Leads Transferred / Daily Transferred | Shared transfer snapshots and placement service; existing immediate assignment/save-to-accept semantics preserved | Transfer and reassignment regressions |
| Daily normal/re-eligible/rejected/disburse/top-up | Shared list/count pipeline and frontend queries | Direct measurements for normal; workflow/visibility count regressions for others |
| Loan Progress, sessions, issues | Existing Daily list-kind branches, pagination and reference resolution | Source inspection; no separate 10,000-row browser benchmark for each |
| Import & Export Centre | Separate explicit import/export workflows; no default full-dataset rendering added | No export/business-rule changes; not a claim that all import/export journeys were rerun |
| Registered Customers | User-scoped Owner query and account listing with skip/limit 20, application counts | Source inspection only in this task |
| Loan / Insurance Management | Existing paginated repositories, names hydration, counts and lazy missing-case synchronisation | Endpoint parity/performance regression fixture; not 10,000-record UI measurements for these modules |
| Referral Partners | Existing repository skip/limit and separate layout requests | Source inspection only |
| Google Reviews | User-scoped feedback query, skip/limit/count, separate overview aggregations | Source inspection only |
| Invoices | Existing server pagination and separate PDF loading | Source inspection only |
| Dev Tracker | Server pagination, stage lookups and separate history loading | Source inspection only |
| Dashboard employee report | Login-landing trace reached `dashboard/performance.py:employee_performance`, a union of authorized reporting and ownership plans | The 10,000-record report was separately reproduced with its actual 20-second deadline and times out. A prefix-sharing experiment did not establish an improvement and was reverted. This is not counted as a passing list-page check |

No unrelated module was rewritten to improve a measurement. This table deliberately
distinguishes inspected paths from tested workflows; it does not certify the whole CRM.

## Remaining constraints

- The two-second 10,000-record target is not met. Live ownership/identity joins,
  complete eligibility checks and exact grouping/counts still scale with the cohort.
  Pagination cannot safely be moved ahead of these checks merely to reach a target.
- Existing employee Daily browsing rejects more than 2,000 assigned migrated loan
  cases in its legacy case-scope path. That pre-existing policy/cap was not changed.
  The direct-application scale fixture does not validate that separate scenario.
- The production frontend bundle remains large; Vite reports its existing chunk
  warning. No unrelated dependency or bundle architecture changes were made.
- Existing Daily export explicitly rejects more than 500 rows and asks for narrower
  filters. That existing safeguard remains unchanged; this task does not provide
  a new unlimited 10,000-row export or silently truncate an export.
- Tenant/employee isolation is preserved through the existing database and scope
  architecture; these local tests do not establish a deployment-wide multi-tenant
  security certification.
- No production root cause, production index presence, true cold-disk performance,
  WAN latency, or production CPU/memory figures are claimed.

## Functional and quality validation

The groups below overlap; their counts must not be added together as distinct tests.

| Check | Observed result |
|---|---|
| Performance stabilisation, endpoint HEAD parity, reassignment visibility, employee transfers and intake/move regressions | 56 passed, 1 opt-in browser test skipped; 255.43 s |
| Existing Daily Operations, re-eligible and multi-bank tests | 47 passed; 88.13 s; covers history, validation, filtering, permissions, status transitions, imports and exports |
| Loading contracts plus existing Dashboard analytics suite | All 30 distinct checks verified across the final review and focused rerun; includes exact HEAD parity, mixed-workflow report totals and the private two-scan badge plan |
| Original non-empty financial badge and count-API permission scenarios | 2 passed in the final focused run; all six counts retain their existing authorized predicates |
| Ownership lookup execution-plan check | Passed; 1,000 canonical identities resolved correctly using existing indexes; no foreign collection scans |
| Full 10,000-application pagination traversal | Passed; 554.67 s. Owner reached 10,000 unique application IDs on each page; Employee reached exactly 3,334 on each. All far-end mobile/name searches matched correctly |
| Final frontend component tests | 102 passed across 11 files; 11.87 s. Includes record-first requests, deferred choices, independent retries and existing interactions |
| TypeScript | Passed after the final frontend changes |
| Full frontend ESLint | 0 errors, 8 existing Fast Refresh warnings |
| Production frontend build | Passed; existing large-chunk and third-party annotation warnings remain |
| Ruff over every changed Python source/test | Passed |
| Git whitespace check | Passed |

The originally selected broader contract run also exposed
`test_grouped_http_records_empty_pagination_filters_and_counts`: it expects two
groups after adding an application without `customer_id`, while the existing
unique-user profile fallback produces one. The trusted HEAD and current pipeline
both produce one in the new legacy-reference parity test. This conflicting
pre-existing assertion was not changed or weakened; it remains an outstanding
test-contract issue. The initial run reported 50 passed, 1 failed, 1 skipped.

The all-scales API/browser experiment completed all list journeys, but its combined
pytest result was **3 passed, 1 failed** because the separate 10,000-record
Dashboard employee report timed out. A separate Dashboard prefix-sharing variant
also failed at the unchanged 20-second product deadline, including a 5,000-record
run in the following day's environment. That variant was reverted because no
latency improvement was established; its mixed-workflow metric-parity test remains.
The failure is not hidden by increasing a timeout or reporting three successful
scales as complete CRM acceptance. Dashboard performance code remains at HEAD.

The skipped intake browser journey is an existing explicit opt-in test; it is not
included in the passing browser-loading claim. Backend intake/move regressions did
run. The new browser loading harness checks the real lists but does not claim to
exercise every mutating CRM action or every other module end to end.

The filter-choice component assertion was changed from an immediate lookup to an
awaited lookup because choices intentionally load after records. Its expected
labels and values remain exactly the same. A new timestamp parity test freezes
both implementations' clocks rather than ignoring the timestamp field.

## Reproduction

Use the existing project virtual environment, frontend dependencies, cached test
MongoDB binary and browser infrastructure. The fixture refuses remote database
connections and owns its MongoDB process. Redis remains the project's test double;
no production Redis or object storage is used.

From the repository root in PowerShell:

```powershell
$env:PYTHONPATH = 'backend;tests/api'
$env:AFS_PARTNER_MONGO_CHECK = '1'
$env:AFS_LOADING_SCALE = '1'
$env:AFS_LOADING_PHASE = 'before'  # trusted HEAD replay; no working-tree reset
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_loading_scale.py -q
```

For final measurements use a different phase name, then optionally set
`AFS_LOADING_BROWSER=1` and `AFS_LOADING_DASHBOARD=1`. Build the frontend before
browser checks. The browser uses fresh isolated contexts, the actual login/refresh
API, real local HTTP and the production frontend bundle. It opens the target list
directly, so Dashboard landing work does not contaminate list timing. All external
traffic is blocked or rewritten to the owned local API; no personal browser profile
is used. The browser journey does not use mocked API responses.

For the complete correctness traversal set `AFS_LOADING_VERIFY=1` and select
`tests/api/test_loading_scale.py::test_loading_scale[10000]`. Four read requests are
allowed concurrently during traversal; the separately recorded final-page/search
latencies are not the concurrent traversal throughput.

For the ownership component plan, set `AFS_LOADING_PROJECTION=1` and select
`tests/api/test_loading_scale.py::test_dashboard_ownership_loading_plan`. It uses
1,000 additional disposable identities, not the configured customer database.

Clear optional flags between distinct experiments. Do not set browser/Dashboard
flags for the original baseline replay. Never point these fixture tests at an
existing customer database. No product timeouts are increased: browser and optional
Dashboard checks use ordinary API behavior; only the separate latency samples have
the explicitly documented benchmark deadline.

## Before and after API measurements

Times are seconds, first / repeat. `deadline` means the aggregation exceeded the
explicit test-only 15-second limit, not a successful response. After values are
from the sequential `final` list run on 23 December. Subsequent Dashboard-only
changes do not change these record-list query plans. These are individual samples,
not p95 guarantees. The initial baseline used two workers; later runs used one.

| Cohort | Role | Page | Before first / repeat | After first / repeat |
|---:|---|---|---:|---:|
| 100 | owner | daily | 0.963 / 0.131 | 0.594 / 0.107 |
| 100 | owner | collection | 0.407 / 0.306 | 0.237 / 0.180 |
| 100 | employee | daily | 0.163 / 0.150 | 0.166 / 0.150 |
| 100 | employee | collection | 0.210 / 0.183 | 0.147 / 0.151 |
| 1,000 | owner | daily | 1.398 / 0.651 | 1.015 / 0.438 |
| 1,000 | owner | collection | 4.376 / 3.627 | 1.046 / 0.712 |
| 1,000 | employee | daily | 0.722 / 1.080 | 0.554 / 0.533 |
| 1,000 | employee | collection | 1.743 / 1.787 | 0.749 / 0.674 |
| 5,000 | owner | daily | 3.120 / 2.250 | 2.126 / 1.686 |
| 5,000 | owner | collection | deadline / deadline | 2.713 / 2.854 |
| 5,000 | employee | daily | 4.593 / 3.551 | 2.177 / 2.347 |
| 5,000 | employee | collection | deadline / deadline | 2.917 / 3.085 |
| 10,000 | owner | daily | 4.930 / 4.771 | 3.493 / 3.249 |
| 10,000 | owner | collection | deadline / deadline | 5.565 / 5.495 |
| 10,000 | employee | daily | 6.352 / 6.037 | 4.443 / 4.420 |
| 10,000 | employee | collection | deadline / deadline | 6.718 / 6.861 |

Owner Document Collection at 1,000 records changed from 4.376 s to 1.046 s
(76.1% lower in these samples); Employee changed from 1.743 s to 0.749 s
(57.0% lower). No percentage speedup is calculated against censored deadlines.
These observations include both query changes and the proposed index in the
isolated DB; production has not received that index.

Daily API times varied between runs. Its ordinary record/presentation query was
preserved for correctness, so the raw API difference alone is not evidence of a
record-query speedup. Its concrete improvements are fewer badge scans and keeping
that work off the initial record request. The 10,000-record target remains unmet.

The 200-item Owner payloads remained unchanged at 1,000 records: Daily 313,806 bytes
and Document Collection 138,498 bytes. At 10,000 records they were 313,813 and
138,499 bytes. Document Collection uses two aggregates (selection/count and page
decoration) instead of one monolithic aggregate. These are aggregate counts, not
all MongoDB wire commands. Explain files cover selection/count; they do not claim
to measure every auth, permission or page-hydration read.

## Real browser measurements

Production build, local Chrome, fresh role-isolated contexts, local HTTP, no CPU or
WAN throttling. `first` is direct first navigation within that role context;
Document Collection follows Daily in that context. `repeat` is a hard navigation
with warm browser assets but real API calls. This is not a true cold-disk test.
The timing starts before navigation. Layout is heading availability; record timing
requires a successful API response and real table cells. Rendering overhead runs
through two animation frames after response processing; it is not a React-only CPU
profiler measurement. Request timing includes the local browser interception/proxy.

| Cohort | Role | Page | Layout | Main request starts | Main request | Records visible first / repeat | Render after response |
|---:|---|---|---:|---:|---:|---:|---:|
| 100 | owner | daily | 0.524 | 0.499 | 0.533 | 1.161 / 0.582 | 0.177 |
| 100 | owner | collection | 0.342 | 0.342 | 0.466 | 0.945 / 0.711 | 0.144 |
| 100 | employee | daily | 0.663 | 0.604 | 0.165 | 0.837 / 0.548 | 0.079 |
| 100 | employee | collection | 0.420 | 0.338 | 0.208 | 0.619 / 0.597 | 0.078 |
| 1,000 | owner | daily | 0.598 | 0.576 | 0.966 | 1.756 / 1.411 | 0.267 |
| 1,000 | owner | collection | 0.427 | 0.415 | 1.306 | 2.154 / 1.365 | 0.444 |
| 1,000 | employee | daily | 0.490 | 0.462 | 0.595 | 1.239 / 1.289 | 0.180 |
| 1,000 | employee | collection | 0.425 | 0.362 | 0.844 | 1.559 / 1.286 | 0.351 |
| 5,000 | owner | daily | 0.545 | 0.510 | 2.849 | 3.748 / 2.167 | 0.453 |
| 5,000 | owner | collection | 0.373 | 0.371 | 3.335 | 3.941 / 3.388 | 0.239 |
| 5,000 | employee | daily | 0.517 | 0.493 | 2.234 | 2.983 / 2.796 | 0.258 |
| 5,000 | employee | collection | 0.402 | 0.348 | 3.129 | 3.723 / 3.356 | 0.249 |
| 10,000 | owner | daily | 0.576 | 0.517 | 4.113 | 4.866 / 3.623 | 0.293 |
| 10,000 | owner | collection | 0.478 | 0.459 | 6.006 | 6.697 / 6.016 | 0.236 |
| 10,000 | employee | daily | 0.503 | 0.484 | 4.839 | 5.529 / 4.747 | 0.226 |
| 10,000 | employee | collection | 0.487 | 0.416 | 6.501 | 7.171 / 7.832 | 0.253 |

All times above are seconds. These measurements do not establish that both pages
meet two seconds at every size: several browser samples exceed the target even at
1,000 records, and large cohorts clearly exceed it. The full page is not labelled
loaded merely because its heading is available.

| Cohort | Role | Page | Rows | Matching total | API calls first / repeat | Payload KiB | JS heap MiB | Renderer task seconds |
|---:|---|---|---:|---:|---:|---:|---:|---:|
| 100 | owner | daily | 100 | 100 | 12 / 12 | 153.4 | 10.4 | 0.495 |
| 100 | owner | collection | 100 | 100 | 12 / 12 | 67.7 | 28.6 | 0.334 |
| 100 | employee | daily | 34 | 34 | 14 / 14 | 52.3 | 7.6 | 0.409 |
| 100 | employee | collection | 34 | 34 | 15 / 16 | 23.0 | 21.7 | 0.240 |
| 1,000 | owner | daily | 200 | 1,000 | 13 / 13 | 306.5 | 10.1 | 0.602 |
| 1,000 | owner | collection | 200 | 1,000 | 13 / 13 | 135.3 | 38.3 | 0.656 |
| 1,000 | employee | daily | 200 | 334 | 15 / 15 | 306.4 | 9.7 | 0.478 |
| 1,000 | employee | collection | 200 | 334 | 16 / 16 | 135.3 | 38.9 | 0.530 |
| 5,000 | owner | daily | 200 | 5,000 | 14 / 13 | 306.5 | 10.1 | 0.743 |
| 5,000 | owner | collection | 200 | 5,000 | 13 / 13 | 135.3 | 38.2 | 0.467 |
| 5,000 | employee | daily | 200 | 1,667 | 16 / 17 | 306.4 | 9.8 | 0.560 |
| 5,000 | employee | collection | 200 | 1,667 | 16 / 17 | 135.3 | 38.9 | 0.417 |
| 10,000 | owner | daily | 200 | 10,000 | 14 / 15 | 306.5 | 10.1 | 0.646 |
| 10,000 | owner | collection | 200 | 10,000 | 18 / 18 | 135.3 | 38.5 | 0.525 |
| 10,000 | employee | daily | 200 | 3,334 | 18 / 18 | 306.4 | 9.7 | 0.504 |
| 10,000 | employee | collection | 200 | 3,334 | 16 / 22 | 135.3 | 38.9 | 0.480 |

Heap is Chrome's reported JS heap, not total browser RSS or server memory. Task
seconds are Chrome's renderer metric, not machine CPU utilisation. Row payloads
stay bounded by pagination instead of rendering all 10,000 records. The full API
path/status/start/duration arrays are retained in each JSON artifact. Mobile,
tablet and desktop checks used widths 390, 768 and 1366; they are viewport tests,
not measurements on physical phones. Screenshots are under `loading-scale/browser`.
All recorded list/loading API responses succeeded; no background 5xx response is
silently treated as a passing list journey.

### Return to Daily with its existing SPA cache

| Cohort | Owner visible rows | Employee visible rows | API calls on return Owner / Employee |
|---:|---:|---:|---:|
| 100 | 0.177 | 0.124 | 0 / 3 |
| 1,000 | 0.412 | 0.219 | 1 / 1 |
| 5,000 | 0.239 | 0.156 | 1 / 2 |
| 10,000 | 0.240 | 0.219 | 1 / 1 |

Times are seconds. This uses the existing user-scoped cache; no synthetic cached
response or new cross-user cache was installed. Some returns include secondary
requests, as shown, rather than falsely claiming every return is request-free.

## Complete-dataset access evidence

The verification traversed every page, comparing actual application IDs with the
seeded permitted set, then searched the far end by mobile and uppercase partial
name. Counts below refer to applications represented by customer rows.

| Role | Page | Unique applications | Last-page seconds | Mobile / name search seconds |
|---|---|---:|---:|---:|
| owner | daily | 10,000 | 5.913 | 6.722 / 6.068 |
| owner | collection | 10,000 | 9.725 | 11.630 / 10.363 |
| employee | daily | 3,334 | 7.707 | 6.771 / 8.481 |
| employee | collection | 3,334 | 7.031 | 6.612 / 7.212 |

No missing or duplicate IDs were found. Search was not limited to the first 200
records. These correctness-run latencies also show that subsequent-page and search
speed targets are still unmet; the traversal is not presented as a fast-navigation
claim. Separate small-fixture parity tests cover advanced filters, several
applications in one customer group, historical identities, permissions and actions.

## Dashboard follow-up and retained limits

The list-only browser journeys succeeded at all four sizes. The combined benchmark
also independently exercised Dashboard analytics and employee reporting, with the
normal API's deadlines rather than the benchmark's 15-second bound.

| Cohort | Analytics API seconds | Employee report seconds / result |
|---:|---:|---:|
| 100 | 0.183 | 0.518 / HTTP 200 |
| 1,000 | 1.008 | 4.133 / HTTP 200 |
| 5,000 | 5.714 | 20.152 / HTTP 200 |
| 10,000 | 9.303 | 20.534 / timeout |

A compatible-prefix sharing experiment for the employee report preserved its
metrics in regression tests but still hit the 20-second product deadline at
10,000 records. A following-day 5,000-record experiment also timed out. Different
runtime conditions prevent treating that cross-day comparison as a causal
regression or improvement. The variant was **reverted**, its structural scan-count
assertion was discarded with the variant, and the complete metric/visibility parity
test was retained. No pre-existing test assertion was removed. The retained change
in `dashboard/analytics.py` only avoids display joins for count-only Document
Collection reporting; its decorated drill-down response is compared with HEAD.

### Actual ownership projection plan

A separate component benchmark resolved 1,000 canonical customer identities using
the unchanged Dashboard ownership projection. It returned exactly the expected
owner and count. This is a component measurement, not full Dashboard latency.

| Foreign lookup | Collection scans | Documents examined | Keys examined | Indexes | Cumulative estimate ms |
|---|---:|---:|---:|---|---:|
| customers | 0 | 1,000 | 1,000 | _id_ | 448 |
| users | 0 | 1,000 | 1,000 | _id_ | 832 |
| applications | 0 | 1,000 | 2,000 | customer_id_1, user_id_1 | 1704 |
| leads | 0 | 0 | 0 | No matching rows | 2025 |
| application_workflows | 0 | 0 | 0 | No matching rows | 2242 |

Measured projection aggregate: **1.947 s**; explain command: 2.246 s. Stage estimates are cumulative and must not be added.
The plan already uses the existing `_id`, `customer_id` and `user_id` indexes;
no foreign collection scan was observed. There is no evidence here for proposing
another ownership index or assuming a missing-index cause. This measurement also
shows why an indexed query is not necessarily a fast complete live graph report.

Further work remains on the live ownership/reporting path. Assignment, conflicting
identity, transfer exceptions and permission checks were not bypassed to make a
benchmark pass. No speculative ownership fast path, cross-user cache, increased
product timeout or production backfill is part of this change.

The two-second 10,000-record target, fast large-dataset filtered/pagination requests,
and large-cohort Dashboard employee reporting remain **open acceptance items**.
Production's reported exact delays remain unverified. The work is ready for code
review as measured targeted improvements, not a declaration of complete performance
stabilisation or authorization to deploy.
