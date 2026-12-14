# Dev Tracker: Further Row Compaction

Implemented on 14 December 2026 (IST), preserving the preceding calendar/layout work.

## Result

The previous desktop row measured approximately **154px**. The updated real-task row measures **87px**, and four fully populated display fixtures measure **87-88px** each: approximately **43% shorter**, allowing roughly **1.75 times as many rows** in the same table height. Actual height remains content-driven; longer names may wrap naturally.

No task information, dates, counts, controls, badge colours or status meanings were removed or changed.

## Changes

- Cell padding is now 4px vertically and 8px horizontally, with header alignment matching the cells.
- Stage contents use 2px gaps. Due and Done dates remain separate readable lines with 14px line height.
- Comments and Update/Review sit beside each other in one compact action strip. The redundant decorative chat icon was removed; the Comments label, count and accessible stage/task label remain.
- Row controls use content-based height with 2px/4px padding and compact typography. The previous forced 30px/40px minimum heights are removed from row controls only.
- Task/developer text and overall status have tighter spacing. Activity and Edit task retain their actions with smaller spacing and padding.
- The table keeps all eight columns and its existing contained horizontal scrolling. Toolbar, filters, pagination, modal controls and other pages are unchanged by this follow-up.

## Files changed for this follow-up

| File | Purpose |
| --- | --- |
| `frontend/src/features/dev_tracker/DevTrackerPage.tsx` | Group stage dates/actions and apply compact table/name classes; preserve every existing handler. |
| `frontend/src/features/dev_tracker/dev-tracker.css` | Table-only padding, typography, spacing and content-based control sizing. |
| `frontend/src/features/dev_tracker/DevTrackerPage.test.tsx` | Verify fully populated rows retain every stage date, comment count, action and developer name. |
| `scripts/dev-tracker-ui-check.mjs` | Enforce shorter rows and validate four adjacent, fully populated display rows without changing stored tasks. |
| `docs/DEV_TRACKER_ROW_DENSITY_REPORT.md` | This report. |

Earlier uncommitted calendar/layout changes remain intact. No backend, API, permission, approval, assignment, history, filter, export or database implementation was changed.

## Validation

| Check | Result |
| --- | --- |
| Relevant frontend tests | **32 passed**, 2 files; 7.17 seconds. |
| TypeScript `tsc -b` | Passed. |
| ESLint on changed frontend source/tests | Passed. |
| Production build | Passed; 9.34 seconds. |
| Real Chrome browser journeys | **3 passed** at 390px, 768px and 1366px; 69.30 seconds. |
| Browser script syntax and Git whitespace checks | Passed. |

Browser checks verify all five stages, dates, comments, Update/Review, Activity, editing, saved-date reopening, approvals, developer filtering and Excel/PDF exports through the existing isolated test infrastructure. Desktop columns continue fitting within the table container; smaller screens retain contained table scrolling.

An additional display-only response fixture renders four adjacent tasks with all five stages, due/completed dates, nonzero comment counts and action buttons. Each row is below 110px, adjacent row bounds do not overlap, and text/buttons fit inside their cells without clipping. These fixtures do not create or edit stored tasks; the real API is restored afterward. Summary counts continue coming from the original server response during this layout-only fixture.

Screenshots were inspected, including the four-row desktop view. No remaining clipping or overlap was observed in the tested layouts. Existing Vite bundle/comment and pytest plugin warnings remain nonfatal and were not suppressed.

No commit, push, deployment or production-data change was performed.
