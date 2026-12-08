# Employee Lead / Customer Transfers — Implementation Report

Review date: 8 December 2026. All changes and validation are local. No commit, push, deployment, production migration, production restart, or production data change was performed.

## Workflow

Active employees can transfer their own eligible loan-intake leads or customer applications, individually or in batches of up to 100. Fresh Leads, My Leads, and Document Collection retain their existing actions and add separate transfer selection/actions. The destination search displays active employee names and codes, excludes the sender, and requires explicit confirmation.

Confirmation changes assignment immediately and creates a Pending Acceptance transfer. Leads → Transferred shows incoming/outgoing transfers with search, direction/status filters, pagination, history, and loading/error/empty states. Update opens the existing Daily Follow-up form. Opening or cancelling the form does not accept the transfer or create a follow-up. A successful save creates/reuses the canonical follow-up and accepts the transfer in the same transaction. Daily Update → Transferred shows accepted work still assigned to that recipient. Accepted work can be transferred again.

Original lead, application, customer, and follow-up identities are preserved. Customer applications are the assignment unit; the customer master is never cloned or reassigned. A linked lead/application pair and any eligible intake workflow assignment mirror move together. Stages, application submission status, customer data, and loan processing state are not advanced by a transfer.

## Ownership and transaction guarantees

- Sender identity comes from authentication and the active Employee profile, never a client sender ID. Current ownership is checked for every selected source and linked assignment mirror.
- The preview returns the current source version. Confirmation uses compare-and-set ownership/version updates inside one Mongo transaction. Bulk transfer is all-or-nothing, including transfer rows, operational states, events, existing workspace reassignment, audit entries, and retry receipts.
- A UUID request key and payload fingerprint protect confirmation retries. Acceptance/update has a separate UUID receipt and fingerprint. Reusing a key for different details fails. Competing transactions return a refresh/retry conflict without partially committing.
- Pending incoming work cannot be transferred again until accepted. Subsequent transfer preserves the previous transfer reference and increases the sequence. A lead gaining its first application retains the original history chain.
- Existing Daily Follow-up helpers join the outer transaction through a feature-local session adapter. Acceptance uses the existing validations, status/bank catalogues, save/history/audit logic, and canonical workspace linkage. It never creates a parallel follow-up system.
- The existing workspace version is checked before saving. Ownership is also written under compare-and-set, serializing acceptance against reassignment/retransfer. Failed validation or audit rolls back materialization, follow-up changes, and acceptance together.

## Privacy and authorization

No global permission definitions, permission IDs, role mappings, grants, Employee pages, or Employee navigation were changed. Transfer routes use an additive feature-level capability for authenticated active employees with active Employee profiles. It is valid only for the current recipient and exact current transfer/workspace. It does not grant ordinary module access or option-management rights.

List queries scope participants before lookup/filter/pagination. Details and history repeat participant authorization. A former sender/recipient can see only the transfer edges in which they participated, with immutable reference/name snapshots and lifecycle events; they cannot edit current work or inspect other edges merely because they participated earlier. The shared participant sees both edges; the Owner can inspect the full chain. Owner read access does not authorize employee transfer creation or recipient acceptance.

Historical DTOs omit phone numbers and full CRM documents. Mobile search is permitted only against work currently assigned to the caller. Daily fields are returned only for the current recipient. Read-only destination information is limited to name, employee code, and ID. Unauthorized IDs return a generic unavailable/not-found response. Scoped lookups return only the recipient's own employee identity; status/bank catalogues are read-only.

Employees with no ordinary Leads/Daily permissions can use the new tab URLs (`/leads/transferred`, `/daily-operations/transferred`), including their narrowly scoped Update form. Existing sidebar visibility and ordinary page/API permissions are preserved. No new sidebar grants or navigation entries are created.

## Additive database changes

New collections:

| Collection | Purpose |
| --- | --- |
| `employee_work_transfers` | Immutable transfer snapshots, source reference, sender/recipient, reason, initiator/time, sequence, previous transfer, batch UUID |
| `employee_work_transfer_states` | Current lifecycle status, accepting user/time, canonical Daily ID, version |
| `employee_work_transfer_events` | Append-only created/accepted/transferred-again events |
| `employee_work_transfer_batches` | Confirmation UUID/fingerprint/result receipts |
| `employee_work_transfer_updates` | Follow-up save/acceptance UUID/fingerprint/result receipts |

New indexes cover unique `(record_key, sequence)`, sender/date, recipient/date, batch ID, state/status/acceptance date, and event transfer/date. Receipt collections use Mongo's unique `_id`. They are installed through the existing startup index mechanism; no existing indexes or collections are replaced. No backfill or destructive migration is required.

Transferred assignment-bearing documents gain optional `active_work_transfer_id` and `work_transfer_sequence`, plus existing assignment provenance/version updates. Existing linked workspace assignment/name/version changes only when its source is transferred. Destination Employee/User documents gain an additive `work_transfer_revision` counter to serialize confirmation with concurrent account-status writes. Existing documents outside a confirmed transfer are unchanged.

Mongo transactions require the existing transaction-capable replica-set deployment. There is no non-atomic standalone fallback. No production startup or migration was run.

## APIs

All added below `/api/v1/leads/employee-transfers`:

| Method/path | Purpose |
| --- | --- |
| `GET /identity` | Current feature Employee identity |
| `GET /employees?search=…` | Search eligible active destinations, maximum 50 results |
| `POST /eligibility` | Check up to 100 source references and obtain current versions |
| `POST /` | Confirm single/bulk transfer with UUID, destination, reason, explicit confirmation |
| `GET /` | Scoped list; direction, status, search, daily, page, page_size |
| `GET /{id}` | Participant/Owner detail and lifecycle events |
| `GET /{id}/history` | Participant-filtered source chain |
| `GET /{id}/follow-up` | Unsaved preview or existing canonical follow-up |
| `PUT /{id}/follow-up` | Existing FollowUpUpdate fields plus UUID; atomic save/accept |
| `GET /{id}/lookups` | Recipient-only form lookup |
| `GET /{id}/options/{status\|bank}` | Read-only scoped existing options |

Existing public API contracts remain unchanged. The linked-workspace helper receives internal-only optional source/preview arguments; HTTP callers cannot provide them through its existing request schema.

## Validation

- **Transfer backend: 12 passed across the completed runs (11-test replica/API suite plus the added independent-application test).** Includes bulk/single ownership changes, incoming/outgoing lists, unrelated participant denial, stale version/self/inactive/invalid destination and source rejection, no-grant API access, duplicate requests, pending retransfer denial, canonical workspace reuse, application/lead mirrors, subsequent transfer and participant-filtered immutable history, application conversion after transfer, and a customer application without a lead (customer master unchanged).
- **Real disposable Mongo replica set:** acceptance retries and simultaneous acceptance, competing bulk ownership changes, injected transfer-audit failure rollback, and injected acceptance-audit failure rollback passed. Assertions verify no duplicated lead/customer/follow-up and no partial ownership or accepted state. The isolated fixture starts and stops its own loopback Mongo process; existing databases/services are untouched.
- **Existing backend regression:** 83 passed across `test_access_control.py`, `test_employee_action_permissions.py`, `test_assignment_enhancement.py`, and `test_daily_operations.py`. Another **153 passed** across `test_leads.py`, `test_unified_operations.py`, and `test_targeted_improvements.py`. Total existing backend regression checks: **236 passed**.
- **Frontend:** 103 passed across 13 files covering Leads pages, Daily Operations, existing form components, and the initial transfer tests; two additional transfer tests passed subsequently (5 transfer tests total; 105 frontend checks across the completed runs), covering explicit confirmation, eligible-only actions, bulk selection, status/empty/update rendering, error display, and UUID reuse on retry.
- Two existing navigation assertions now explicitly retain the original five/one authorized tabs and additionally assert the new Transferred link. Existing permission-denial and functional-tab assertions were retained. No tests were deleted, disabled, or skipped to accommodate implementation.
- **Responsive Chrome/Playwright:** both new tabs, transfer dialog, and existing Update form passed at 390, 768, and 1366 pixels, with no document horizontal overflow or browser runtime errors. This UI check uses API fixtures; backend authorization/transaction guarantees are tested separately above. Script: `scripts/check-employee-transfers-ui.mjs`, against a local production preview on port 18786. Screenshots are local ignored cache artifacts.
- TypeScript validation and production Vite build passed. Vite reported existing dependency annotation warnings and the bundle-size advisory. Changed frontend files passed ESLint. Full frontend ESLint passed with 0 errors and 8 existing Fast Refresh warnings in untouched files.
- Changed backend files passed Ruff. Full backend Ruff reports one existing import-order issue in untouched `backend/app/worker/worker_settings.py`; no unrelated formatting change was made.

Representative commands (PowerShell environment uses `PYTHONPATH=backend;tests/api`, `DEBUG=false`):

```text
AFS_PARTNER_MONGO_CHECK=1 backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_employee_transfers.py -q
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_access_control.py tests/api/test_employee_action_permissions.py tests/api/test_assignment_enhancement.py tests/api/test_daily_operations.py -q
frontend/node_modules/.cache/voice-node22/node.exe scripts/check-employee-transfers-ui.mjs
# From frontend/:
node_modules/.cache/voice-node22/node.exe node_modules/vitest/vitest.mjs run src/features/employee_transfers src/features/daily_operations src/features/leads/pages --maxWorkers=2
node_modules/.cache/voice-node22/node.exe node_modules/typescript/bin/tsc -b --noEmit
node_modules/.cache/voice-node22/node.exe node_modules/vite/bin/vite.js build
```

## Limitations and deliberate boundaries

Cancellation is omitted: safely restoring ownership would need additional conflict checks against subsequent CRM edits and assignment events. No cancellation endpoint or misleading Cancelled status is offered.

Only consistent loan-intake sources are eligible. Insurance, records moved into Loan Management, terminal/deleted records, pending assignment events, unreleased partner applications, ambiguous multiple-application relationships, missing customer linkage, and ambiguous/deleted/noncanonical follow-up relationships are rejected for Owner review. This preserves existing Insurance and Loan Management workflows. A customer without an eligible application is not a standalone transfer unit. Legacy records without usable stored versions cannot pass confirmation CAS and require review rather than an unsafe update.

Destination search returns the first 50 matching active employees; refine the search for larger teams. Bulk confirmation is limited to 100 selected records. Existing sidebar access remains permission-driven, so employees without module navigation grants access the dedicated new URLs directly. No new permission catalogue, assignment-worker behavior, Employee navigation, Loan Management, or Insurance Management changes are included.

Lifecycle state is intentionally mutable and separate from immutable transfer/event history. There are no feature endpoints to modify or delete history. Existing audit conventions are reused; this does not add database-level tamper-proof retention.

## Exact file manifest

The following manifest lists every changed/new source, test, script, and report file and the reason for each. Generated build/cache artifacts are excluded from the final diff.

<!-- FILE_MANIFEST -->

| File | Change | Reason |
| --- | --- | --- |
| `backend/app/features/daily_operations/linked.py` | Modified | Internal preview/source capability; preserves default public linking behavior. |
| `backend/app/features/employee_transfers/__init__.py` | New | Define feature package. |
| `backend/app/features/employee_transfers/indexes.py` | New | New collection indexes only. |
| `backend/app/features/employee_transfers/router.py` | New | Authenticated feature endpoints and scoped form/catalogue reads. |
| `backend/app/features/employee_transfers/schemas.py` | New | Strict selection, confirmation, UUID, and follow-up inputs. |
| `backend/app/features/employee_transfers/service.py` | New | Eligibility, assignment CAS, transactional bulk/save, history, retry receipts and exact-workspace capability. |
| `backend/app/features/employee_transfers/transaction.py` | New | Feature-local session binding joins existing helpers to one transaction. |
| `backend/app/features/employee_transfers/views.py` | New | Participant-first list, safe detail/history DTOs and accepted Daily projection. |
| `backend/app/features/leads/router.py` | Modified | Mount isolated transfer routes before dynamic lead routes. |
| `backend/app/main.py` | Modified | Install additive transfer indexes using existing startup mechanism. |
| `docs/EMPLOYEE_LEAD_CUSTOMER_TRANSFER_IMPLEMENTATION_REPORT.md` | New | Requested implementation/validation report and exact manifest. |
| `frontend/src/app/router.tsx` | Modified | Register two new tab routes. |
| `frontend/src/features/daily_operations/BankMultiSelect.tsx` | Modified | Optional scoped read-only option context. |
| `frontend/src/features/daily_operations/DailyUpdateLayout.test.tsx` | Modified | Retain counts of original authorized tabs and assert additional feature tab. |
| `frontend/src/features/daily_operations/DailyUpdateLayout.tsx` | Modified | Append feature tab while retaining ordinary grant checks. |
| `frontend/src/features/daily_operations/FollowUpStatusField.tsx` | Modified | Optional scoped read-only status context. |
| `frontend/src/features/daily_operations/RecordForm.tsx` | Modified | Reuse existing form with optional transfer lookups/save endpoint. |
| `frontend/src/features/daily_operations/bankOptions.ts` | Modified | Optional transfer-specific query and identity-scoped cache key. |
| `frontend/src/features/daily_operations/statusOptions.ts` | Modified | Optional transfer-specific query and identity-scoped cache key. |
| `frontend/src/features/employee_transfers/TransferDialog.tsx` | New | Search, explicit confirmation, eligibility preview and retry protection. |
| `frontend/src/features/employee_transfers/TransferTools.tsx` | New | Eligible row actions, page-local bulk selection and refresh. |
| `frontend/src/features/employee_transfers/TransferredPage.tsx` | New | Shared incoming/outgoing and accepted Daily tables; history and existing Update form. |
| `frontend/src/features/employee_transfers/Transfers.test.tsx` | New | Feature UI confirmation, visibility, bulk, retry/error and existing-form tests. |
| `frontend/src/features/employee_transfers/api.ts` | New | Typed transfer references/results and eligibility API. |
| `frontend/src/features/employee_transfers/context.ts` | New | Local row registration/selection context. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Modified | Separate transfer tools and eligible row actions. |
| `frontend/src/features/leads/pages/LeadListPage.tsx` | Modified | Add single/bulk transfer controls for Fresh/My records. |
| `frontend/src/features/leads/pages/LeadsLayout.tsx` | Modified | Append Transferred tab. |
| `scripts/check-employee-transfers-ui.mjs` | New | Repeatable local responsive browser checks using API fixtures. |
| `tests/api/test_employee_transfers.py` | New | API/privacy, integrity, real replica-set concurrency/rollback and conversion tests. |

Diff review confirms no permission catalogue, role/grant seed, Employee page/navigation, Insurance Management or Loan Management source file changes. Shared integrations are limited to the files above.
