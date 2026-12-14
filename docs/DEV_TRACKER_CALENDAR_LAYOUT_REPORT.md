# Dev Tracker Calendar and Compact Layout

Implemented on 14 December 2026 (IST). This change is limited to Dev Tracker frontend presentation, its local date control and directly related validation. No backend/API, shared date component, schema, permission, assignment, approval, export or persistence logic was changed.

## Files changed

| File | Purpose |
| --- | --- |
| `frontend/src/features/dev_tracker/DevTrackerPage.tsx` | Reuse the local calendar control in stage modals; replace the content heading with the toolbar; compact summaries, table cells and status badges. |
| `frontend/src/features/dev_tracker/dev-tracker.css` | Scoped responsive filter/toolbar layout and compact table controls; preserve touch-target height on coarse pointers. |
| `frontend/src/features/dev_tracker/DevTrackerPage.test.tsx` | Add calendar, payload/status preservation and toolbar-order regressions while retaining existing functionality tests. |
| `scripts/dev-tracker-ui-check.mjs` | Extend the existing real-browser journey with calendar opening/selection, saved-date reopening, desktop filter alignment and row/table geometry checks. |
| `docs/DEV_TRACKER_CALENDAR_LAYOUT_REPORT.md` | Consolidated implementation and validation report. |

## Calendar implementation

The existing Dev Tracker calendar control, already used by Add Item, is now reused for both Due Date and Completed Date in the shared stage modal. All five stages therefore use the same behavior.

- Clicking the manual field invokes the native date input's `showPicker()` from the user gesture. The calendar icon remains a separate keyboard-accessible native date control.
- Native browser controls provide month/year navigation without adding a dependency. If programmatic opening is unavailable, manual entry and the native icon remain available.
- The visible text field continues using the unchanged shared DD/MM/YYYY parser/display component.
- Calendar values remain plain ISO date strings, passed to the existing handlers. No JavaScript date conversion or timezone arithmetic was introduced.
- Calendar selection clears stale manual-input validity errors and synchronizes the visible field. Manual entry still works.
- Empty Completed Date remains supported. Its existing conditional requirement for Completed/Approved statuses, explicit-clear checkbox and request payload are preserved.
- Selecting a date never changes the selected status. Existing stage validation and transitions remain server-controlled and unchanged.

## Before and after

| Area | Before | After |
| --- | --- | --- |
| Page content header | Dev Tracker heading/subtitle with a separate action header | Removed only that local header; global CRM header and sidebar are unchanged. |
| Top toolbar | Status buttons below the summary cards | All, In Progress, Completed, Pending appear first, with their existing live counts and orange active styling. Existing export/history/Add Item actions sit alongside them and wrap when needed. |
| Summary cards | Large padding and large counts | Same five metrics retained in a compact strip; no summary data removed. |
| Filters | Three desktop columns across multiple rows | All six filters share one row at desktop widths of 1200px and above; two columns on tablet, one on small mobile. Clear filters remains available. |
| Task table | 1350px minimum width, 16px cell padding, 8px stage gaps | 1000px minimum width, tighter cell padding and 4px stage gaps; task/developer names wrap without losing text. Desktop checks require all eight columns to fit. |
| Stage actions | Taller, visually similar controls | Compact blue comments controls and orange-tinted Update/Review controls; coarse-pointer devices retain 40px minimum target height. |
| Status badges | Pale backgrounds | Neutral Not Started, amber Pending, blue In Progress, green Completed/Approved, red Failed/Rejected, orange On Hold, and distinct amber Pending Approval. Actual status text/values are unchanged. |

All table columns, names, overall/stage statuses, due/completed dates, comment counts, Update/Review controls, Activity and Edit task remain present. Table scrolling stays contained on smaller screens instead of overflowing the page.

## Validation

| Check | Result |
| --- | --- |
| Dev Tracker frontend suite | **31 passed**, 2 files; final run 11.30 seconds. Includes existing creation/editing, developer-name search, stages, permissions, comments/history, exports and error-state tests. |
| TypeScript `tsc -b` | Passed. |
| ESLint on changed frontend source/tests | Passed. |
| Production Vite build with `/api/v1` base URL | Passed; final compact-table build completed in 8.82 seconds. |
| Browser script syntax | Passed. |
| Final real Chrome journeys | **3 passed**, 24 deselected; 63.80 seconds. |
| Git whitespace validation | Passed. |

New unit coverage verifies clicking both stage date fields invokes the picker for every stage, calendar/manual synchronization, leap-day formatting, unchanged ISO payloads, unchanged statuses and optional empty completion dates. It also verifies removal of only the content heading/subtitle, required tab order/counts, default All selection, retained filters/actions and preserved search while switching tabs.

The real-browser checks use the existing Dev Tracker backend fixture with an owned disposable loopback MongoDB replica set. No production data or existing real task records are used. Trusted field clicks successfully invoke Chrome's native picker; native date-input changes are checked against the visible DD/MM/YYYY field. Completed dates are saved and checked again by reopening all five stage modals. Existing reviewer/Owner authorization, comments/activity, refresh/relogin and Excel/PDF download journeys remain in the script.

Responsive checks cover 390px, 768px and 1366px, including no horizontal document overflow, a contained table on smaller screens, one-row desktop filters, a measured desktop task-row height of approximately 154px, and all desktop table columns fitting. The existing script's Daily Update regression assertions are retained; no Daily Update implementation was modified.

No shared date handling or API code changed, so a separate backend unit regression suite was not required. The existing backend browser fixture was reused to validate the real UI/API workflow rather than changing backend source or assertions.

## Limits and remaining issues

- Browser calendar appearance and month/year controls follow the user's browser/OS. Real-browser validation covers Chrome; other native picker implementations were not directly tested.
- Smaller viewports intentionally scroll the table within its container to preserve all columns and readable controls.
- Existing nonfatal Vite bundle/comment warnings and pytest plugin deprecation warnings remain; they were not suppressed.
- Production behavior is unverified because no deployment or production access was performed.

No commit, push, deployment, dependency upgrade or production-data change was made.
