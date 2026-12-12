# Dev Tracker Implementation Report

Date: 12 December 2026, Asia/Kolkata. Local development only.

## 1. Executive summary

Implemented an independent Dev Tracker in the existing React/TypeScript and FastAPI/MongoDB CRM. The permission-filtered sidebar entry appears immediately after Daily Update. Tasks have five independent stage records, manually correctable dates, immutable comment entries and a separate append-only activity history. Search, scoped summaries, tabs, filters, pagination, Excel/PDF export and a responsive right-side history panel use actual persisted data.

No production data was accessed or changed. No commit, push, deployment or production service restart was performed. No existing employee roles, grants, authentication/login code or CRM business workflow was changed. Prior uncommitted work from the earlier Bin/Transfers/Daily assignment was preserved; it is not part of this assignment's implementation scope.

## 2. Existing architecture inspected

- `app/main.py`: feature routers and code-backed catalogue/index startup registration.
- Access Control's Permission/RolePermission models, PermissionEngine, permission-save validation, employee context resolution and Owner bypass.
- Auth's current active user dependency, canonical User identity, sessions and existing secondary employee login contexts.
- Dashboard `NavItem` catalogue and server-filtered navigation; native sidebar grouping and active orange styles.
- BaseDocument IDs, optimistic versions, UTC timestamps, date-only BSON conventions and IST display helpers.
- Existing MongoDB transaction/session adapter, shared response/error envelopes, React Query, URL filter conventions, DateInput, Modal, Drawer, Pagination and API blob download support.
- Existing OpenPyXL and ReportLab dependencies; no package or framework was added.
- Existing API mocks, disposable real MongoDB replica fixture and actual installed Chrome/Playwright infrastructure.

## 3. UI and workflow

The page displays Total Tasks, In Progress, Pending Approval, Overdue and Completed cards; All/In Progress/Pending/Completed tabs; task-name search; developer/status/due-date/overdue filters; Excel/PDF actions and Add Item. All cards and tab counts are computed in MongoDB using active search/developer/status/date/overdue filters, excluding the selected tab so the tab counts retain meaning. The selected tab affects displayed rows and exports.

The table has #, Name, Development, Unit Testing, Developer Approval, Owner Approval, Final Result and Actions. Each stage shows its badge, due date, completion date, comment count/button and a permission-gated edit/review action. The existing table container supplies horizontal scrolling; the whole page remains within the viewport. Query-string pagination preserves filters. Native CRM form/modal primitives are reused without changing them.

Add Item creates exactly one task and five stages atomically. Defaults are Not Started for Development/Unit Testing and Pending for both approvals/Final Result. Task metadata and each individual stage are edited through separate endpoints. Changing the task developer does not rewrite stage responsibilities. Stage edits do not overwrite other stages or comments.

Comments open in the existing right-side Drawer, showing task/stage, named author, IST timestamp and latest-first entries. Whitespace-only comments are rejected; entered spaces and line breaks are preserved exactly. New comments append a distinct record and increment the stage count transactionally. The history panel has its own pagination. No comment edit/delete UI or endpoint is provided: historical content is append-only for every user, including Owners. Comment editing was optional in the assignment, and no existing policy authorized historical erasure.

Activity is independent from comments and records task creation, metadata changes, responsibility changes, status/due/completion changes, approvals/rejections, overall transitions, completion/reopening and comment-added events. Before/after values, actor ID/name and UTC timestamp are retained. Actor names come from the active role?s existing Employee or Owner Profile, and are saved as historical snapshots. No endpoint edits or deletes activity.

## 4. Database design

All new records are confined to four new collections:

| Collection | Stored facts and indexes |
| --- | --- |
| `development_tasks` | Name, description, developer User ID/name snapshot, derived overall status, creator/updater/timestamps, version and default nondeleted state. Unique `(scope_id, created_by, request_key)` for idempotent creation; developer/date and overall-status indexes. |
| `development_stages` | Unique stage ID, task ID, one of five types, status, due/completion date, responsible User ID, comment count, creator/updater/timestamps and independent version. Unique `(scope_id, task_id, type)`; responsibility and due/status indexes. |
| `development_comments` | Unique ID, task/stage IDs, text, original author ID/name snapshot, UTC creation timestamp, reserved null edit metadata and idempotency key. Stage/date and unique author/request-key indexes. |
| `development_activity_logs` | Task/stage IDs, action, before/after, actor ID/name snapshot and UTC timestamp. Task/date index for append-only history. |

Task creation, task changes, stage changes/overall calculation and comments/count/audit updates use real MongoDB transactions through the existing session adapter. No destructive mock transaction fallback is used in this feature. Separate stage versions allow concurrent updates to different stages; a task-row transactional write serializes derived overall status and MongoDB retries conflicts. Same-stage stale updates return 409. Reusing a task/comment request key with different data returns 409.

Dates follow the existing date-only BSON convention: UTC-midnight datetimes, displayed with existing CRM date helpers. Event timestamps remain UTC and the UI displays them in IST. Invalid dates/statuses/stage types/IDs and inactive or nonexistent responsible employees are rejected. Completed/Approved requires a manually entered completion date; there is no automatic replacement of an existing date. Reopening preserves the date unless the caller explicitly confirms clearing it. The previous date remains in activity history.

No backfill or destructive migration is required. Normal application startup registers new catalogue definitions and creates indexes for the new collections only. This startup was exercised against disposable test data, not production.

## 5. Overall status and overdue rules

Overall status is server-derived, stored within the same transaction and never accepted as an editable task field:

1. Failed takes precedence, then Rejected, then On Hold if any stage has that status.
2. Completed requires all five stages to be Completed or Approved.
3. Pending Approval means Development and Unit Testing are successful while an approval remains unsuccessful.
4. If all five statuses are Not Started/Pending, overall is Not Started.
5. Otherwise overall is In Progress.

Final Result cannot be saved as Completed/Approved before Development, Unit Testing and both approvals are successful. Earlier stages remain independently editable; reopening one preserves later stage/history facts while recomputing overall away from Completed. No status spelling is silently converted.

Overdue means at least one stage has a due date before today's IST calendar date and is not Completed/Approved. Pending tabs include Not Started, Pending Approval and On Hold. All rules are documented here and tested, including completed-task reopening and unsuccessful terminal statuses.

## 6. APIs

All paths use `/api/v1/dev-tracker` and existing response/error/authentication conventions:

| Method and suffix | Purpose |
| --- | --- |
| `GET /` | Scoped, filtered and paginated list with real summaries/tab counts. |
| `POST /` | Idempotent task and five-stage creation. |
| `GET /people` | Existing active employee User references; no separate identity store. |
| `GET /export` | Excel/PDF of the same scoped filters; optional comments/activity. |
| `GET /{task_id}` | Original task and its five ordered stages. |
| `PATCH /{task_id}` | Optimistic task metadata update. |
| `PATCH /{task_id}/stages/{stage_type}` | Optimistic, independent stage update and overall recalculation. |
| `GET /{task_id}/stages/{stage_type}/comments` | Latest-first paginated comment records. |
| `POST /{task_id}/stages/{stage_type}/comments` | Idempotent append-only comment. |
| `GET /{task_id}/activity` | Latest-first paginated activity, separate from comments. |

List uses an indexed, scoped stage lookup and database facets rather than per-row queries. Employee options and export histories use batched queries. Export uses a normal bounded cursor, avoiding MongoDB's 16 MB single-facet-document limit; file generation uses the existing threadpool helper to avoid blocking the API event loop. Export limits are 5,000 tasks and 10,000 entries per requested history type; exceeding limits produces an explicit refine-filters error. Excel text is formula-safe; PDF text is escaped and wrapped. Existing dependencies generate both formats.

## 7. Permission enforcement and scope

The following **new catalogue definitions only** are installed under module `dev_tracker`:

| Resource | Actions |
| --- | --- |
| `tasks` | view, create, edit, export |
| `development` | edit |
| `unit_testing` | edit |
| `developer_approval` | approve |
| `owner_approval` | approve |
| `final_result` | edit |
| `comments` | create |

No role or employee is granted these rights by installation. Existing Owner bypass remains effective. Every other operation first requires `tasks:view`; creation/edit/export and stage/comment actions then require their independent applicable action. Both approval stages require their own approve permission for every change, so using a different successful status does not bypass approval rights. Active employee profiles and existing authenticated employee context are required. No general task-edit grant implies approval or final-delivery access. Comments are readable with task view and require separate create permission to append.

Owners see scoped tasks in their current deployment. Granted employees see only tasks they created, tasks assigned to them, or tasks with a stage assigned to them. A reviewer must have task view plus the relevant approval grant and be within that task's record scope. Existing department/branch restrictions remain enforced by PermissionEngine; the module does not invent metadata or bypass a scoped denial.

**Tenant boundary:** this CRM explicitly defers tenant identity in BaseDocument and authenticates against one configured database. Dev Tracker therefore uses the server-selected database name as immutable `scope_id` on its new collections, never a request/body/header supplied tenant selector. Every task/stage/comment/activity/export query filters it. Tests prove foreign-scope task read/write denial and reject forged scope input. This does not claim to add authenticated multi-tenant routing or memberships to the wider CRM; separate deployment databases remain the existing isolation boundary.

The frontend has the existing RequirePermission route guard, UI action checks and server-filtered sidebar key. Backend checks remain authoritative. Employee access is intentionally unavailable until an Owner reviews and explicitly grants the new rights through the existing administration flow; no existing grants were changed to make the demonstration work. Browser/API test grants exist only on synthetic roles in disposable databases.

## 8. Files changed in this assignment

Only three existing integration files were changed additively:

| File | Change |
| --- | --- |
| `backend/app/main.py` | Import/register Dev Tracker router and invoke its catalogue/index installer at existing startup. |
| `frontend/src/app/router.tsx` | Import page and add its own guarded route; preserve earlier uncommitted routing work. |
| `frontend/src/components/layout/navConfig.ts` | One new native Dev Tracker entry immediately after Daily Update. |

New files:

| File | Purpose |
| --- | --- |
| `backend/app/features/dev_tracker/__init__.py` | Feature package. |
| `backend/app/features/dev_tracker/catalog.py` | Additive permission/nav definitions and indexes, no grants. |
| `backend/app/features/dev_tracker/schemas.py` | Strict inputs, five stages, eight statuses and deterministic overall rule. |
| `backend/app/features/dev_tracker/service.py` | Scope, references, transactions, independent state, comments, activity and list queries. |
| `backend/app/features/dev_tracker/exports.py` | Bounded Excel/PDF generation using existing libraries. |
| `backend/app/features/dev_tracker/router.py` | Existing FastAPI endpoint conventions. |
| `frontend/src/features/dev_tracker/api.ts` | Typed requests and authenticated blob exports. |
| `frontend/src/features/dev_tracker/DevTrackerPage.tsx` | Native page, cards, controls, table, independent forms and right-side history. |
| `frontend/src/features/dev_tracker/DevTrackerPage.test.tsx` | Feature UI/data/permission/error tests. |
| `frontend/src/features/dev_tracker/navigation.test.tsx` | Actual sidebar order/active style, server key visibility and real guarded route tests. |
| `tests/api/test_dev_tracker.py` | Isolated real MongoDB and browser fixtures plus rule tests. |
| `scripts/dev-tracker-ui-check.mjs` | Actual Chrome journey at the three required widths. |
| `docs/DEV_TRACKER_IMPLEMENTATION_REPORT.md` | Consolidated report. |

Existing Daily Update, Leads, Customer Portal, Loan/Insurance Management, Bin, Transfers, Auto Assignment, auth, permission engine, existing role/grant definitions, shared components, global CSS and dependencies were not edited by this assignment. Earlier uncommitted files are distinguishable from these changes by the captured start-of-assignment checksum manifest. The prior router content is preserved with its original line endings after removing the two Dev Tracker additions.

## 9. Test evidence

| Check | Executed result |
| --- | --- |
| Dev Tracker backend rules/API/real-Mongo suite | **21 passed**, 3 browser cases deselected, **0 failed**, final source 60.14 seconds. |
| Large export acceptance | **1 passed**, 23 deselected; 1,501 tasks with long descriptions, all five stages and all rows exported despite page=2/page_size=20. Included in the final backend suite as well; counts overlap. |
| Actual Chrome browser journey | **3 passed**, 21 API/unit cases deselected, **0 failed**, final source 60.74 seconds; 390px, 768px and 1366px. |
| Complete frontend suite | **698 passed**, 124 files, **0 failed**, 300.46 seconds. |
| Focused frontend + real routing/sidebar + existing Daily layout/shared modal | **43 passed**, 5 files, **0 failed**, 38.25 seconds; overlaps the full suite. |
| Existing backend CRM regressions | **151 passed**, **0 failed**, 326.40 seconds. |
| TypeScript `tsc -b` | **Passed**. |
| Production-mode Vite build | **Passed**, 582 modules, final build 25.05 seconds. |
| Scoped ESLint and Ruff | **Passed**. |
| New Python files' formatter check | **Passed**. |
| Git whitespace and change-scope verification | **Passed**; 16 assignment files (3 minimal integration edits + 13 new files), prior work preserved. |

The final module has 21 nonbrowser cases: 8 pure overall-rule cases and 13 acceptance cases using real disposable MongoDB transactions, plus the three separately executed browser cases. Test numbers above are per command and must not be added as unique coverage totals when reruns overlap. Browser deselection in API runs and API deselection in browser runs are deliberate separation; all required browser widths were executed. None of the required feature cases is reported as passed without execution.

Existing backend suites executed: authentication, access control, dashboard navigation, employee action permissions, permission-flow regressions, Daily Update navigation, Daily operations, simple Daily entry and identity/access-context boundaries. Identity tests used an explicitly supplied loopback URI belonging to an owned temporary replica process; ordinary existing unit/API tests retain their established mocks. Dev Tracker destructive/atomicity/concurrency checks do not use simulated transaction guarantees.

The required acceptance coverage includes: missing/blank task name; exactly five defaults and duplicate submission keys; invalid stage/status/date/reference inputs; independent edits to every stage; manual due/completion correction and explicit clearing; stale writes; developer/Owner approvals and ordinary-employee denial; final-delivery prerequisites; overall transitions and reopening; immutable comment IDs, authors/timestamps, latest-first order, whitespace/text preservation and concurrent append; separate before/after activity; forged scope denial; record visibility; search/status/developer/date/overdue filters; pagination; scoped and formula-safe exports; inactive-employee/no-view denial; rollback of both creation and updates when audit insertion fails; native navigation and refresh/relogin persistence.

Actual browser journey at each width: create Customer Portal Development with five due dates; start/complete Development with a comment/date; start Unit Testing, append two comments and verify latest-first ordering; complete testing; assign an authorized developer reviewer and re-login to approve; re-login as Owner to approve/deliver; refresh and verify all five saved stages/dates/comments/activity; download both formats; log in as a developer and verify both approval UI omission and direct API 403; reopen existing Daily Update; verify native sidebar adjacency/active styling and whole-page overflow constraints. Each fixture asserts one task, five stage records, three comments, completed overall status and unchanged role grants.

Local synthetic screenshots are available at `frontend/node_modules/.cache/dev-tracker-390.png`, `frontend/node_modules/.cache/dev-tracker-768.png` and `frontend/node_modules/.cache/dev-tracker-1366.png`. They are ignored test artifacts, not source changes or production captures. Mobile and desktop captures were visually inspected.

Intermediate failures were investigated and corrected: the first API run had **16 passed, 2 failed** because stage read ordering followed a database index rather than workflow order; the API now returns deterministic stage order. The first feature UI run had **15 passed, 1 failed** because a test matched both an employee option and table label; the query was correctly scoped to the table. The initial combined-width browser run reached the existing login rate limit; fixtures now isolate widths rather than changing login protection. A subsequent parameterized run had **3 failed** postcondition assertions because it retained the old combined count of three tasks; the expected count was corrected to one task per isolated fixture, while retaining all data/permission assertions. Final results are shown above. No failing assertions were suppressed and no existing regression tests were weakened.

## 10. Manual verification

1. Use the normal local CRM development stack with an isolated development database supporting MongoDB transactions. Do not point tests or local verification at production. Startup registers the new definitions/indexes.
2. Sign in as an existing Owner; open Dev Tracker directly below Daily Update. Employee visibility requires separately reviewed new grants as listed above; installation does not change any existing role.
3. Add Customer Portal Development, choose an existing active employee and optional due dates. Verify one row with five initial stages and real summary counts.
4. Update Development to In Progress, add a comment, then mark Completed with a manual date. Verify the other four stage records retain their values.
5. Start Unit Testing, add two comments and confirm newest-first history with names/IST timestamps. Complete testing with its date.
6. Use an authorized reviewer assigned to Developer Approval, then an authorized Owner/management user for Owner Approval. A developer with only work-edit rights must lack both UI actions and receive 403 from direct approval requests.
7. Complete Final Result. Refresh and sign out/in; confirm all five statuses/dates, eight-column table, comments and activity persist. Reopen an earlier stage and confirm overall changes while its completion date is preserved unless explicitly cleared.
8. Search/filter, change page/page size and verify query filters persist. Export Excel/PDF with and without history and confirm the same record scope/filter applies.
9. Check 390px/768px/1366px, table scrolling, accessible dialogs and the right history panel; verify the whole page does not overflow. Open the original Daily Update route and other existing sidebar items.

Automated reproduction uses `PYTHONPATH=backend;tests/api`, `AFS_PARTNER_MONGO_CHECK=1`, and `backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_dev_tracker.py -k 'not actual_browser'`. Browser checks run in a separate pytest process with `AFS_DEV_TRACKER_BROWSER=1` and `-k actual_browser`, after a relative `/api/v1` frontend build and owned Vite preview on 127.0.0.1:18802. The browser fixture owns API port 18801; each viewport has a separate disposable database/Redis fixture, preserving the existing login rate limiter. Installed Chrome/local mongod and the existing cached Playwright/Node tooling are required.

## 11. Limits and remaining review context

- Production/deployed behavior, indexes and role configuration are unverified; nothing has been deployed or applied to production.
- The reference screenshots mentioned in the pasted brief were not included in this attachment. The implementation follows its explicit layout/table specification and the native CRM styling; no pixel-match claim is made.
- MongoDB multi-record operations require a replica set; the feature does not pretend to provide atomicity on standalone/mock databases.
- Tenant scope is the existing deployment database boundary described above, not newly invented request-level tenant authentication.
- Comment editing/deletion is deliberately unsupported; the implemented contract is immutable historical entries.
- Task deletion/archiving was not requested as an operation and no destructive task endpoint was added. New task records retain the existing BaseDocument nondeleted-state convention.
- Existing test/build warnings (jsdom canvas support, pytest/anyio and mongomock deprecations, Vite dependency annotation/large bundle warnings) were not suppressed by changing unrelated configuration.

## 12. Final scope and cleanup review

The 16-file Dev Tracker manifest above was checked against the captured worktree at task start. All 34 earlier-task files were retained. Only the already-modified router received additive Dev Tracker lines; removing those lines reproduces its original checksum, including CRLF line endings. Other previously modified/new files retained their initial checksums. The tracked TypeScript build-info artifact was restored rather than included, and temporary root test logs/checksum manifests were removed. The owned preview/API services and disposable mongod processes were stopped after verification. Screenshots remain only as ignored synthetic test artifacts.

No auth, permission-engine or existing grant/role mapping source was changed. The only permission installation code writes new Dev Tracker catalogue definitions with set-on-insert and never assigns an employee or role. No production connection, credential, data operation, commit, push or deployment was used.
