# CRM UI Updates: Dev Tracker and Daily Update

Date: 12 December 2026 (Asia/Kolkata). Starting revision: `72e872c13915ad3cb7c959f20fef6a43cad50a84`. The worktree was clean at the start of this assignment.

## Implemented behavior

Dev Tracker's Assigned Developer / Responsible Person control is now a normal text input with no dropdown, datalist or selectable employee list. The existing shared task form also uses this control when editing task metadata.

A nonblank name must match one existing active employee's full display name, ignoring case and repeated surrounding/internal whitespace. The form submits that employee's existing User ID through the unchanged `developer_id` write contract. An unknown name or ambiguous new assignment is rejected with an inline explanation and the entered text is retained. Blank input remains an optional unassigned value. A known existing assignment is preserved when its unchanged name is ambiguous; the implementation never guesses a different employee or creates an account. The backend's existing reference and active-account validation remains authoritative.

The listing's Developer filter is also a normal text input. Full and partial names match case-insensitively across the complete accessible result set. Search, status/date/overdue filters, summary counts, pagination and exports use the same server-side filter. Editing this text clears a legacy developer-ID filter and resets pagination using the existing filter convention. Existing `developer_id` URLs/API queries remain supported.

Daily Update's top navigation no longer includes Rejected. The normal Daily Follow-up Data action row is:

**Export | Re-Eligible | Disburse | Top-up | Rejected | Add record**

Rejected uses the existing shared Button styling and navigates to the existing `/daily-operations/rejected` route. It renders the existing rejected listing and data source. The follow-up tab remains active on that route through the existing `activePrefixes` mechanism. The layout resolves its existing follow-up view permission for this route, preserving both direct-URL access and denial when follow-up view is absent. Other navigation items, labels, routes and permission grants were retained.

Existing rejection status changes, reasons, comments, original record IDs, timestamps and history storage were not reimplemented or migrated. The Daily Update backend service is unchanged from the starting revision.

## Compatibility and scope

One additive optional query parameter, `developer_name` (maximum 200 characters), was necessary on the existing Dev Tracker list/export filters. ID-only filtering cannot correctly express partial-name matches across pages and summaries; filtering only the displayed page would produce incorrect results. The implementation uses a literal escaped, case-insensitive match against the displayed developer-name snapshot and retains all existing record-scope/permission checks.

There are no new endpoints, changed assignment write payloads, database fields/indexes/migrations, permission definitions/grants, approval rules or auto-assignment changes. No production records were read or modified. Validation used disposable MongoDB databases and synthetic users/records. No commit, push, deployment or production service restart was performed.

## Changed files

| File | Why |
| --- | --- |
| `frontend/src/features/dev_tracker/DevTrackerPage.tsx` | Replace the two requested dropdowns; safely resolve full typed names to existing IDs; preserve legacy ID URLs and other filters. |
| `backend/app/features/dev_tracker/schemas.py` | Add the optional developer-name query filter without changing task/stage write schemas. |
| `backend/app/features/dev_tracker/service.py` | Apply a literal, case-insensitive developer-name filter before existing list/summary/export pagination. |
| `frontend/src/features/daily_operations/navigation.ts` | Remove only the Rejected tab and associate its existing route with the follow-up tab's active prefix. |
| `frontend/src/features/daily_operations/DailyUpdateLayout.tsx` | Recognize that existing active prefix in route permission selection, so removing the tab does not disable the existing view. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Add the matching Rejected button directly after Top-up and navigate to the existing view. |
| `frontend/src/features/dev_tracker/DevTrackerPage.test.tsx` | Verify textbox semantics, safe/ambiguous/unknown-name handling, unchanged assignment preservation and filter coexistence. |
| `frontend/src/features/daily_operations/DailyUpdateLayout.test.tsx` | Verify removed tab, action order, existing view navigation/active tab and unchanged permission denial. |
| `tests/api/test_dev_tracker.py` | Real MongoDB coverage for full/partial/mixed-case names, literal metacharacters, old ID queries, combined filters, all pages, exports and unchanged stored records. |
| `scripts/dev-tracker-ui-check.mjs` | Update and extend actual browser journeys for the text fields, moved Rejected action, history/search/filter/pagination and existing approval flows. |
| `docs/CRM_UI_UPDATES_DEV_TRACKER_DAILY_UPDATE_REPORT.md` | This consolidated implementation and validation report. |

No shared component, global CSS, sidebar configuration, application router, authentication implementation or unrelated module was edited. Generated TypeScript build metadata was restored and temporary root test logs were removed after recording their results.

## Tests executed

| Check | Actual result |
| --- | --- |
| Targeted Dev Tracker + Daily frontend tests | **105 passed**, 11 files, 0 failed; 32.11 seconds. |
| Complete frontend regression suite | **704 passed**, 124 files, 0 failed; 200.48 seconds. |
| Dev Tracker backend suite, isolated real MongoDB where applicable | **22 passed**, 3 browser cases deselected, 0 failed; 55.94 seconds. |
| Relevant combined backend regression suite | **86 passed**, 3 browser cases deselected, 0 failed; 224.76 seconds. |
| Actual Chrome journeys | **3 passed**, 22 API/unit cases deselected, 0 failed; 57.15 seconds, covering 390px, 768px and 1366px. |
| TypeScript `tsc -b` | **Passed**. |
| Production-mode Vite build | **Passed**, 582 modules, 12.83 seconds. |
| Scoped ESLint | **Passed**. |
| Scoped Ruff lint and Python formatting | **Passed**. |
| Git diff/whitespace and change-scope review | **Passed**; only the 11 listed files are included. |

Counts are per command and overlap; they must not be added as unique test coverage totals. The browser cases were executed separately, not silently skipped. Ordinary existing API tests use their established mocks; Dev Tracker persistence/filter/concurrency tests use an owned disposable real MongoDB replica set.

The combined backend suite covered Dev Tracker, Daily operations, Daily navigation/access, re-eligible/rejected separation and status options. Existing independent stages, approvals, comments, activity, assignment IDs and export scope regressions passed.

Developer-name tests cover exact, partial and mixed-case matches; unknown names; literal regex-looking input; length limits; combined search/status/date/overdue criteria; both pages of a filtered result; legacy ID filtering; and filtered Excel output. The test compares stored tasks before/after the read/filter operations to confirm they were not modified.

At each browser width, the test:

1. Verifies the new assignment textbox has no selectable employee list; blocks an unknown name and then resolves a mixed-case full name to the existing assignment.
2. Exercises partial/mixed-case Developer filtering and an unmatched-name empty state.
3. Runs the original independent stages, comments, approvals, delivery, refresh/relogin, export and unauthorized-approval checks.
4. Creates only synthetic Daily rows, rejects the original row through the existing Follow-up Status dropdown and verifies the same ID, retained rejection reason, original/new comments and expanded history.
5. Verifies Rejected is absent from top tabs, immediately follows Top-up in the action row, opens the existing view and leaves Daily Follow-up Data active.
6. Exercises unmatched and matching phone searches, bank/status filters and page-size/next-page navigation over 21 rejected records while preserving those filters.
7. Confirms the overall page stays within the viewport.

## Outstanding pre-existing issue: standalone Daily customer-name search

The additional browser checks found an existing backend limitation. A standalone/unlinked Daily record displays its saved customer name, but querying that same name through the existing Daily search returns HTTP 200 with zero rows. This was reproduced with synthetic names such as `Rejected navigation 390`, after confirming that the unfiltered rejected view displays the record and its history.

The source file `backend/app/features/daily_operations/service.py` was compared directly with HEAD and is unchanged by this assignment. Its existing query projects linked customer names before filtering and later restores display-name fallbacks; this appears related to the unlinked-name behavior. No Daily backend query or business logic was changed to expand this UI assignment. This observation is not a claim about production records or deployment.

**Standalone customer-name search is not reported as passing.** Existing phone search, bank/status filters, pagination, rejection workflow and history checks passed. This existing name-search limitation remains outstanding for a separately scoped correction.

The initial extended browser checks failed on that name-search condition. It was investigated and documented, and the final journeys explicitly validate existing phone search. A separate harness attempt needed to expand the existing More filters section before filling its hidden controls; that interaction was corrected. No application assertion was disabled to hide an implementation failure, and existing regression tests were not weakened.

## Manual verification

1. In an isolated local CRM, open Dev Tracker -> Add Item. Verify Assigned Developer / Responsible Person is a textbox; enter an existing active employee's full name with different casing and save. Verify the assigned person remains correct after refresh.
2. Enter a nonexistent full name; verify an error and no task submission. If multiple active employees share that name, verify an ambiguous new assignment is blocked. Leave it blank to retain the existing optional unassigned behavior.
3. Type a partial name into the Developer filter, vary its case, combine it with task/status/date/overdue filters, change pages and export. Verify only matching accessible tasks are included. Clear the field and confirm the remaining filters persist.
4. Open Daily Update -> Daily Follow-up Data. Verify only Rejected disappeared from the top tabs and its button now sits between Top-up and Add record.
5. Reject a synthetic row through the existing status dropdown with a reason and comment. Click Rejected, inspect its existing history, then exercise phone search, bank/status filters, page size and next/previous page. Follow-up view permission must still gate this route.

Automated backend checks use `PYTHONPATH=backend;tests/api`, `AFS_PARTNER_MONGO_CHECK=1` and the existing pytest configuration. Browser cases additionally use `AFS_DEV_TRACKER_BROWSER=1`, an owned relative-API Vite preview on loopback port 18802 and the fixture API on 18801. No production connection is required. All owned temporary services and fixture MongoDB processes were stopped after validation. Existing jsdom canvas, pytest/mongomock deprecation and Vite bundle/dependency annotation warnings were retained without modifying unrelated configuration.
