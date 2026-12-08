# Independent Auto-Assignment Rotation — Implementation Report

Review date: 9 December 2026 (Asia/Calcutta).

## Scope and starting state

Started with a clean working tree on `main`, commit `e7d9f25` (`Transfer Feature Added`). Inspected assignment policy/service/routes/indexes, lead and customer intake callers, shared Settings UI, manual/bulk assignment, transfer protection, and existing tests before implementation. No repository `AGENTS.md` was found.

Only the four files in the manifest below are changed/new. There are no frontend, permission, role/grant, Employee management/navigation, customer intake, manual assignment, transfer, Insurance, Loan Management, or workflow source changes. No staging, commit, push, deployment, production migration, production restart, or production data change was performed.

## Root cause

The inspected commit already had `sequence` and `document_collection_sequence`, and its simple independent-rotation examples worked. It would be inaccurate to describe the current defect as a single shared counter.

The remaining defects were in reservation and position handling:

1. A cursor was incremented in the shared settings document **before** record assignment. A failure after reservation could consume a turn without a successful assignment; eligibility failure after increment could consume another turn on retry.
2. Selection used `(sequence - 1) % len(currently_eligible_pool)`. Changing membership, eligibility, or order reinterpreted the number as a different position rather than retaining the next employee. This could make Document Collection appear to skip or restart its rotation.
3. Both stream counters were written through the same singleton on the allocation path. There was no durable cursor-to-source commit journal to distinguish an unsuccessful write from an acknowledged assignment whose response was lost.

The new pool-reorder regression was executed against the committed implementation loaded in memory: **1 failed as expected**, selecting the wrong employee after pause/reorder/resume. No working-tree source was reverted for this reproduction. The same regression passes against the correction.

## One shared configuration, two independent positions

`auto_assignment_settings/_id=default` remains the only configuration and contains the existing `enabled`, ordered `employee_ids`, and settings `version`. The Settings → Auto Assignment screen, request/response contract, owner authorization, and existing enable/disable behavior are preserved.

Two operational documents in the additive `auto_assignment_rotation` collection hold the independent positions:

- `_id=fresh_leads`
- `_id=document_collection`

Each stores a successful-turn `sequence`, CAS `revision`, `next_employee_id`, prior order snapshot, and optional pending operation. The snapshot is recovery/history metadata for finding a removed employee's successor; it is **not** a separately editable assignment pool. Every new selection reads the current shared configuration and existing effective eligibility checks.

Source classification preserves the existing rule: loan applications and loan leads explicitly at `document_collection` use the Document Collection cursor; other existing intake uses the Fresh cursor. This does not change Insurance routing or eligibility. Moving an already assigned lead into another stage does not trigger reassignment or consume another turn. Linked applications retain the existing inherited-owner path and consume no new rotation turn when ownership is inherited.

## Exact assignment algorithm

1. Retain the existing intake eligibility, ownership guard, record lease claim, and version/token fencing. Already assigned, transferred, manually excluded, rejected, completed, deleted, or otherwise ineligible records are not reassigned.
2. Read the single shared configuration; paused assignment leaves intake unassigned using existing behavior.
3. Read/create only the source stream's operational cursor. On first use, adopt its existing legacy successful/reservation high-water counter without rewriting historical assignments.
4. If that stream has an interrupted pending operation, settle or fence it before permitting another turn. This may complete a still-eligible pending intake; it cannot consume a turn for an unsuccessful or now-ineligible record.
5. Normalize the next identity against the current ordered pool. Scan from that identity, skipping employees rejected by the unchanged active-account/module/RBAC/scope rules.
6. If none are eligible, preserve the cursor and the existing pending/error/retry path. No workload counts are used.
7. Reserve one pending operation through stream-local revision CAS. It records the selected employee, source ID/collection/version/token, configuration version, actor/source/time, candidate sequence, and successor.
8. Revalidate eligibility/configuration and write assignment, signed legacy sequence, outbox event, and `assignment_rotation_operation` receipt together in the source document using the existing ownership/version/token predicates.
9. Only a matching persisted source receipt permits publishing the stream's next position. If the write did not succeed, fence the old source token **before** releasing the pending turn without incrementing the successful sequence.
10. Reuse existing idempotent event/audit/notification/mirror delivery. The existing recovery entry point also settles cursor journals before replaying outbox events/retrying intake.

Fresh sequence values remain positive; Document Collection sequence values remain negative on records. This preserves the existing unique numeric assignment indexes without dropping, replacing, or rebuilding them. The existing settings counters are maintained with monotonic `$max` as backward-compatible diagnostics. Settings reads project the authoritative operational counters if a diagnostic update was interrupted.

## Concurrency and recovery strategy

The implementation supports standalone MongoDB using single-document CAS plus a recoverable journal, rather than requiring multi-document transactions or claiming an unavailable transaction guarantee.

- Exactly one pending operation exists per stream document. Competing requests either help settle it or lose revision CAS and retry.
- Record assignment and its receipt are one atomic source update. Cursor advancement is conditional on that receipt and matching pending token; repeated helpers cannot advance twice.
- A delayed writer cannot use a released turn because cancellation invalidates its source token first. The cursor is not released on an uncertain database outcome until the persisted record can be checked.
- A crash before the source write leaves an unconsumed recoverable reservation. A crash after the source write leaves a receipt that consumes exactly that turn during recovery.
- Fresh and Document Collection use separate pending documents and do not acquire each other's lock/journal. A stuck Fresh journal does not prevent a Document Collection assignment. Shared settings remain read-only for selection; compatibility counter writes are ordinary monotonic diagnostics, not a shared allocation lock.
- There is no process-local mutex. The real concurrency tests create separate service instances against the same Mongo database.

This is recoverable consistency, **not an instantaneous multi-document transaction**. After a process/network failure, the source assignment can temporarily be visible before its cursor publication/outbox completion. The durable pending operation prevents reuse of that slot until recovery; the next same-stream request or existing recovery job reconciles it. Existing linked-record mirror/audit/notification delivery remains the pre-existing outbox mechanism and is not redesigned by this fix.

## Configuration changes

Each stream preserves its next employee identity independently:

- Reordering: keep the next employee if still selected, then follow the new order.
- Removing the next employee: walk forward through that stream's saved old order and choose the first survivor; if none survive, start at the first newly selected employee.
- Adding/re-adding employees: retain the valid next identity and include new selections when reached in the updated order.
- Inactive/ineligible employees: scan forward without giving them work; the successor is calculated after the employee actually selected.
- Disabled assignment: retain both saved positions. Re-enable resumes from the normalized saved identities.
- Empty pool while disabled: positions remain saved; no assignments occur.

Normalization is applied lazily on the next attempted assignment, avoiding a cross-stream reset or mutation of existing records during settings saves. A pending operation rechecks the shared settings version; an obsolete uncommitted reservation is fenced and released without consuming a turn. As with the existing architecture, an assignment already passing final validation may finish while an owner subsequently edits settings; following selections read the updated configuration. This does not make employee status/permission/config edits and intake one distributed transaction.

## Database changes and rollback considerations

No migration script or historical reassignment/backfill is required. The collection is created lazily with MongoDB's default unique `_id` index; only two operational cursor documents are needed. A successful new auto-assignment gains the additive `assignment_rotation_operation` receipt field. Existing source schema/indexes and assignment history are retained.

Initial sequences adopt legacy `sequence` and `document_collection_sequence` separately; initial anchors are derived from that counter modulo the shared configured order. The old implementation did not persist a reliable next identity after pool edits or unsuccessful reservations, so this cannot reconstruct or undo historical skipped turns. It does not reset historical counters or redistribute work.

For a future authorized rollout, all assignment producers/recovery workers must run the same version; old and new cursor allocators must not run concurrently. Before any rollback to old allocation code, pause intake allocation, settle pending journals, and reconcile diagnostic counters to operational high-water marks so old code cannot reuse sequence numbers. Preserve receipts/journals/history for review. No rollback/deployment action was performed here.

## Validation results

### Focused rotation tests

`tests/api/test_independent_assignment_rotation.py`: **7 passed** with `AFS_ROTATION_MONGO_CHECK=1`.

- Exact six-person Fresh example: Emp 1, 2, 3, 4, 5, 6, 1, 2; next = Emp 3.
- Exact six-person Document Collection example: Emp 1, 2, 3, 4, 5, 6, 1, 2, 3; next = Emp 4.
- Next Fresh assignment goes to Emp 3 without modifying the Document cursor; next Document assignment goes to Emp 4 without modifying the Fresh cursor. Repeated alternating cycles continue from the independent positions.
- Shared pool/order, pause/resume, removed/re-added selections, inactive login account, no eligible employee, empty paused pool, and legacy cursor adoption passed.
- Existing manual/transfer-marked/excluded/rejected records remain unchanged; moving assigned work into Document Collection consumes no turn.
- Real standalone Mongo: 18 concurrent Fresh plus 18 concurrent Document assignments produce contiguous signed sequence positions and three complete cycles in each stream. Separate service instances share the cursor correctly.
- Real standalone fault injection: failure before source write does not advance; an invalidated failed intake is fenced before the next record uses the same turn; lost source-write acknowledgement and interrupted cursor publication recover exactly once; Document Collection can proceed while Fresh publication is interrupted.
- Real delayed-writer barrier: rejected pending intake is fenced, another intake consumes its unconsumed turn, and the delayed writer cannot assign or advance afterward.

After extending the existing real-concurrency case to include six simultaneous requests for the same **new unassigned** record, it was rerun: **1 passed, 6 deselected**. The record received one assignment/position; Fresh advanced once to 19 and Document remained at 18. Requests replayed against already assigned records also leave positions unchanged.

The disposable standalone fixture starts its own loopback `mongod` with an OS-selected port and temporary data directory, then terminates only that process. It never accesses the configured application or production database. Existing replica-set transfer fixtures remain unchanged.

### Existing regressions and checks

- `test_unified_operations.py`, `test_assignment_enhancement.py`, `test_targeted_improvements.py`: **62 passed**. Includes manual/bulk assignment, effective permission denial, portal-created draft Document Collection assignment, existing independent stream/retry checks, and linked workflow behavior.
- `test_employee_transfers.py`, `test_leads.py`, `test_access_control.py`, `test_employee_action_permissions.py`: **154 passed**, with `AFS_PARTNER_MONGO_CHECK=1` so the real replica-set transfer integrity tests ran.
- Total distinct completed backend checks: **223 passed** (7 focused + 62 assignment/unified/targeted regressions + 154 Leads/transfer/access-control regressions). The repeated concurrency check is not double-counted.
- Existing frontend `AutoAssignmentPage.test.tsx`: **3 passed**; the shared settings UI remains unchanged.
- Scoped Ruff for the changed backend/service/test files: passed. Git whitespace check: passed.
- No frontend code was changed, so a new TypeScript check or frontend production build is not required for this backend-only correction. No claim is made that those were rerun.
- Existing test-run warnings include unset pytest-asyncio fixture-loop scope, anyio pytest API deprecation, mongomock UTC deprecation, and an existing Pydantic serialization warning in `test_invalid_business_values[updates2]`. These did not fail the completed suites.
- The first fault-test expectation incorrectly assumed a recoverable still-eligible operation would never be retried. The assertion was corrected to reject that intake before recovery and verify the actual failed-turn reuse requirement. Final tests pass; the initial failing run is not counted as a pass. No existing test was modified, removed, weakened, or disabled.

Commands use `PYTHONPATH=backend;tests/api`, `DEBUG=false`:

```text
# AFS_ROTATION_MONGO_CHECK=1
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py -q
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_independent_assignment_rotation.py -k real_concurrent -q
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_unified_operations.py tests/api/test_assignment_enhancement.py tests/api/test_targeted_improvements.py -q
# AFS_PARTNER_MONGO_CHECK=1
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_employee_transfers.py tests/api/test_leads.py tests/api/test_access_control.py tests/api/test_employee_action_permissions.py -q
# From frontend/:
node_modules/.cache/voice-node22/node.exe node_modules/vitest/vitest.mjs run src/features/system_settings/pages/AutoAssignmentPage.test.tsx --maxWorkers=2
```

## Exact file manifest

| File | Change | Why necessary |
| --- | --- | --- |
| `backend/app/features/leads/auto_assignment.py` | Modified | Delegate automatic turns to independent journals; project authoritative counters and settle journals through existing recovery. Existing configuration, claim, inheritance, manual paths and event delivery remain in place. |
| `backend/app/features/leads/assignment_rotation.py` | New | Stream classification, identity-based position normalization, source receipt/CAS journal, fencing and recovery compatible with standalone Mongo. |
| `tests/api/test_independent_assignment_rotation.py` | New | Focused exact examples, configuration/protection checks, isolated real concurrency/failure/delayed-writer coverage. |
| `docs/AUTO_ASSIGNMENT_INDEPENDENT_ROTATION_IMPLEMENTATION_REPORT.md` | New | Requested root-cause, algorithm, migration/rollback, scope and verified validation report. |

## Preservation and limitations

Employee permission IDs, role mappings, grants, authorization/eligibility rules, Employee access/navigation/management, and the shared Settings UI are unchanged. The correction makes no historical assignment updates and performs no bulk redistribution. Existing manual assignment, transfers/ownership history, Fresh lifecycle and inherited application ownership retain their existing paths. No workload-based logic, second selection pool, or separate per-module configuration was added.

Recovery depends on Mongo becoming available and a subsequent request/recovery invocation. The allocation loop has a bounded 200 CAS/help iterations; extreme contention retains pending intake for the existing retry path instead of guessing an assignee or skipping a position. Same-stream turns are serialized by necessity; different streams remain independent. Hardware loss, manual deletion of journal/receipt data, and mixed allocator versions are outside the tested crash/retry guarantees. Normal database durability and backup policies still apply.
