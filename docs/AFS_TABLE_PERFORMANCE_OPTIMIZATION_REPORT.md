# AFS CRM — Table loading performance optimisation

Date: 24 December 2026. Baseline: `27707d9`.

## Acceptance status

The user deferred 10,000-record testing on 24 December 2026. Required scale validation is now 100, 1,000 and 5,000 records. Future 10,000-record runs require the explicit test opt-in `AFS_TABLE_10000=1`; they are not a completion gate. Any previously collected 10,000-record results are optional reference evidence only.

**The universal three-second target is not established.** Safe read-path and frontend request improvements are implemented. Workflow/correctness checks pass, but large-data timings exceed three seconds on some paths. This report must not be read as a production latency guarantee. Final benchmark tables and browser results are collected below when the runs finish.

The user subsequently authorised backend optimisation while retaining every existing workflow and requiring Employee as well as Owner coverage. No production database, production indexes, deployed configuration or services were accessed or changed. All database writes in this investigation are disposable synthetic test setup or temporary import previews. No commit, push or deployment was performed.

## Investigated pages and loading lifecycle

Document Collection uses `/leads/document-collection/grouped`, independent filter choices, bounded child application pages and existing transfer eligibility reads. It defaults to 200 customer rows and 25 expanded application rows. Initial records remain prioritised before filter choices.

Daily normal, re-eligible, disburse, top-up and rejected views use the existing `/daily-operations/follow-ups` endpoint with their original workflow/customer-view parameters. The original 200-row default is retained. Secondary badge counts remain deferred until the initial records settle. Search, filters, lookups, status options, selection and mutations retain their original API contracts.

Loan Progress Tracking uses the existing CRM-plus-manual projection. Employee Login & Logout retains the current business-month attendance projection. Inquiry or Issue retains its existing assigned/created-by scope. These pages retain their original 20-row defaults. Transferred uses the same shared read model in Leads and Daily Update, retaining its 25-row page size, immediate-assignment lifecycle and existing save-to-accept workflow.

Import & Export Centre has no initial record-list endpoint. Its table appears after validation/preview; existing limits and confirmation workflow remain unchanged. The browser benchmark uses a real CSV preview without confirming an import.

The investigation followed page effects/query keys through the typed HTTP client, authentication/dependency resolution, service/repository plans, MongoDB aggregation, response serialisation and frontend rendering. No authentication or authorisation implementation was changed.

## Confirmed local findings

1. Document Collection joins follow-ups through string `application_id`. The ordinary `application_oid` index cannot satisfy that distinct key. An existing explicit deployment-tool definition already proposes `perf_followup_application_string`; it is not installed automatically. The no-index baseline explain examined **25,000,000 follow-up documents for 5,000 applications**. Large Document Collection requests exceeded the test's 15-second query deadline. This is confirmed locally, not proof of which indexes exist in production.
2. Daily search issued a request for each keystroke. Query keys already isolate users and filters, but obsolete requests were not consuming React Query's cancellation signal. Document Collection and Transferred ignored old results through effect guards but did not cancel their browser transport.
3. Daily workflow predicates were applied after ownership/identity joins even where they depend only on unchanged row-local fields. The original status/date projection must run first; ownership-dependent predicates must remain after joins.
4. Grouped Daily list totals constructed another full sorted row/workspace grouping solely to count identity keys. Dashboard adapters also consume the original count-plan shape, so that path cannot be replaced indiscriminately. An existing parity test detected this dependency during development; it remains protected in the final code.
5. Transferred performed follow-up, product and employee display joins over the complete permitted cohort even where no filter referenced them. Its source/placement/access joins genuinely determine membership and cannot be paginated away.
6. Loan Progress Tracking fetched independent CRM and manual read sources sequentially before applying the unchanged merge/sort/page logic.

The exact live cause of the supplied loading screenshots remains **unverified**. No production trace, live execution plan, network capture or infrastructure inspection was obtained. Screenshots alone cannot distinguish query latency, contention, proxy/network delay or client work.

## Implemented changes

### Backend: reads only

- Daily keeps the complete final query and all live Employee/identity checks. It also applies the identical row-local workflow/re-eligibility predicates after status projection and before expensive joins. No ownership predicate is moved ahead of its required joins.
- Ordinary grouped Daily list totals group only on the original identity expression. The displayed row/workspaces, financial totals, statuses and breakdowns remain unchanged. Existing count-plan consumers retain their full shape; the existing private badge path remains supported.
- Document Collection applies unchanged product/category/application-status/created-date filters after union branches establish their original values and before metadata joins. Original eligibility, ownership, search and final filter predicates remain in place before grouping and pagination.
- The Document Collection follow-up join projects only its required placement/filter metadata: deletion flag, history sources, status, employee, dates and banks. Full comments, financial payloads and history snapshots are not copied into every intermediate application row. The underlying records and their detail/history endpoints are unchanged.
- Transferred defers `daily`, `product` and `employee` display joins into the selected page's facet only when no search/filter needs those aliases. A search keeps the complete follow-up join; loan-type and Employee-name filters retain their respective joins before pagination. For active work, the existing immutable recipient and state predicates also run before source joins. The original final live-placement checks remain; historical/sent work is not removed from the history mode. Access, placement, current source assignment, sort and full total checks remain over the complete cohort.
- Progress fetches its two independent read sources concurrently and retains their original merge, sorting, limits, permissions and financial calculations.

### Frontend

- Daily search and free-text Employee/bank/loan-type/Progress-stage filters update their inputs/URL immediately, wait 300 ms for typing to settle before starting a read, and preserve all simultaneous filter changes. Secondary badge/lookup reads do not start ahead of the first page. A form opened sooner can still enable its existing shared lookup query. This is request scheduling, not delayed display of fake data.
- React Query receives and passes its AbortSignal to the existing list request. Changing a key or unmounting cancels obsolete browser reads.
- Document Collection cancels its obsolete parent, expanded-child and option requests while retaining existing late-response guards, retries and independent loading errors.
- Transferred cancels obsolete reads and tags results with their exact request scope. Rows and pagination totals from a different filter are not displayed under a new filter. Its existing debounce/polling intervals, controls and event handlers remain unchanged.
- No shared response cache was added, no permission-sensitive cache was broadened and no placeholder rows/counts were introduced. Browser cancellation does not claim to cancel a MongoDB operation already executing on the server.

## Files changed

| File | Purpose |
|---|---|
| `backend/app/features/daily_operations/service.py` | Early row-local workflow predicates and lighter ordinary grouped totals, preserving Dashboard/count consumers. |
| `backend/app/features/daily_operations/views.py` | Concurrent independent Progress read sources. |
| `backend/app/features/leads/document_collection.py` | Early immutable filters and narrow joined follow-up metadata. |
| `backend/app/features/employee_transfers/views.py` | Conditional page-only display hydration. |
| `frontend/src/shared/useDebouncedValue.ts` | Cancellable typing debounce. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Search scheduling, cancellation and accurate pending state. |
| `frontend/src/features/daily_operations/api.ts` | Optional transport AbortSignal; HTTP paths/parameters unchanged. |
| `frontend/src/features/daily_operations/DailyOperations.test.tsx` | Debounce/cancellation/late-response regression; original payload assertions retained. |
| `frontend/src/features/daily_operations/DailyUpdateLayout.test.tsx` | Existing route/filter assertions additionally require cancellation support. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Cancel obsolete collection/child/options reads. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.test.tsx` | Existing exact URL assertions retain their filters and additionally check signals. |
| `frontend/src/features/employee_transfers/TransferredPage.tsx` | Cancellation and exact-scope row/total presentation. |
| `frontend/src/features/employee_transfers/Transfers.test.tsx` | Scope/cancellation regression and existing shared-query assertions. |
| `tests/api/test_table_performance.py` | Repeatable owned-MongoDB API/browser fixtures and all-actor matrix. |
| `tests/api/test_table_read_contracts.py` | Exact trusted-HEAD response parity for Owner and every fixture Employee, workflow, page and transfer filter. |
| `tests/api/test_table_index_plans.py` | Actual transfer search explain and index trial, with unchanged-response assertions. |
| `tests/api/test_table_attendance_scale.py` | Separate historical attendance-volume tests. |
| `tests/api/table_browser_support.py` | Owned local API/UI browser runner with guaranteed process cleanup. |
| `frontend/scripts/table-performance-browser.mjs` | Real API/browser timings, cold/warm navigation, controls, parsing and row paint. |
| `docs/AFS_TABLE_PERFORMANCE_OPTIMIZATION_REPORT.md` | Consolidated evidence and limitations. |

No table columns, styles, form fields, actions, financial formulas, model/schema definitions, application writes, permission grants, role mappings, assignment rules, registration, OTP or login workflows were changed. Test permission grants exist only inside the temporary fixture database. The generated TypeScript build-info file is restored after validation.

## Benchmark method and scope

The tests start their own MongoDB replica-set process on a random loopback port with a temporary database directory. FastAPI uses fixture database/Redis dependency overrides. No configured application database is used. Synthetic IDs and mobiles are never inserted into a real CRM installation.

The main matrix creates 100, 1,000, 5,000 and 10,000 applications/customers/identities, plus the same number of manual progress entries, issues and transfer records. Follow-ups contain **twice** the nominal size: application workspaces plus independent transferred workspaces. Statuses include normal, re-eligible, rejected and complete dummy disbursement/top-up data. Three separate Employees receive disjoint fixture ownership. The main attendance fixture has three current-day projections; a separate test stresses 100–10,000 historical attendance days while preserving the naturally month-bounded view.

Each of ten list read paths is measured for Owner and all three Employees: first request, repeat request, search, filter and page 2. That is 200 samples per size, 800 per implementation phase. Genuine empty search/page results are identified by their actual row counts, not presented as first-real-row passes. Results assert successful responses, within-page ID uniqueness, Employee ownership, and Owner totals equalling the sum of disjoint Employee totals. Small mixed-data contract tests also compare complete response bodies, including pages and financial totals, with trusted HEAD.

Baseline implementations are loaded from trusted local HEAD into the test process without altering the working tree. The same reviewed string-reference index is present in both sides of the broad comparison. The separate original no-index scale run establishes that missing-index effect independently. One long baseline run outlived a pre-issued test session; the missing Employee samples were resumed with a fresh login over equivalent synthetic data. The runner now authenticates just before each actor starts, without changing session lifetimes.

API timing includes real authentication, permission checks, service/repository work, MongoDB and serialisation through ASGI; it excludes production TLS/proxy/network costs. Command monitoring records only read command names/durations, never query values, credentials or connection strings. Driver command time is cumulative and includes local transport; concurrent reads may overlap, so it is not subtracted from wall time as if it were a pure exclusive database duration. Execution plans provide the separate database-stage evidence.

Browser requests are forwarded unchanged to that real local API. No API response data is mocked. The browser records resource request start, response start/end, JSON parsing and real table paint. Cold browser navigation clears the HTTP cache; warm navigation repeats it. SPA switches exercise the existing controls. Import timing is a real validation preview, without confirmation/persistence. Empty pages are flagged separately. Production hardware, concurrency and true cold MongoDB/disk caches have not been replicated; the local workstation also ran validation jobs during parts of baseline collection. Raw before/after samples are evidence, not a controlled production speed-up guarantee.

## Measurements and validation

Final tables are pending completion of the running API/browser matrix. Workspace-local raw evidence is under `frontend/node_modules/.cache/table-performance/`:

- `before/` and `after/`: initial scale/index trial data.
- `matrix/before-*.json`, `matrix/after-*.json`: real API timings and scope checks.
- `browser/*.json`: real browser navigation/control/paint timings.
- `attendance-*.json`: historical attendance scale samples.
- `index-plans.json`: actual transfer search explains.
- `frontend-results.json`, `frontend*.log`, `types*.log`, `lint*.log`, `build*.log`, `ruff.log` and backend test logs.

Completed checks so far: 113 relevant frontend tests; TypeScript; ESLint with zero errors/eight existing warnings; production build; Ruff; 45 ownership/reassignment/count regressions; 15 transfer/full-response contract regressions; four historical attendance scale cases; and the real-browser smoke test. Final new regression counts and complete browser results will be recorded after collection. Existing assertions were not removed or suppressed.

## Index review and deployment requirements

`backend/app/features/customer/performance_indexes.py` already defines the non-unique `daily_follow_ups(application_id)` index and checks equivalent existing key patterns before creation. No new production index definition or automatic startup index installation is added in this task. The test fixture applies this existing proposal only to its temporary database.

An additional `lead_id` index was tried on a disposable transfer-search dataset. Explain did not show a useful plan improvement for that case, so it is **not** proposed or added to deployment configuration.

Before production deployment, an authorised operator should review existing index definitions and actual query plans, confirm backup/operational procedures, and separately approve any index operation. The existing tool's `--plan` is the review step; `--apply perf_followup_application_string` is an explicit mutation requiring that separate approval. Neither command was run against an installation during this task. Code deployment and any approved index operation remain the user's responsibility.

## Remaining limitations

Full-cohort live ownership, deletion, placement, search and exact totals still require real relational checks. They are not bypassed to force a timing pass. Where search/filter membership needs a joined alias, its join remains before pagination. Large data can therefore remain database-bound despite small rendered pages. Progress also retains its existing 2,000-row merged-window guard; this task does not change that workflow limit.

The three-second production target, production execution plans, concurrent real-user load, every possible production data distribution and complete 10,000-record browser traversal remain unverified. The broad Progress scale data exercises its manual source; existing regressions cover its CRM-linked source, but the matrix is not a 10,000-CRM-case stress proof. Import files remain limited by the existing 500-row/5 MB policy rather than being relabelled as a 10,000-row preview.

The inspected collections/read paths do not carry a tenant/organisation discriminator. Tests verify the existing installation's authentication, forced Employee visibility and Owner access; they are not a new multi-tenant architecture or a cross-database tenant-isolation proof. Database dependency overrides and loopback-only browser forwarding isolate the test installation.

No production/customer data has been read, deleted, backfilled or modified. No production indexes, schema changes, migrations, configuration changes or service restarts were performed. No commit, push or deployment was performed.
