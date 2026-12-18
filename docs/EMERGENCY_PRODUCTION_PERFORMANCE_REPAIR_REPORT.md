# Emergency production performance stabilization

Status: local repair batch implemented and validated, with the pre-existing audit-test exception documented below. No production access, production data reads/writes, deployment, service restart, commit or push. The reported production incident is **not verified resolved**; deployment and live validation remain the Owner's actions after report/backup review.

## Confirmed code findings

1. Customer/application/workflow list comprehensions awaited ownership lookups while consuming live MongoDB cursors. With a remote database this introduces per-row round trips while the source cursor remains open. This is a confirmed cursor-lifetime hazard and N+1 pattern; it is not proof of the specific production code-43 event.
2. Employee ownership scope resolved each candidate individually, repeatedly for counts/statuses. It also enumerated all users with another registration owner. New reads resolve narrow ownership fields in batches of 100 and restrict the negative-owner query to relevant orphan identities. GET scope results are reused only within the same request/database/employee and copied before reuse; POSTs do not use this cache.
3. Leads counts built up to 1,000 full application display models and related customer/product/employee maps merely to count Document Collection. A count-only aggregation now applies the same loan/status/leadless/customer/ownership predicates and excludes cases already moved to Loan Management. It does not apply a silent 1,000-record count cap.
4. Loan/insurance lazy case synchronization loaded every existing case ID and enriched the first 1,000 submitted applications on each list/count GET. It now selects only missing cases using the indexed application-ID relationship, processes 100 at a time in stable `_id` order, and closes the cursor before creating cases. Cases in Bin remain excluded from recreation. No case lifecycle or assignment write rules were replaced.
5. Loan/insurance status tabs ran separate count queries per status. One grouped status query now returns the same named counts; loan top-up eligibility retains its existing separate predicate.
6. Document Collection and Daily Follow-up had per-row source/ownership enrichment. They now batch related sources, owner resolution, employee names and application references. Daily customer grouping, underlying application histories, all related application references and finance-specific workspaces remain separate and intact.
7. Transfer eligibility resolved the same graph rules with several database calls for each selected record. A bounded read snapshot feeds the existing graph validator without duplicating its business rules. Transfer creation still revalidates live state in its original transaction. The frontend debounces transient row registration/StrictMode mounts by 150 ms and shows an eligibility error/retry action instead of implying success.
8. Dashboard disbursed totals used a client-side scan; the total is now aggregated in MongoDB using the same actual-amount/offered-amount fallback. Revenue-trend scans use narrow projected, closed keyset pages. Financial semantics and permission filters are preserved.
9. The Customer Portal dashboard loaded/enriched up to 200 complete applications merely to choose one primary application. It now reads only IDs/status for the same newest-200 selection window and hydrates only the chosen application. Latest-submitted preference, draft fallback, total counts, document checks, timeline and financial visibility remain unchanged.
10. Loan and insurance name enrichment fetched the first 1,000 Customers and hundreds of products/employees/Advisors regardless of the actual page. It now fetches only page-referenced IDs with name/channel projections. Advisor precedence and the existing default channel are retained; no unrelated Customer ownership graph is loaded merely to display a name.

## CursorNotFound: evidence and limits

The Owner subsequently supplied sanitized production failure paths:

- Loan Management: `loan_management/router.py:get_counts` → `loan_management/service.py:get_counts` → `_sync_new_cases` → `customer/ownership.py:find_many` (reported line 268). The failing statement awaited `_owned_model` for every document while iterating the applications cursor.
- Leads/Document Collection: `leads/router.py:get_lead_counts` → `leads/service.py:get_tab_counts` → `_lead_less_document_collection_items` → `customer/repository.py:search_and_filter` (reported line 200), failing in the same await-inside-cursor pattern.
- Reported production request times include Customer dashboard approximately **46.7 seconds** and Daily Follow-ups approximately **26 seconds**. These are supplied observations, not independently collected measurements.

This confirms the production **application failure locations** and read operations. The underlying MongoDB invalidation trigger (timeout, session expiry, failover, explicit server kill or other event) is still not established by those frames. No failed writes are inferred from these read exceptions. Production access remains expressly prohibited.

Confirmed correction: affected list pages are fully drained and closed **before** asynchronous enrichment. Necessary scans use fresh bounded `_id` keyset pages with narrow projections, no concurrent consumption and no blanket `no_cursor_timeout`. A code-43 failure retries only the current un-emitted page, once, with its original predicate/keyset. Persistent failures propagate instead of returning truncated success. A sanitized warning records collection/batch size, never query/customer content. No cursor TTL, Nginx timeout or connection-pool size was blindly increased.

Deterministic lost-cursor/cleanup tests and an actual killed cursor on a fixture-owned local MongoDB process validate this mechanism. These tests establish recovery correctness, not the production event's exact cause. Deployment alone cannot be claimed to resolve Atlas cursor invalidation from an unobserved failover or server/session event.

## Endpoint implementation map

All routes below are under `/api/v1`. Existing schemas, authorization, business filters and page sizes remain. List filters run before skip/limit/grouping; stable tie-breakers were added to repository pages.

| Endpoint | Service/query path | Main collections and work | Repair / remaining cost |
| --- | --- | --- | --- |
| `GET /dashboard` | DashboardService.get_dashboard → widget_providers | Catalog/layout/permission checks; per-widget leads, customers, applications, workflows, financial summaries | Aggregate disbursed sum; narrow closed trend pages. Existing widget permissions and refresh behavior preserved. |
| `GET /customers/me/dashboard` | CustomerService.get_portal_dashboard / _resolve_primary_application | Exact authenticated User; newest application selection, profile, messages, activity, documents, case/timeline and financial visibility | Skinny bounded selection and one hydrated primary application; existing counts and all authorization/visibility logic preserved. |
| `GET /dashboard/operations` | dashboard.operations.operational_summary | Leads cohort/status groups and 20-row employee facet; follow-up buckets, 10 priorities; Daily and application summaries | Benefits from count and batched Daily ownership changes. Existing summary aggregations remain. |
| `GET /leads/counts` | LeadService.get_tab_counts | Leads filters/counts plus leadless applications and workflow eligibility | Count-only Document Collection pipeline replaces display enrichment; request-local ownership scope reused. |
| Leads lists | LeadRepository.search_and_filter | Role/stage/source/product/employee filters, count, follow-up priority sort, skip/limit | Drain page, close cursor, batch ownership; stable `_id` tie-breaker. |
| `GET /leads/document-collection/grouped` | document_collection.pipeline/grouped | Scoped applications/leads/registered accounts, customer/product/source/workflow/document lookups, group/facet | Existing server pagination retained; per-row source/owner/name queries replaced. Correlated lookups/grouping still require workload review at Atlas scale. |
| `GET /leads/document-collection/filter-options` | document_collection.filter_options | Existing authorized scoped aggregates for distinct master choices | Reviewed; no speculative option cache or hidden cap added. |
| `GET /loan-cases`, `/loan-cases/counts` | LoanCaseService, ApplicationWorkflowRepository | Submitted-app legacy synchronization; loan/moved gate; actor/customer/status/employee match; sort/page; status totals | Missing-case anti-join, batch enrichment, grouped counts and request-local scope. Existing top-up predicate preserved. |
| `GET /insurance-cases`, `/insurance-cases/counts` | InsuranceCaseService, ApplicationWorkflowRepository | Same legacy sync architecture; employee creator/application visibility and separate Advisor identity | Missing-case anti-join and grouped counts; projected keysets for employee application IDs. Advisor assignment unchanged. |
| `GET /daily-operations/follow-ups` | DailyOperationsService.list_records, identity.resolve_rows | Actor/employee/date/status/search filters; joined identity; customer group/facet; 20-row default page | Batched owner/source/reference resolution. Existing app-level financial view/export remains. Related-reference payload can grow with applications per customer; it is not silently truncated. |
| `POST /leads/employee-transfers/eligibility` | Transfers.eligibility → original resolve validator | Up to 100 selected refs, bounded app/lead/case/workspace/customer/account/state reads | One narrow snapshot per bounded selection, same validation/error outcomes; creation uses live transactional checks. |

Query counts, payload sizes and exact measured before/after times are recorded by the endpoint benchmark and appended after validation. No production latency is inferred from local timings.

## Database access, resources and indexes

- The API already uses a process-reused **Motor AsyncIOMotorClient**, not synchronous PyMongo calls in async route code. PyMongo synchronous frames can appear underneath Motor. No driver migration was justified. Client initialization has the existing 5-second server-selection timeout and driver-default pool settings; no speculative increase on the 1.9 GB server.
- Installed local versions inspected: Motor 3.7.1, PyMongo 4.20.2 and FastAPI 0.140.0. Deployed versions were not inferred from local packages.
- New pages use 100 projected records and close before processing. Owner-resolution tests measure Python peak allocation; related reference outputs and employee ID predicates necessarily grow with matching records, without loading credential/form/document payloads.
- Existing unique application ID, business code, customer/user, mobile and request-key indexes remain untouched. Existing `_id`, application customer/user/employee and workflow application-ID indexes support joins.
- Four **manual, non-unique, additive** proposals: `perf_customer_owner` on `(primary_employee_id,is_deleted,_id)`; `perf_registration_owner` on `(registration_primary_employee_id,is_deleted,_id)`; `perf_submitted_case_sync` on `(status,product_category,is_deleted,_id)`; `perf_portal_messages` on `(recipient,is_deleted,created_at desc,_id)`. The last addresses the actual Customer dashboard recipient/count/recent-message query: existing communication history indexes cover queue ID, not recipient lookup/sort. No startup hook creates these indexes. The separate plan/apply tool checks equivalent patterns and name conflicts before a single explicitly selected creation. Each adds storage and write-maintenance overhead; none should be deployed without operator review of existing Atlas indexes and representative execution plans.
- Disposable explain evidence: 20 rows returned both ways; owner-ID projection changed from examining 1,500 docs / 1,500 keys to **0 docs / 20 keys**, with a covered index query. Final local execution times were 4 ms and 2 ms; this is not an Atlas build/latency prediction.
- Local free disk is checked before builds. No packages, new services, pool expansion, production log deletion, swap changes or server changes were introduced.

## Validation and outstanding conditions

Raw logs/JSON use ignored paths under `frontend/node_modules/.cache/performance-stabilization*` and `performance-*.log`. Completed runs below overlap; do not add counts as unique tests.

| Completed check | Result / artifact |
| --- | --- |
| Broad assignment, Daily identity/history, Document Collection HTTP, transfers, dashboard, loan visibility, KYC versions, coverage and Customer Portal regressions | **84 passed**, `performance-backend-confirm.log`. |
| Loan/insurance workflow and loan redesign suites | **39 passed, 1 pre-existing failure**, `performance-workflow-diagnosis.log`. No timeout stack dump was triggered; the isolated run progressed normally. |
| Final endpoint benchmark, real Mongo cursor/batching/ownership/index tests and loan visibility | **15 passed**, `performance-latest-evidence.log`. Full response parity with pre-repair HEAD was checked, including real numeric financial fields. |
| Final financial total guard, endpoint parity and dashboard regression | **15 passed**, `performance-financial-final.log`. Explicit actual-zero/fallback checks; malformed stored amounts produce an error instead of an understated successful total. |
| Page-only name projections and legacy Advisor precedence/default | **1 passed**, `performance-name-projections.log`. |
| Customer Portal recent-message index explain | **1 passed**, `performance-portal-index.log`. Same 5 results, docs examined 1,500 → 5; keys 0 → 5. Local execution time was 1 → 5 ms, so no latency gain is claimed for this small sample. |
| Full frontend suite, one worker | **808 passed / 140 files**, 389.18 s, `performance-frontend-full.log`. Includes debounce/error/retry tests. Existing jsdom canvas and deliberate mocked-error output is test-environment noise, not suppressed failures. |
| TypeScript `tsc -b --noEmit` | Passed, `performance-typecheck.log`. |
| ESLint | 0 errors, 8 pre-existing fast-refresh warnings, `performance-eslint.log`. |
| Ruff on every changed Python file; browser script syntax; whitespace | Passed. |
| Production Vite build | Passed, 17.50 s; existing Zod annotation and >500 kB chunk warnings remain. Main JS is about 1.79 MB / 476.51 kB gzip; unrelated route splitting was not introduced. |
| Read-only production-bundle browser with real local APIs | Passed at **390 / 768 / 1366 / 1920 px**: dashboard, Leads, Document Collection, Loan Management, Daily Follow-up. Zero page/console errors and zero API server errors. `performance-browser.log`; screenshots and per-width JSON under `performance-stabilization/browser/`. |

Cursor coverage includes multiple keyset pages, cleanup before processing, persistent failure propagation, retry of only an un-emitted page, concurrent independent request caches, a real fixture server `killCursors`/code-43 event, >1,000 missing-case selection without recreating a Bin case, legacy assignment conflicts/transfers, profile-pending identities and one-application hydration within the unchanged Portal selection window. All MongoDB modifications/forced cursor kills were confined to test-owned processes/data.

A complete backend cursor call-site inventory was generated by AST analysis: 567 `find_one`, 290 `find`, 68 `aggregate`, 189 `to_list` and 3 `batch_size` call sites, with 41 await/iteration review candidates. `cursor-inventory.json` is an inspection aid, not proof that every candidate is defective. It includes closed-batch loops and unrelated worker/write workflows; those were not speculatively rewritten. The confirmed production read stacks and affected endpoint compositions were prioritized.

An existing workflow audit assertion fails at `tests/api/test_workflow.py:617`: it expects a `workflow_case_reassigned` event after Customer-level reassignment. It was reproduced unchanged against an isolated archive of pre-repair HEAD (`performance-preexisting-audit-baseline.log`), proving it predates this repair. Performance work does not change assignment/audit semantics or weaken the assertion; this remains an explicitly reported existing test failure.

The exact production read failure paths are supported by the Owner's sanitized traceback. Atlas invalidation trigger/query statistics, failover/session details and real 1.9 GB EC2 resource impact remain unverified. No production load test was run. Full production incident closure is therefore not claimed.

Further limits: case synchronization retains the existing lazy creation workflow, now selecting only genuinely missing cases. Large historical gaps can still require many legitimate case creations and prolong a GET; selection now crosses the former 1,000-row cap rather than hiding later candidates. Review this existing write-on-read behavior and historical workload before rollout; this agent ran no production backfill. Grouped Document Collection still performs its existing joins/groups; very large Customer application-reference payloads and ownership predicates can grow with matching data. Larger staging/Atlas execution plans and p95 load measurements remain necessary. No global financial/user cache or cursor-timeout workaround was introduced.

## Exact changed files

| File | Reason |
| --- | --- |
| `backend/app/features/customer/ownership.py` | Batch ownership scopes and drain/close repository pages before enrichment; request-local GET reuse. |
| `backend/app/features/customer/ownership_reads.py` | Read-only bounded ownership graph resolver with narrow projections and legacy/transfer parity. |
| `backend/app/features/customer/performance_indexes.py` | Explicit plan/single-index apply utility; never called at startup. |
| `backend/app/features/customer/repository.py` | Closed page materialization and batched ownership, retaining existing filters and model fields. |
| `backend/app/features/customer/service.py` | Hydrate only the chosen Customer Portal primary application after narrow bounded selection. |
| `backend/app/features/daily_operations/identity.py` | Batch exact ownership/identity display resolution. |
| `backend/app/features/daily_operations/related_reads.py` | Read-only reference batching, retaining all references and Employee transfer scope. |
| `backend/app/features/daily_operations/service.py` | Attach related Customer application references in a bounded batch. |
| `backend/app/features/dashboard/widget_providers.py` | Aggregate actual disbursement sum and project/close revenue-trend pages. |
| `backend/app/features/employee_transfers/eligibility_reads.py` | Narrow read snapshot with original conflict checks and no per-record network fallback. |
| `backend/app/features/employee_transfers/service.py` | Feed a bounded snapshot into existing eligibility validation; no creation-path changes. |
| `backend/app/features/insurance_management/service.py` | Missing-case reads, grouped status counts and narrow employee scope scans; retain Advisor rules. |
| `backend/app/features/leads/document_collection.py` | Batch page source, ownership and employee-name reads without altering the grouping pipeline. |
| `backend/app/features/leads/repository.py` | Batched list enrichment and deterministic follow-up/list tie-breaking. |
| `backend/app/features/leads/service.py` | Count-only Document Collection eligibility pipeline rather than display-model enrichment. |
| `backend/app/features/loan_management/service.py` | Reuse missing-case reads and grouped status counts with unchanged loan/top-up gates. |
| `backend/app/features/workflow_engine/repository.py` | Batched workflow list ownership and grouped status counts. |
| `backend/app/features/workflow_engine/sync_reads.py` | Select only missing legacy cases in closed keyset pages; preserve Bin and effective employee. |
| `backend/app/main.py` | Register request-local ownership scope middleware. |
| `backend/app/middleware/read_scope.py` | GET-only request/database/employee-scoped work reuse, reset at request end. |
| `backend/app/shared/bounded_reads.py` | Closed cursor pages, stable keysets/tie-breakers, one safe retry of an un-emitted failed page. |
| `docs/EMERGENCY_PRODUCTION_PERFORMANCE_REPAIR_REPORT.md` | Evidence, limitations, measurements, validation and operator deployment/rollback report. |
| `frontend/src/features/employee_transfers/TransferTools.tsx` | Debounce row registration eligibility calls; expose real error and retry. |
| `frontend/src/features/employee_transfers/Transfers.test.tsx` | Verify coalesced registrations, errors, retries and preserved transfer actions. |
| `scripts/performance-stabilization-ui-check.mjs` | Read-only production-bundle browser page loading/console/server-error checks. |
| `tests/api/test_performance_browser.py` | Disposable MongoDB/API performance, result parity, cursor recovery and business/security regression checks. |
| `tests/api/test_performance_endpoints.py` | Disposable MongoDB/API performance, result parity, cursor recovery and business/security regression checks. |
| `tests/api/test_performance_stabilization.py` | Disposable MongoDB/API performance, result parity, cursor recovery and business/security regression checks. |

## Local endpoint measurements

Fixture: 80 Customers, 240 applications, 160 existing cases and 240 follow-up workspaces; page size 20. All response data matched pre-repair HEAD `cbd6dd0` for the measured, explicitly sorted requests. HTTP responses were measured through ASGI with real authentication/authorization and disposable MongoDB. Read calls count application-level find/find_one/aggregate/count/distinct invocations, not wire getMore commands.

This is one sequential local before/after sample, with baseline first; warm-up, Python imports, local scheduling and Mongo cache order affect wall-clock differences. It is not an Atlas/EC2 capacity test or a p95 measurement. No current result is a post-deployment production observation.

| Role / route | Before ms | After ms | Before read calls | After read calls | Response bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| owner `/dashboard` | 55.75 | 36.49 | 12 | 12 | 1144 |
| owner `/dashboard/operations` | 1918.86 | 306.58 | 776 | 53 | 2403 |
| owner `/leads/counts` | 1700.81 | 68.46 | 742 | 18 | 125 |
| owner `/leads/document-collection/grouped?page_size=20` | 999.46 | 535.55 | 66 | 10 | 13175 |
| owner `/loan-cases/counts` | 380.13 | 33.65 | 180 | 8 | 292 |
| owner `/loan-cases?page_size=20&sort_by=created_at&sort_dir=desc` | 875.4 | 45.05 | 393 | 16 | 12058 |
| owner `/insurance-cases?page_size=20&sort_by=created_at&sort_dir=desc` | 749.42 | 45.59 | 333 | 12 | 10453 |
| owner `/daily-operations/follow-ups?customer_view=true&page_size=20` | 349.46 | 315.38 | 92 | 19 | 42503 |
| employee `/leads/employee-transfers/eligibility` | 200.17 | 63.98 | 86 | 14 | 4490 |
| employee `/leads/counts` | 3676.45 | 336.06 | 1592 | 44 | 126 |
| employee `/loan-cases?page_size=20&sort_by=created_at&sort_dir=desc` | 1097.97 | 324.42 | 567 | 38 | 12058 |
| employee `/daily-operations/follow-ups?customer_view=true&page_size=20` | 1001.57 | 561.64 | 447 | 40 | 42503 |
| customer `/customers/me/dashboard` | 115.18 | 169.91 | 41 | 38 | 1555 |

All sampled after times meet the stated local targets (counts <500 ms, normal lists <1 s, grouped/dashboard <2 s). These targets still need representative staging and production read-only observation. Document Collection remains dominated by its grouping/lookups; its round trips fell from 66 to 10 but the local wall-time improvement is modest. The small Customer dashboard sample has only three applications, so the separate 205-application selection test is the relevant proof that only one full application is now hydrated. No improvement is claimed where timings do not establish one.

Ownership-only fixture: 125 Customers / 375 applications, result parity with original per-record inspection; final measured 589.48 ms versus 134.77 ms, 11 batch find calls and 353,094 traced Python peak bytes. This excludes Motor/mongod/native allocator RSS and is not a whole-server memory estimate. Local workspace free space was 837.56 GiB; the isolated baseline archive uses 10.68 MiB. The supplied EC2 free-space/RAM figures were not independently measured or changed.

## Reproducing local checks

Use only disposable test infrastructure. These are the local commands used, not production test commands. Vitest uses the already installed cached Node 22; no dependency installation/lockfile change was needed.

```powershell
$env:PYTHONPATH='backend;tests/api'
$env:AFS_PARTNER_MONGO_CHECK='1'
$env:AFS_PERFORMANCE_BASELINE='1'
backend/.venv/Scripts/python.exe -m pytest tests/api/test_performance_endpoints.py tests/api/test_performance_stabilization.py --asyncio-mode=auto -q --tb=line

# Run the named broad regression files listed in the validation table separately.
# Original failing workflow assertion is retained; do not filter it to claim green.

cd frontend
node_modules/.cache/voice-node22/node.exe node_modules/vitest/vitest.mjs run --maxWorkers=1 --reporter=dot
node_modules/.cache/voice-node22/node.exe node_modules/typescript/bin/tsc -b --noEmit
node_modules/.cache/voice-node22/node.exe node_modules/eslint/bin/eslint.js .
node_modules/.cache/voice-node22/node.exe node_modules/vite/bin/vite.js build
cd ..
$env:AFS_PERFORMANCE_BROWSER_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest tests/api/test_performance_browser.py --asyncio-mode=auto -q --tb=line
```

The opt-in baseline loads **trusted local HEAD** service methods inside the dummy-data test, never production code over a connection. Baseline comparison uses explicit list sorts because the former unspecified order could depend on whichever index MongoDB chose. New default repository pages use `_id` ordering and explicit sorts retain their fields with an `_id` tie-breaker. Generated TypeScript incremental metadata was restored to its original bytes after validation.

## Owner-operated deployment procedure — not executed

**Gate:** review this report, the known existing audit-test failure, a secured/verified Atlas backup and restore point, the release artifact and existing startup hooks before approving deployment. This is not an instruction for the agent to access production. No destructive database migration is required.

Existing startup behavior needs operator review: `main.py:lifespan` already runs catalog/index installers, and `customer/indexes.py:_retire_pre_redesign_secure_links` contains legacy secure-link deletion/index cleanup. These hooks predate this repair and were not changed or run against production. Therefore a service restart cannot be represented as a purely read-only action. Review their expected effects under your existing release policy; do not assume the new index plan is the only startup database activity.

Build on the existing local/CI build machine, not the constrained EC2 instance. After the normal approved review, package the validated backend source and frontend build without `.env` or credentials:

```bash
# Build/release machine, from the reviewed repository root. Do not include .env.
tar --exclude='__pycache__' --exclude='*.pyc' -czf afs-performance-release.tar.gz backend/app frontend/dist
sha256sum afs-performance-release.tar.gz
```

The production filesystem root, existing virtualenv path, environment mechanism and listening port were not supplied or inspected. Set the following to the **verified existing deployment values**; the commands assume the normal `backend/app` + `frontend/dist` layout and existing Nginx static root. Use the existing release mechanism instead if that layout differs. Do not change service configuration, credentials or `.env` to fit these examples.

```bash
# On EC2, operator only, AFTER the gate above. No command in this section was run.
export AFS_RELEASE_ROOT='/verified/existing/afs-root'
export AFS_PYTHON='/verified/existing/venv/bin/python'
export AFS_RELEASE_ARCHIVE='/verified/upload/afs-performance-release.tar.gz'
export AFS_CODE_BACKUP='/verified/backup/afs-code-before-performance.tar.gz'
export AFS_BACKEND_PORT='8000'  # replace with the verified existing port

test -d "$AFS_RELEASE_ROOT/backend/app"
test -d "$AFS_RELEASE_ROOT/frontend/dist"
test -x "$AFS_PYTHON"
df -h "$AFS_RELEASE_ROOT"
free -m
sudo nginx -t
sudo systemctl is-active afs-crm-backend afs-crm-arq-worker nginx redis-server

# This is a CODE backup; the independently verified Atlas backup is also required.
tar -czf "$AFS_CODE_BACKUP" -C "$AFS_RELEASE_ROOT" backend/app frontend/dist
sha256sum "$AFS_CODE_BACKUP" "$AFS_RELEASE_ARCHIVE"
tar -tzf "$AFS_RELEASE_ARCHIVE"
# Stop if members include paths outside backend/app and frontend/dist, absolute paths,
# or parent traversal. Apply using the existing approved deployment identity.
tar -xzf "$AFS_RELEASE_ARCHIVE" -C "$AFS_RELEASE_ROOT"

# Existing venv/dependencies and environment remain unchanged.
sudo systemctl restart afs-crm-backend afs-crm-arq-worker
sudo systemctl is-active afs-crm-backend afs-crm-arq-worker
curl --fail --silent "http://127.0.0.1:${AFS_BACKEND_PORT}/api/v1/health"
```

If your existing Redis unit is named `redis` rather than `redis-server`, use that verified unit name in the status check; do not create/rename services. Nginx configuration is unchanged, so no timeout increase or Nginx restart is part of this patch. Use the normal static-asset publication process if it differs from serving `frontend/dist` directly. No frontend/backend builds or test suites should run on the 1.9 GB production host as part of this procedure.

## Separate database-index approval/deployment

No new proposed index has been applied to Atlas. Under the existing approved service environment and working directory (where the existing settings resolve), first run the **read-only plan**. The utility never prints a URI or credentials and fails without exposing connection details.

```bash
cd "$AFS_RELEASE_ROOT/backend"
"$AFS_PYTHON" -m app.features.customer.performance_indexes --plan
```

Review existing equivalent patterns/names, uniqueness/partial/collation options, Atlas storage headroom, collection sizes, query execution plans, active builds and replication health. Preserve every current unique constraint. Approve only the specific index justified by production/staging evidence. An equivalent existing index is skipped; a conflicting reserved name stops the tool. Build **one** reviewed index at a time and wait for completion/healthy replication before considering the next:

```bash
# Separate operator approval required for EACH selected command; not an apply-all list.
"$AFS_PYTHON" -m app.features.customer.performance_indexes --apply perf_customer_owner
"$AFS_PYTHON" -m app.features.customer.performance_indexes --apply perf_registration_owner
"$AFS_PYTHON" -m app.features.customer.performance_indexes --apply perf_submitted_case_sync
"$AFS_PYTHON" -m app.features.customer.performance_indexes --apply perf_portal_messages
```

Record which command actually returned `created: true`. Monitor Atlas CPU, memory/cache, I/O, index size/build state, replication lag and write latency. These non-unique indexes add write/storage cost to ownership changes, application status changes and message history appends. The local explain evidence demonstrates selectivity, not production build duration or guaranteed latency. Do not duplicate an existing adequate index, drop a competing index or force hints without reviewing the actual Atlas plan.

## Rollback

Rollback application code/static assets through the existing release mechanism or the verified code backup, leaving `.env`, credentials, data, assignments, statuses, histories and financial records intact:

```bash
# Operator only; restore the verified code backup, not the database.
test -f "$AFS_CODE_BACKUP"
tar -xzf "$AFS_CODE_BACKUP" -C "$AFS_RELEASE_ROOT"
sudo systemctl restart afs-crm-backend afs-crm-arq-worker
sudo systemctl is-active afs-crm-backend afs-crm-arq-worker
curl --fail --silent "http://127.0.0.1:${AFS_BACKEND_PORT}/api/v1/health"
```

Additive indexes may remain during code rollback. If an index itself causes a problem, separately approve removal of **only** the exact new index recorded as `created: true` in this release, verify its keys/non-unique options, and use the approved Atlas index-management procedure. Never drop an existing equivalent index that the plan skipped, a unique constraint or any collection. Do not restore/reset business data merely to roll back this performance patch. Extra unused source helper files do not require deleting unrelated files during code rollback.

## Production validation checklist — operator only

1. Confirm health, original worker behavior and Nginx/Redis service state; check free RAM/disk, RSS, CPU and absence of OOM/restart loops. No new service/pool expansion should appear.
2. Using existing authorized accounts, observe normal dashboard, Customer Portal dashboard, Leads/counts, grouped Document Collection, loan/insurance lists/counts, Daily Follow-up and transfer eligibility. Do not create test customer/application/payment records on production.
3. Compare known counts, filters, pagination, Customer primary ownership, Employee transfer exceptions, histories, Advisor identities and financial visibility with the pre-release reference. Check Owner/Employee/Partner restrictions and lack of cross-user data exposure.
4. Observe request duration distributions and read-only Atlas plans under normal workload. Compare counts <500 ms, lists <1 s and grouped/dashboard <2 s targets; record real p50/p95 and payload sizes. Local sample timings are not a production SLA.
5. Monitor both reported code-43 stacks, all new bounded-page warnings, backend exceptions and Nginx upstream timeouts. If a cursor is still invalidated, retain a sanitized stack plus operation/getMore/session age and Atlas event correlation; investigate the server invalidation trigger rather than increasing TTL blindly.
6. Review missing-case candidate volume before relying on lazy case synchronization during high traffic. No separate production reconciliation/backfill script was introduced or executed.
7. Verify no unexpected new assignments/status changes, no lost history, unchanged commission/KYC behavior, and no duplicate/refreshed stale financial results. Use existing reviewed audit evidence, not broad data exports.
8. Record the final deployment/monitoring outcome and index decisions. Incident closure requires this live evidence; this local report does not claim it.
