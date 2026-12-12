# Dev Tracker: Independent Developer Names

Implemented and validated on 12 December 2026 (IST).

## Result

The Assigned Developer / Responsible Person field now accepts an optional plain-text name. Vijay, external developers and contractors can be saved without an employee record, CRM login or permission for the named person. The entered text, including capitalization and surrounding whitespace, is preserved exactly. The existing 200-character name limit remains.

Previously, the form resolved typed names against active CRM employees and submitted employee IDs. The backend accepted ID-based assignments only. That matching and its error message have been removed from the task form.

The Developer filter uses saved developer names directly. Full, partial and case-insensitive matches work without resolving text against employees. Existing search, status, overdue and pagination behavior remains unchanged.

## Compatibility and scope

- The existing task `developer_name` field is reused; no database migration, new collection or bulk record rewrite is required.
- Create and edit APIs accept `developer_name`. New names are stored without a task-level employee ID. Optional blank names are supported.
- Existing ID-only API clients remain supported with their existing validation. Previous request-key fingerprints remain compatible when the new field is omitted or null.
- Existing saved assignment names continue to display, filter and export. Editing an unchanged name preserves its legacy employee link without a lookup. Changing the name stores independent text and clears the task-level employee link.
- Task metadata edits do not rewrite stage responsibilities. Stage responsible users and approval participants remain separate authenticated identities under the existing workflow.
- A developer name grants no CRM access. Users operating Dev Tracker still require the existing authentication and module permissions.
- Employee-directory fetching is retained only for the existing stage responsible-user controls. Creating/editing task names and listing/filtering tasks do not fetch the directory.
- Name changes are recorded in task activity history. Existing histories and records are preserved.
- No employee records, permissions, role mappings, approval rules, auto-assignment or other CRM modules were changed.

## Changed files

| File | Change |
| --- | --- |
| `backend/app/features/dev_tracker/schemas.py` | Optional plain-text developer name on task create/edit; preserve exact whitespace. |
| `backend/app/features/dev_tracker/service.py` | Store independent names; preserve legacy assignments and request keys; record name edits. |
| `frontend/src/features/dev_tracker/DevTrackerPage.tsx` | Submit entered text directly; remove employee matching; keep directory loading confined to stage controls. |
| `frontend/src/features/dev_tracker/DevTrackerPage.test.tsx` | Cover arbitrary, exact-text and blank names without directory access; legacy-name editing. |
| `tests/api/test_dev_tracker.py` | Real-Mongo name persistence, filtering, export, legacy linkage and idempotency regressions. |
| `scripts/dev-tracker-ui-check.mjs` | Exercise external-name creation, persistence and filtering in the existing browser journeys. |
| `docs/DEV_TRACKER_INDEPENDENT_DEVELOPER_NAMES_REPORT.md` | Consolidated implementation and validation report. |

## Validation

Tests used isolated dummy data. No production customer/application records or employee configuration were read or modified.

| Check | Result |
| --- | --- |
| Focused backend Dev Tracker suite, excluding browser cases | **24 passed**, 3 deselected; 62.84 seconds. |
| Backend regression: Dev Tracker, authentication, access control, employee action permissions and permission-flow regressions | **96 passed**, 3 deselected; 168.63 seconds. Includes isolated real-Mongo Dev Tracker tests. |
| Focused frontend Dev Tracker tests | **24 passed**, 2 files; 5.55 seconds. |
| Complete frontend suite | **705 passed**, 124 files; 190.93 seconds. |
| Actual Chrome journeys at 390, 768 and 1366 pixel widths | **3 passed**, 24 deselected; 74.71 seconds. |
| TypeScript `tsc -b` | Passed. |
| ESLint for changed frontend source/tests | Passed. |
| Ruff lint and format checks for changed Python files | Passed. |
| Browser script syntax check | Passed. |
| Production Vite build with `/api/v1` base URL | Passed; 582 modules, 9.82 seconds. |
| Git whitespace check | Passed. |

Backend coverage verifies Vijay, unknown external names, exact whitespace, empty and whitespace-only names, Unicode names, stored/API/export values, and full/partial/mixed-case filters. Tests forbid employee-reference resolution on the independent-name path and compare employee records and permission grants before/after.

Legacy coverage verifies ID-only task creation, previous request fingerprints, duplicate request-key behavior, unchanged legacy-name editing, explicit name replacement, unchanged stage responsibilities and name-change history.

Browser journeys save the exact name `  Vijay - external contractor  `, verify its persistence with a null task employee ID, and exercise mixed-case and partial filtering, refresh, export and the existing stage/approval flow. The existing Daily Update regression journey also passed without changes to its implementation.

Existing tool warnings remain: pytest plugin deprecation, jsdom canvas notices and Vite bundle/comment warnings. They did not fail validation and were not suppressed.

## Manual review

1. Create a task with Vijay or an external person's name; save and refresh. Confirm the same name appears in the table without employee-matching errors.
2. Create a task with the optional name blank.
3. Filter by a full name, partial name and differently capitalized name.
4. Edit an existing legacy task and save its unchanged name; then change it to an external name. Confirm task history and stage responsibilities remain available.

No outstanding feature issues were found. Production deployment was not performed or verified. No commit, push or deployment was made.
