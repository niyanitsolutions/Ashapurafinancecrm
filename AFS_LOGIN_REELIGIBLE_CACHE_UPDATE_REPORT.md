# Customer login, Re-Eligible dates, saved rows and page caching

Date: 24 December 2026. Baseline: `c1a98dd`. Local implementation only. No commit, push, deployment, production restart or production data changes.

## Scope and status

The working tree was clean before this assignment. The earlier performance changes are part of the existing baseline and have not been reverted. The implementation is limited to the customer button order, Re-Eligible form/persistence compatibility, Daily Update save refresh, relevant list caching, and their tests.

| Task | Status | Implementation |
| --- | --- | --- |
| Customer Register/Login order | PASS | Register precedes Login in the customer PIN form. Existing classes, link, submit handler and responsive CSS remain unchanged. Employee and Partner forms were not edited. |
| Re-Eligible date automation | PASS | Local calendar-day arithmetic, six duration options, optional metadata, remarks/date validation and persistence. |
| Saved table changes | PASS | Confirmed writes invalidate relevant queries. Daily Update awaits authoritative list revalidation before closing its successful edit form. |
| Navigation cache/freshness | PASS | React Query caches exact user/role/filter/page scopes; background revalidation, polling, mutation invalidation and session clearing are implemented. Measured browser evidence is recorded below. |

## Findings and implementation

The customer PIN form originally rendered its submit button before its existing registration link. Only that JSX order was swapped. Authentication, recovery, OTP, registration, redirects and other login forms retain their existing handlers.

The inspected Re-Eligible form had only a manually entered date; no duration selector existed in this checkout. The requested 3/6/9/12 Months, Custom and No options were added without changing the Follow-up Status options or removing fields. The optional `reeligible_period` API/document field stores the choice; existing records without it open as Custom with their original date. There is no migration, backfill or index operation.

Presets calculate from the browser's current local calendar date, at local noon using `setDate`, and format canonical dates without UTC slicing. They recalculate on each selection change. The date control remounts when duration changes, so No also clears invalid custom draft text and stale browser validity. Preset date fields are disabled for manual changes; Custom enables manual editing and retains the current date. No clears the date and stores an inactive eligibility timer. The Follow-up Status remains Re-Eligible; the existing worker only transitions dated, waiting records. Existing business-date storage and table formatting remain unchanged.

| Starting local date | +90 days | +180 days | +270 days | +365 days |
| --- | --- | --- | --- | --- |
| 24/12/2026 | 24/03/2027 | 22/06/2027 | 20/09/2027 | 24/12/2027 |
| 10/01/2027 | 10/04/2027 | 09/07/2027 | 07/10/2027 | 10/01/2028 |
| 01/12/2023 | 29/02/2024 | 29/05/2024 | 27/08/2024 | 30/11/2024 |

Remarks are mandatory for Re-Eligible saves in the form and backend. Custom/preset dates are validated through the existing date control and typed backend calendar-date model; No rejects a contradictory nonempty date. Dynamic status labels are additionally validated after existing backend status resolution. Existing import validation permits No without a date and otherwise keeps the original required-date rule.

Daily Update already used React Query; Leads, Document Collection and Transferred previously discarded page-local results on navigation. They now reuse the existing QueryClient. Document Collection caches both customer groups and bounded expanded-application pages; filter choices are cached separately and still start after the initial rows settle.

The successful save response is a record, whereas relevant tables can be filtered, grouped customer projections with workflow membership, aggregates and counts. Blindly merging that record into every table would risk incorrect membership/totals. Instead, confirmed saves invalidate the relevant projections and Daily Update awaits their authoritative revalidation before closing the modal. No optimistic success or application reload is used. A failed write preserves the form and existing errors. Search, filters and pagination keys are not reset by a save.

## Cache and freshness policy

- Cached rows remain in memory for ten minutes after their last observer unmounts. They are not persisted to browser storage.
- Keys include the existing user/session identity, role where newly introduced, module, filter/search values, workflow and page/page size. Different scopes do not use placeholder rows from another key.
- Cached rows display immediately on return; stale results revalidate on mount, focus and reconnect. Background failures retain usable rows with an error rather than replacing them with a blank loading screen.
- Leads and Transferred poll every 15 seconds; Daily Update and Document Collection records poll every 30 seconds. React Query suspends those timers in hidden tabs and deduplicates in-flight reads. Expanded applications use the same policy. Filter choices use a 60-second freshness window and no periodic full-cohort poll.
- Confirmed relevant create/edit/delete/transfer/assignment API writes emit a payload-free local event. Only record-page, Daily Update and relevant financial-summary queries are invalidated. Read requests, auth calls, previews and failed writes do not announce a successful change.
- Same-turn invalidations from a successful transport call and its form callback are batched. A later write can still cancel an older in-flight revalidation. Existing transfer-change events remain supported.
- Logout, session expiration and explicit account changes clear the QueryClient through a payload-free session event. Authentication and authorization decisions are unchanged. Backend permissions still govern every request.
- No WebSocket/SSE infrastructure was introduced. Changes by another session become visible through the existing-style controlled polling, not a claim of instantaneous real time. The existing Leads/loan count APIs and 15-second cadence are retained; their results now participate in the same cache and mutation invalidation instead of separate page-local polling state.

## Exact files and purposes

| Files | Reason |
| --- | --- |
| `frontend/src/features/auth/components/PinAuthPanel.tsx` | Customer action order only. |
| `frontend/src/features/auth/components/PinAuthPanel.test.tsx` | Order, existing registration target and submit semantics. |
| `frontend/src/features/daily_operations/reeligibleDates.ts` | Local fixed-day preset calculation and duration options. |
| `frontend/src/features/daily_operations/reeligibleDates.test.ts` | Both supplied examples, leap boundary, empty nonpresets and timezone runs. |
| `frontend/src/features/daily_operations/RecordForm.tsx` | Duration interaction, mandatory remarks, persisted period and awaited success callback. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Shared cache policy, authoritative save refresh and retained rows on background errors. |
| `frontend/src/features/daily_operations/DailyOperations.test.tsx` | Selection transitions, failed-save preservation and confirmed row refresh under search/page 2. |
| `backend/app/features/daily_operations/schemas.py` | Optional duration metadata, valid No/date pairing and mandatory remarks. |
| `backend/app/features/daily_operations/service.py` | Resolved-status validation and inactive timer for No. |
| `backend/app/features/daily_operations/transfers.py` | Existing spreadsheet validation compatibility with No. |
| `frontend/src/shared/recordCache.ts` | Scoped cache policy and batched relevant invalidation/session listeners. |
| `frontend/src/shared/recordCache.test.tsx` | Immediate cache return, key isolation, invalidation, session clearing, hidden polling and no overlapping poll. |
| `frontend/src/shared/api/client.ts` | Payload-free event after confirmed relevant mutations; API envelope/auth retry behaviour retained. |
| `frontend/src/shared/api/client.cache.test.ts` | Success-only event and unchanged API envelope assertions. |
| `frontend/src/app/providers.tsx` | Install cache listeners under the existing provider. |
| `frontend/src/features/auth/context.tsx` | Cache-clearing event on explicit session replacement/clear. |
| `frontend/src/features/leads/api.ts` | Optional AbortSignal for the existing list/count APIs. |
| `frontend/src/features/leads/pages/LeadsLayout.tsx` | Cache existing badge counts and refresh them with relevant successful writes; retain permissions and 15-second cadence. |
| `frontend/src/features/leads/pages/LeadsLayout.test.tsx` | Query provider and isolated identity for existing navigation/count assertions. |
| `frontend/src/features/leads/pages/LeadListPage.tsx` | Cache existing list responses and retain filtering/paging/last-page correction. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Cache groups, expanded pages and filter choices. |
| `frontend/src/features/employee_transfers/TransferredPage.tsx` | Cache exact transfer scopes with cancellation and existing 150 ms debounce/15-second freshness. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.test.tsx` | Query provider setup and scheduler drain; original assertions retained. |
| `frontend/src/features/leads/pages/LeadListPage.test.tsx` | Query provider and isolated auth test scope; assertions retained. |
| `frontend/src/features/leads/pages/EmployeeLeadActions.test.tsx` | Query provider and isolated employee scope; existing action-permission assertions retained. |
| `frontend/src/features/employee_transfers/Transfers.test.tsx` | Query provider and isolated auth scope; existing cancellation/visibility assertions retained. |
| `tests/api/test_login_reeligible_cache.py` | Owned real MongoDB duration roundtrip, history, clearing, validation and employee isolation. |
| `tests/api/test_login_cache_registration.py` | Reuse unchanged registration/OTP/concurrency assertions on an owned database with captured SMS. |
| `tests/api/test_login_cache_browser.py` | Disposable real API/database browser fixture and cleanup. |
| `frontend/scripts/login-cache-browser.mjs` | Desktop/mobile customer login, Owner/Employee saves, cache navigation and measured external-write polling. |
| `AFS_LOGIN_REELIGIBLE_CACHE_UPDATE_REPORT.md` | Consolidated report. |

## Validation evidence

All database integration writes use an owned temporary loopback MongoDB replica set. No configured CRM database is used. Browser requests reach the real local FastAPI application and fixture database; API response records are not mocked. A test-only CSP prevents external network calls. SMS transport is captured by the existing registration fixture. The browser build uses a temporary relative API base under an ignored cache directory; deployed configuration and environment files are unchanged.

Local evidence is under `frontend/node_modules/.cache/`:

| Check | Result / evidence |
| --- | --- |
| Relevant frontend unit/component tests | 183 passed across 25 files, `login-cache-tests.log`. |
| Date tests under UTC+14 and America/Los_Angeles | 3 passed in each timezone, `login-cache-timezone-east.log` / `login-cache-timezone-west.log`. |
| Daily Update/backend regressions and real duration persistence | 65 passed, `login-cache-backend.log`. |
| PIN/authentication and real registration/OTP regressions | 33 passed, `login-cache-auth-backend.log`. |
| TypeScript | PASS; no TypeScript errors, `login-cache-types.log`. |
| ESLint | Zero errors, eight existing warnings in unchanged files, `login-cache-lint.log`. |
| Ruff | PASS; all checks passed, `login-cache-ruff.log`. |
| Production frontend build | Passed, `login-cache-build.log`. Existing bundle-size warnings remain. |
| Browser-specific local build | Passed, `login-cache-browser-build.log`. |
| Actual browser integration | PASS; one integrated 89.50-second journey, desktop 1440 px / mobile 390 px, `login-cache-browser.log`, `login-cache-browser/results.json` and screenshots. |

No existing test assertions were weakened or removed. New provider setup adapts existing tests to the reused application QueryClient. A fake-timer test drains React Query's notification scheduler before making its original late-response assertion. Browser-fixture corrections supplied the existing Leads navigation catalog and checked preserved history after a later external write, rather than expecting overwritten remarks to remain current.

## Browser timings

| Browser measurement | Owner / desktop | Employee / mobile |
| --- | --- | --- |
| First Daily Follow-up rows, including navigation/auth bootstrap | 1095 ms | 1082 ms |
| Successful save response to updated visible row | 222 ms | 222 ms |
| Return to cached Document Collection | 281 ms | 624 ms |
| Document Collection background revalidation complete | 997 ms | 1785 ms |
| Return to cached Daily Follow-up | 155 ms | 418 ms |
| Return to cached Fresh Leads | 132 ms | Not separately timed |
| Separate authenticated write to visible updated follow-up | 30202 ms | 29850 ms |

Every recorded cached return appeared before the background list response. The same-tab Owner logout followed by Employee login passed: the Owner's exclusive customer rows were absent before and after the Employee response. At both login widths, the existing registration route, invalid registration validation, invalid PIN/recovery handling and successful actual customer PIN login passed. Employee/Partner login forms retained their existing controls. The existing mobile stacking breakpoint is preserved: where actions stack, Register is first; where side by side, Register is left.

Owner and Employee journeys verified all date presets, Custom editing, No clearing, mandatory remarks, actual database persistence, immediate saved-row updates and a separate authenticated request becoming visible without refresh. Page runtime errors were absent. First-row measurements use real data, not a mocked or empty response. This measures response-to-DOM visibility rather than a compositor-level paint trace.

Timings are local observations, not a production latency guarantee. The navigation test adds 700 ms of browser network latency and explicitly requires cached rows to be visible before the background list response. First visits, save-response-to-visible-row, cached returns, revalidation completion and external-request-to-visible-row are measured separately.

## Reproduction and review

Frontend suite: `vitest run src/features/daily_operations src/features/leads/pages src/features/employee_transfers/Transfers.test.tsx src/features/auth src/shared/recordCache.test.tsx src/shared/api/client.cache.test.ts src/shared/api/client.pin.test.ts src/features/customer/pages/RegisterPage.test.tsx --maxWorkers 2`. The commands run from `frontend` through the existing local Node runtime. TypeScript uses `tsc -b`, lint uses `eslint .`, and the production build uses `vite build`.

Backend regression suite: `pytest -c backend/pyproject.toml tests/api/test_login_reeligible_cache.py tests/api/test_daily_reeligible.py tests/api/test_daily_operations.py tests/api/test_daily_simple_entry.py tests/api/test_daily_update_navigation.py -q --no-header` with `PYTHONPATH=backend;tests/api` and `AFS_PARTNER_MONGO_CHECK=1`. Registration/auth suite: `tests/api/test_login_cache_registration.py tests/api/test_pin_auth.py`. The owned browser test additionally requires `AFS_LOGIN_CACHE_BROWSER=1` and the local browser build described above. Test opt-ins never point to a production connection.

Browser timing coverage is specifically Fresh Leads, Document Collection and Daily Follow-up. Other Daily Update areas, filters, pagination, transfer actions and unsuccessful saves are covered by the frontend/backend regression suites and shared cache-policy tests, rather than a separate latency benchmark for every possible tab/action combination. Hidden polling and slow-request deduplication are tested through React Query's focus manager and controlled timers. The browser external update is a separate authenticated API request, not a second human-operated browser. In the Employee journey, a different Owner identity performs that update while the Employee page stays open and its assignment remains unchanged; the Employee then sees it through polling.

Generated TypeScript build-info is restored to its original baseline bytes. `git diff --check` passes. The final TypeScript, ESLint, normal build, browser build and frontend test exit codes are all zero (`login-cache-check-exits.json`). Existing dependency deprecation warnings, eight ESLint warnings and build chunk-size warnings remain; no assertions or checks were disabled to suppress them.

## Limitations and deployment

No production traffic, production latency, production database execution plans or every production data distribution was measured. The supplied assignment's 10,000-record test remains deferred. This batch uses small disposable fixtures for functional cache/save journeys; it does not reclassify the earlier large-volume performance findings as resolved.

The existing application has no tenant discriminator on these records. The tests verify existing installation boundaries, Owner access, forced Employee visibility and session isolation; they do not claim a newly implemented multi-tenant architecture.

Cross-session freshness depends on the visible page's polling interval plus request/render time. Hidden tabs defer polling and revalidate on return. Cache loss on a full browser reload is intentional; in-memory caching is for SPA navigation. No new persistent/offline database was added.

Deploy the frontend/backend changes together because older strict backend validators reject the new optional duration property. No migration, production index operation, permission change, background-worker redesign or configuration change is required. Existing worker scheduling remains responsible for due Re-Eligible transitions. The user will handle deployment separately.
