# Unified transfer management and Daily Follow-up badges

## A. Implementation summary

Extended the existing employee-work-transfer service and collections. Owners can initiate eligible transfers from the existing Leads controls and from Daily Follow-up. Standalone Daily records now use the same transfer system; linked Daily workspaces resolve their canonical intake record rather than creating a second application or transfer chain.

Both Transferred routes use the same current-work query, optional filters, statuses, and ten business columns. Current work excludes records returned to their original employee; all participant-scoped transfer history remains available through the history mode and paginated View History.

The action bar contains Export, Daily Follow-up Data, Transferred, Re-Eligible, Disburse, Top-up, Rejected, and Add record. Six counts come from backend queries, using the matching authorized list predicates. Loading/error states do not invent zero counts.

**Approved lifecycle:** the user explicitly selected immediate assignment and existing save-to-accept behavior. No pending-with-sender workflow or new Reject action was introduced. Existing pending, accepted, and transferred-again meanings remain intact.

## B. Transfer lifecycle

Real disposable MongoDB tests verify:

- Owner initiates a transfer whose actual sender is the previously assigned employee; `initiated_by` records the Owner separately.
- Fresh Leads, My Leads, and Document Collection retain their canonical source and original employee through transfer and return.
- The receiver immediately owns the transferred work, sees it in both Transferred views, and accepts through the existing follow-up save.
- Ordinary Leads and Daily membership excludes work while away. Returning it restores original-module membership without changing the business stage.
- A standalone Daily record returns with the same ID and the receiver's saved remarks, dates, and history.
- Transfer-generated follow-ups for a Document Collection record do not become ordinary Daily records on return.
- Existing transfer chains without new origin metadata remain readable; original employee membership is resolved through the first immutable transfer.
- Existing self-transfer, invalid destination, stale-version, participant privacy, transaction rollback, request-retry, and concurrent-write tests remain in place.

A returned transfer still follows the existing save-to-accept rule. Its original working record is immediately back in its source module; the pending return can be accepted using Update in All transfer history.

## C. Complete data preservation

Transfers update assignment and transfer tracking on existing records inside the existing transaction mechanism. They do not recreate customers, applications, documents, or financial records. Canonical Customer assignment remains separate from the existing operational employee-transfer exception.

The document-access test uses the real authorized application-document API: the receiver receives the original document ID and private download reference; the previous employee and an unrelated employee are denied while it is transferred. Returning it restores authorized access. The original document record, object key, verification status, application ID, and Customer ID remain unchanged. Test signing uses synthetic private references; no real S3 object is downloaded, copied, or deleted.

Existing application details/documents are opened through the existing staff component and its permissions. Remarks, comment history, follow-up dates, transfer events, financial relationships, and audit records stay attached to their original records. Transfer acceptance and history do not manufacture duplicate comments or financial events.

## D. Backend changes

- Existing `/leads/employee-transfers/identity`, employees, eligibility, create, list, work/save, and history services are extended; there is no second transfer collection.
- Record selection supports `daily` alongside lead/application. The dialog preserves the requested entity through preview and submission; the server resolves exact links.
- New optional immutable transfer metadata: `source_module` and `original_employee_id`. No schema migration, backfill, or index operation is introduced.
- Shared original-module placement joins use existing transfer IDs and the indexed record-key/sequence chain. Installations without transfer history retain their previous query plan.
- The list accepts optional current-work and Daily filter parameters. The old default API remains history-compatible; the UI explicitly requests current work.
- History supports optional page/page-size parameters while preserving the legacy unpaginated response when those parameters are absent. State/event reads are batched rather than fetched once per history row.
- `/daily-operations/follow-up-counts` invokes the actual Daily list predicates in count-only mode, bypassing item enrichment, full histories, related-record loading, and pagination. Transferred counts use the current transfer predicate and unique record keys.
- A necessary Daily search guard prevents a missing Customer profile lookup from erasing a standalone name before server filtering. This keeps actual rows and counts consistent.

## E. Frontend changes

- Existing transfer tools/dialog support Owner eligibility and standalone Daily row/bulk transfer controls.
- Transfer controls are mounted only for Daily Follow-up, not unrelated Daily screens.
- Leads and Daily Transferred pages share the same API query, exact columns, current-work/history modes, filters, update form, transfer dialog, and history pagination.
- Columns: Date; Loan Type; Bank / NBFC; CX Name; CX Number; Today Case Status; Employee Name; Next Follow-up; Re-Eligible Date; Actions.
- Original IDs, sender, recipient, reason, dates, state, source, and event history remain accessible in View History. Current assignment is displayed rather than substituting the previous sender.
- Private application details reuse the existing authorized staff view. Incoming/outgoing indicators retain their existing colors.
- Successful transfers and follow-up saves refresh transfer views and invalidate Daily queries/counts. Focus/periodic refresh remains available.
- Six backend badges wrap using existing buttons and theme. Failures show an explicit retry state rather than fabricated zero values.

## F. Badge-count results

One isolated employee test verifies these actual counts, against each corresponding backend list:

| Daily | Transferred | Re-Eligible | Disburse | Top-up | Rejected |
|---:|---:|---:|---:|---:|---:|
| 3 | 1 | 1 | 1 | 1 | 1 |

Turning off the fixture's Top-up eligibility changes Top-up to 0 while Disburse stays 1. A name filter reduces ordinary Daily work to the matching record and transferred work to 0. Transferred work is counted once from current assignment and active transfer identity, including immediate-assignment pending work; old events and returned records are not counted as current work.

Owner counts retain existing Owner-wide visibility. Employee counts retain existing assignment and permission boundaries. Normal Daily and Re-Eligible/Rejected counts retain the existing Customer grouping, while financial views retain their existing per-record semantics. No new financial or eligibility calculation is implemented.

## G. Files changed

| File | Purpose |
|---|---|
| `backend/app/features/employee_transfers/service.py` | Owner initiation, standalone Daily graph, source metadata, assignment/date/history preservation. |
| `backend/app/features/employee_transfers/schemas.py` | Additive Daily selection type. |
| `backend/app/features/employee_transfers/router.py` | Owner-capable existing routes; optional current-work, filter, and history pagination parameters. |
| `backend/app/features/employee_transfers/eligibility_reads.py` | Bounded Daily/link snapshots using the existing validator. |
| `backend/app/features/employee_transfers/views.py` | Shared current/history reads, complete working-row display, count-only mode and batched history. |
| `backend/app/features/employee_transfers/placement.py` | Shared original-module membership and legacy-chain compatibility. |
| `backend/app/features/leads/repository.py` | Apply identical placement before ordinary list pagination and counts. |
| `backend/app/features/leads/service.py` | Legacy Document Collection and badge placement consistency. |
| `backend/app/features/leads/document_collection.py` | Grouped Document Collection placement before grouping and pagination. |
| `backend/app/features/daily_operations/service.py` | Count-only existing predicates; normal Daily placement; standalone name-search guard. |
| `backend/app/features/daily_operations/identity.py` | Honor exact standalone transferred-row operational assignment. |
| `backend/app/features/daily_operations/router.py` | Six authorized counts from existing list implementations. |
| `frontend/src/features/employee_transfers/api.ts` | Additive Daily references and working-row metadata types. |
| `frontend/src/features/employee_transfers/TransferTools.tsx` | Owner capability and transfer refresh events. |
| `frontend/src/features/employee_transfers/TransferDialog.tsx` | Preserve requested source and trigger consistent refresh. |
| `frontend/src/features/employee_transfers/TransferredPage.tsx` | Shared table, current/history modes, existing actions and paginated history. |
| `frontend/src/features/employee_transfers/Transfers.test.tsx` | Owner controls and cross-route table/query contracts. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Existing transfer controls, six badges, filters, invalidation and explicit errors. |
| `frontend/src/features/daily_operations/DailyOperations.test.tsx` | Badge order, backend counts, refresh and failure display. |
| `tests/api/test_employee_transfers.py` | Existing regression assertions on real MongoDB; Owner initiation; updated shared-view expectations. |
| `tests/api/test_unified_transfer_badges.py` | Source/return, identity, document access, counts, filters, legacy and history scenarios. |
| `tests/api/test_unified_transfer_browser.py` | Disposable browser fixture and real eligibility-worker simulation. |
| `scripts/unified-transfer-workflows-check.mjs` | Owner/employee browser journeys, documents, returns, both routes, badges and screenshots. |
| `docs/UNIFIED_TRANSFER_AND_DAILY_BADGES_REPORT.md` | Consolidated implementation and validation evidence. |

## H. Testing results

Final validation results (separate runs overlap; counts are not added together):

| Validation | Actual result |
|---|---|
| Focused transfer + new database scenarios | 20 passed; subsequent expanded new-scenario run: 9 passed; document-version authorization follow-up: 1 passed. All use isolated real MongoDB. |
| Final transfer, badge, Daily and DC HTTP backend batch | 63 passed; 1 opt-in check skipped. |
| Initial backend regression batch | 54 passed; 1 opt-in check skipped. |
| Broader ownership, Daily and Document Collection batch | 72 passed; 3 skipped; 1 independently reproduced baseline failure. |
| Focused frontend controls/table/badges | Final affected-controls run: 46 passed. |
| TypeScript | Passed on final source before successful production build. |
| ESLint | 0 errors; 8 existing fast-refresh warnings. |
| Ruff | Passed. |
| Production build | Passed; existing Zod annotation and bundle-size warnings. |
| Full frontend regression | 141 files / 814 tests passed. |
| Browser E2E / responsive | Passed: six journeys at each of 390, 768, 1366, 1920px (24 viewport journeys). Zero page, console or server errors. |
| Final changed-file ESLint | Passed, zero errors/warnings in changed frontend files. |
| Git diff check | Passed. |

**Baseline failure, not changed:** `test_assignment_existing_contracts.py::test_grouped_http_records_empty_pagination_filters_and_counts` fails at the unchanged assertion expecting 2 parent rows where the prior Customer grouping returns 1. The exact same `1 != 2` failure was reproduced from an untouched `git archive` of starting HEAD `9d925bf7306c9f11b5af83f34ffa9fd22f0b409b`, in the ignored local test cache. That assertion and its fixture were not weakened.

Development-stage test fixture/setup, selector, and implementation failures were corrected and rerun. The final runs above are claimed as passing. Skipped checks are not counted as passes.

## I. Scope confirmation

No production access, data mutation, environment/configuration change, deployment, restart, commit, or push. No production migration, index operation, backfill, record deletion, storage-object copying, financial recalculation, permission grant, or role change. Permission grants used in tests belong exclusively to disposable fixtures. Test cleanup only removes its owned temporary databases.

The working tree was clean at the start. The previously completed UI assignment was already committed by the user and is preserved. Changes are restricted to transfer management, original-module placement, requested Daily badges and their tests/report.

## J. Git status

Branch: `main`. Starting/current commit: `9d925bf7306c9f11b5af83f34ffa9fd22f0b409b`. All work remains uncommitted. Generated TypeScript metadata was restored to baseline bytes. `git diff --check` passed. Scope review verified 19 modified files and 5 new files, all listed in section G.

## K. Outstanding issues and boundaries

- The independently reproduced baseline grouped-customer test remains failing; no unrelated test assertion was changed.
- Per the user's explicit clarification, transfer rejection and pending-with-sender acceptance are intentionally not implemented.
- Existing transfer eligibility remains enforced: active employee targets, assigned loan-intake records, released Partner applications, consistent linked ownership, and supported Daily relationships. This does not grant permission to transfer already-processed/protected loan cases through an intake-only transfer path; existing financial/management workflows remain authoritative.
- Existing private-document authorization and external storage remain unchanged. Tests verify authorized private references and metadata using synthetic storage; they do not access a real storage provider or production KYC files.
- Legacy transfers lacking stored source metadata use their immutable origin employee and existing canonical workflow; no historical stage is fabricated or backfilled.
- Existing lint/build warnings and opt-in test skips are reported separately from new failures.


### Final browser evidence

The final run completed in 171.23 seconds. Each width independently performed Owner initiation, employee Document Collection transfers and returns, authorized document checks, standalone Daily editing and return, shared transfer-state comparisons, and badge/status interactions. The extra badge assertion verified ordinary Daily = 0 and Transferred = 1 while the receiver held the work, followed the Transferred badge into the matching record, and verified Daily = 1 / Transferred = 0 after return.

Rejected and Re-Eligible transitions were saved through the actual form; Top-up was enabled on an existing disbursed test application. Disburse and Top-up badges were compared to their corresponding backend list totals. The existing fixture has seven Daily disbursement records, with its eighth disbursement in Loan Progress; the browser assertion uses actual list totals. Existing financial metrics were unchanged by the Top-up edit. Eligibility scheduling and private storage used owned local test doubles around the existing services and authorization, with no external provider calls.

Screenshots and per-width JSON: `frontend/node_modules/.cache/unified-transfer/browser/`. Full frontend log: `frontend/node_modules/.cache/unified-transfer/frontend-final-tests.log`. Baseline reproduction source: ignored `frontend/node_modules/.cache/unified-transfer/baseline/`.

### Final uncommitted status

```text
 M backend/app/features/daily_operations/identity.py
 M backend/app/features/daily_operations/router.py
 M backend/app/features/daily_operations/service.py
 M backend/app/features/employee_transfers/eligibility_reads.py
 M backend/app/features/employee_transfers/router.py
 M backend/app/features/employee_transfers/schemas.py
 M backend/app/features/employee_transfers/service.py
 M backend/app/features/employee_transfers/views.py
 M backend/app/features/leads/document_collection.py
 M backend/app/features/leads/repository.py
 M backend/app/features/leads/service.py
 M frontend/src/features/daily_operations/DailyOperations.test.tsx
 M frontend/src/features/daily_operations/DailyOperationsPage.tsx
 M frontend/src/features/employee_transfers/TransferDialog.tsx
 M frontend/src/features/employee_transfers/TransferTools.tsx
 M frontend/src/features/employee_transfers/TransferredPage.tsx
 M frontend/src/features/employee_transfers/Transfers.test.tsx
 M frontend/src/features/employee_transfers/api.ts
 M tests/api/test_employee_transfers.py
?? backend/app/features/employee_transfers/placement.py
?? docs/UNIFIED_TRANSFER_AND_DAILY_BADGES_REPORT.md
?? scripts/unified-transfer-workflows-check.mjs
?? tests/api/test_unified_transfer_badges.py
?? tests/api/test_unified_transfer_browser.py
```
