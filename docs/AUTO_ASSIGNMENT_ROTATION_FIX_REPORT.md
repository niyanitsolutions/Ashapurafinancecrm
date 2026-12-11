# Auto Assignment Rotation Fix Report

Validated locally on **11 December 2026 (IST)**. Starting worktree: clean `main`, commit `fc21d10`. Earlier assignment work was already committed; its reports and unrelated workflows were not overwritten.

## Root causes and baseline proof

The investigation and initial root-cause report preceded production-code edits. This correction addresses several ways intake could bypass or charge the wrong rotation:

1. **Legacy direct customers:** `start_application` required exact user/customer links only for PIN registrations. Other existing customers inherited a lead owner using phone/product matching. In the baseline reproduction, all seven new applications inherited Employee A from unrelated historical leads rather than consuming Document Collection turns.
2. **Staff intake:** Add Customer treated an omitted employee as an implicit self-assignment, or rejected an Owner request with no assignee. It always bypassed automatic rotation. The baseline Owner request returned 422 instead of creating an automatically assigned Draft.
3. **Phone-based profile linking:** Newly provisioned staff profiles could first attach historical same-phone leads and then inherit their owners. Staff intake now retains only already established exact links; it does not manufacture those links from an employee-entered phone number. Normal customer registration/profile defaults are unchanged.
4. **Destination routing:** `stream_for` required `product_category == loan` before choosing Document Collection. Eligible non-loan applications and document-stage leads accepted by the grouped Document Collection list therefore consumed Fresh turns. Two baseline routing tests failed with `fresh_leads` instead of `document_collection`.
5. **Concurrent staff integration:** Once omitted-assignee staff intake was enabled, seven simultaneous requests exposed repeated transaction conflicts from running the cursor journal inside the larger identity/form transaction. The corrected boundary commits the validated Draft first, then completes its assignment through the same centralized engine. This integration issue was found during implementation, not misrepresented as a pre-existing live-data diagnosis.

No live database was inspected or changed. These findings are backed by isolated code-path reproductions. Existing eligibility can intentionally exclude selected employees; the fix does not grant permissions to make an ineligible person receive work.

## Final assignment flow

The existing settings document remains the single source of the selected ordered employee IDs. Settings save authorization, version checks and order semantics remain unchanged. Existing `eligible_employees` checks active employee/account status and product, Leads and Customer access. Unselected or ineligible employees do not receive automatic assignments.

Two existing persisted journals remain:

| Destination | Cursor document | Diagnostic settings counter | Source sequence |
| --- | --- | --- | --- |
| Fresh lead intake | `auto_assignment_rotation/fresh_leads` | `sequence` | Positive |
| Applications and document-stage lead intake | `auto_assignment_rotation/document_collection` | `document_collection_sequence` | Negative |

Only destination classification changed in the engine. The existing single-document CAS journal, source receipt, token fencing, durable event delivery, legacy counter adoption and recovery algorithm were retained. A committed source receipt consumes exactly one turn; only its own cursor advances. A failed source write retains/releases the unconsumed turn through the existing recovery protocol. An unknown write outcome is resolved by the persisted receipt. Existing numeric sequences and ownership are not migrated or renumbered.

Pool edits keep each stream's next identity where possible. Removing that identity walks its old successors; reordering does not reset either cursor. Pause and re-enable retain both positions. No eligible employee or disabled assignment leaves intake unassigned without consuming a turn.

### Staff intake boundary and retries

Explicit Owner employee selection and explicit employee self-assignment remain manual and do not consume turns. Employees still cannot manually select somebody else's employee account. Omission uses the saved automatic pool unless a genuine exact linked owner must be retained. The Owner selector is optional; employees have an explicit Assign to me checkbox.

Validation, customer identity/profile, encrypted fields, the Draft, manual assignment audit and answers remain in the existing Mongo transaction. Motor's transaction callback retries transient creation conflicts with the same request key. The automatic call is deferred until commit and completed before responding. The already-existing `assignment_pending`/eligibility fields cover a crash between commit and assignment; they also preserve failed assignment review/retry. No new pending collection or queue was introduced.

UUID retries reuse the original creation key/application. A previously disabled, non-pending creation receipt is not automatically reprocessed after re-enable. Existing historical preview/confirm retry remains available. A retry for an application now owned elsewhere returns only its creation metadata and `can_view=false`, without form answers, customer profile or documents. Existing application GET authorization still returns 403 to the unauthorized creator; no visibility grant was added. The UI refreshes and confirms creation instead of opening that application.

No new routes, database fields, collections, indexes or migration. The existing staff request adds optional `assign_to_self` (default false). `employee_id=null` now means automatic/unassigned intake, rather than implicit manual ownership or an error.

## Intake-path inventory

| Path traced | Assignment behavior |
| --- | --- |
| Owner/employee Create Lead | Existing `LeadService.create_lead` calls the centralized engine on new unassigned intake; explicit manual assignment remains intact. |
| Supported lead capture, website/external capture and manual capture API | Loan lead paths converge on `LeadService.create_lead`; external capture retains its existing intake key. No capture or connector code changed. |
| Bulk lead import | Reuses `LeadService.create_lead`; no separate cursor or pool was added. |
| Customer Portal / direct PIN Draft creation | Reuses `_create_application` and central assignment at creation. PIN authentication/registration and resumable Draft keys are unchanged. |
| Existing/legacy customer additional application | Corrected to inherit only exact user/customer/product links; unrelated same-phone/product history cannot preassign it. |
| Secure-link lead-to-application claim | Exact `lead_id` and established owner retain their existing behavior, without consuming an additional automatic turn for inherited work. |
| Staff Add Customer | Corrected omitted-assignee path, explicit manual options, transactional retry and post-commit automatic assignment. |
| Existing staff/system create-for-customer and top-up entry | Still converge on `_create_application`; its default automatic behavior is unchanged. Destination routing now prevents a document application from charging Fresh merely because of product category. |
| Existing partner release/customer submission path | Eligibility/release flags and canonical submission/assignment calls were traced; partner review/release, permissions and notifications were not rewritten. |
| Existing manual assignment, transfer, explicit historical retry and recovery | Same services, ownership checks, preview/confirmation and history. Assigned/manual/transferred records are not automatically reassigned. |

Product eligibility is separate from destination. The new real-Mongo non-loan test grants only dummy Employee B the product's existing access: the document application correctly goes to B on Document turn -1, a Fresh loan still starts at A on Fresh turn 1, and the next loan application goes to A on Document turn -2. No insurance module file or workflow was modified.

## Dummy-data scenarios and actual results

A/B/G are ordered dummy employee IDs, not UI-computed labels. Assertions check persisted IDs, names resolved from those IDs, source IDs, timestamps, one assignment audit per source, sequence uniqueness and the stored cursors.

| Requested scenario | Verified result |
| --- | --- |
| 1. Seven Fresh Leads | `A B A B A B A`; next Fresh assignment B. |
| 2. Seven Document Collection applications | `A B A B A B A`, source sequences `-1..-7`; next Document assignment B. Direct application API IDs and grouped names match Mongo. |
| 3. Interleaved four/three example | Exact request order FL1, FL2, APP1, FL3, APP2, APP3, FL4 produces Fresh `A B A B`, Document `A B A`; next A/B. |
| 4. Unequal eight/nine workload | Fresh `A B A B A B A B`, Document `A B A B A B A B A`; next A/B. |
| 5. Seven employees | Both streams `A B C D E F G`; next A in each. |
| 6. Disabled | New Fresh/app/staff intake stays unassigned; no cursor advancement. Disabled creation receipts remain unchanged after re-enable, replay and background recovery. |
| 7. Selected/unselected | Two selected employees receive all automatic records; other seeded employees receive none automatically. Explicit manual C ownership is preserved separately. |
| 8. Inactive/ineligible | Selected A/B/C with inactive B produces `A C A C A C A` in both streams. With no eligible employee, counts stay fixed. Existing denial tests and the product-specific B-only test preserve access rules. |
| 9. Manual assignment | Explicit selected owner or employee self-assignment retained; no sequence/turn consumed. |
| 10. Transfer | Existing real replica transfer tests pass, including linked ownership/history and new/old owner visibility. Existing intake/transfer regression checks retain cursor state. |
| 11. Historical owner | Exact user/customer/product manual C relationship survives even when contact mobile differs; no turn consumed. Unrelated phone-only legacy history produces the normal A/B rotation. Staff creation leaves unrelated lead documents byte-for-byte unchanged. |
| 12. Concurrent Fresh | Seven simultaneous real Fresh creation requests persist seven unique IDs and turns 1..7 with A/B distribution. |
| 13. Concurrent Document | Seven simultaneous customer application requests persist turns -1..-7. Seven concurrent staff creations also produce exactly seven applications/turns; replaying each UUID creates no duplicates. |
| 14. Concurrent interleaving | Fourteen simultaneous Fresh/Document requests yield independent sequences 1..7 and -1..-7; neither stream consumes the other's turn. Existing standalone test also exercises 18 records per stream and duplicate callers. |
| 15. Failure/recovery | Injected Document persistence failure leaves cursor 0 and pending unassigned source; replay assigns the same application to A on -1, with one Customer/Application. Existing standalone tests cover pre-write failure, unknown write outcome, cursor publication failure and fencing a delayed stale writer without skipping a slot. Existing creation rollback tests also pass. |
| 16. Settings changes | Existing reorder/removal/addition and version/authorization tests pass. Both browser pause/resume and API tests retain order and cursor identity without historical reassignment. |

The Fresh tab's existing repository query already includes automatically assigned Fresh-stage records and scopes employee access correctly; no Fresh list filter or visibility rule was changed. Repeated list/settings reads do not write ownership or advance cursors.

## API/browser and regression validation

All records are isolated dummy data. Replica fixtures own a disposable loopback MongoDB process/database. Standalone Mongo concurrency/fault tests are explicitly enabled. Browser uses the actual local API and built frontend; it does not mock ownership responses or simulate rotation.

Common backend command prefix, from the workspace root:

```powershell
$env:PYTHONPATH='D:\AFS crm project\backend'
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml
```

| Validation | Command/scope | Result |
| --- | --- | --- |
| Final focused rotation, database, failure and browser run | Enable `AFS_PARTNER_MONGO_CHECK=1`, `AFS_ROTATION_MONGO_CHECK=1`, `AFS_ROTATION_FIX_BROWSER=1`; run `tests/api/test_auto_assignment_rotation_fix.py tests/api/test_independent_assignment_rotation.py -q -s --tb=short` | **25 passed**, no skipped/deselected tests. Includes real replica/standalone tests and the existing unit/mock settings tests. |
| Existing intake, PIN/profile, submission and transfers after the integration changes | `tests/api/test_document_collection_intake_move.py tests/api/test_three_customer_document_fixes.py tests/api/test_new_customer_registration_flow.py tests/api/test_employee_transfers.py -k "not browser" -q --tb=short`, with real replica tests enabled | **29 passed, 3 deselected**. The three older opt-in browser journeys were not run in this command. |
| Broad existing regressions | Assignment enhancement/consistency, unified operations, employee action permissions, customer, customer PIN registration/PIN integration and Document Collection HTTP suites | **100 passed**. Mixed existing mock/API and real-Mongo fixtures; not represented as 100 real-database tests. The runner owns a disposable replica fixture and supplies its loopback URI to the existing invoice/PIN integration fixtures. |
| Affected frontend unit/components | `vitest run src/features/system_settings/pages/AutoAssignmentPage.test.tsx src/features/customer/pages/StaffAddCustomer.test.tsx src/features/leads/pages --maxWorkers=2` | **6 files, 32 tests passed** at that checkpoint, using mock API fixtures. |
| Final staff/settings component cases | `vitest run src/features/customer/pages/StaffAddCustomer.test.tsx src/features/system_settings/pages/AutoAssignmentPage.test.tsx --maxWorkers=2` | **2 files, 6 tests passed**, including the added automatic/manual/receipt cases. Overlaps the preceding run. |
| TypeScript | From frontend: Node 22 + `node_modules/typescript/bin/tsc -b --noEmit` | Passed. |
| Production frontend build | Node 22 + `node_modules/vite/bin/vite.js build` | Passed. |
| Scoped ESLint | Changed StaffAddCustomer component/test and DocumentCollectionPage | Passed. |
| Backend lint/format | Ruff check on changed Python; format check on staff_intake.py, assignment_rotation.py and the new regression suite | Passed. Existing unrelated formatting was not rewritten. |
| Final Git checks | Full diff/manifest and `git diff --check` | Passed. Generated TypeScript cache restored to starting bytes. |

Frontend commands use `frontend/node_modules/.cache/voice-node22/node.exe` and the installed Vitest/Vite/ESLint executables. Counts overlap and must not be added as unique tests.

At **390px, 768px and 1366px**, the browser verified each of the seven Fresh and seven Document owners from the database fixture, correct employee names, automatic Add Customer with the selector blank, and actual settings save/pause/re-enable responses. The original fourteen source documents were unchanged by those reads and settings edits. The three new staff records were assigned B/A/B on Document turns -8/-9/-10; Fresh remained at 7. Browser assertions and database ownership checks both passed.

### Failures, skipped checks and limits

Baseline reproductions intentionally failed before their fixes: two intake tests and two destination-routing cases. During implementation, simultaneous staff creation exposed the transaction-boundary issue described above; it was corrected and the unchanged concurrency assertions passed. New harness errors were corrected: raw assignment sequence is read from Mongo rather than an application model that omits it; trusted dummy sessions use the normal session issuer to avoid exhausting the unrelated password-login IP limiter; the browser selects a uniquely named dummy product and waits for settings save/refetch completion before toggling again. No authentication/limiter implementation or existing assertions were weakened to accommodate the tests.

Final selected checks have no failures. Existing AnyIO/pytest/PyMuPDF deprecations, mock datetime warnings, and Vite dependency-annotation/bundle-size advisories remain. The older three browser journeys deselected above are explicitly not claimed as passed in that run. New browser coverage was separately enabled and passed. No production integrations or production data were tested, and no live employee permissions were inspected or changed.

## Exact final changed-file manifest

| File | Reason |
| --- | --- |
| D:/AFS crm project/backend/app/features/customer/service.py | Require exact customer/user/product links for inherited ownership; allow staff creation to defer automatic assignment until commit; keep disabled creation receipts out of automatic retry; provide staff-only opt-out of phone-based lead linking. |
| D:/AFS crm project/backend/app/features/customer/staff_intake.py | Distinguish explicit/manual from omitted/automatic ownership; use driver transaction retries, then the canonical assignment engine on committed pending intake; return a scoped creation receipt when the creator cannot view the assigned application. |
| D:/AFS crm project/backend/app/features/leads/assignment_rotation.py | Choose the existing cursor by destination (application/document-stage lead versus Fresh), independently of product eligibility. |
| D:/AFS crm project/frontend/src/features/customer/pages/StaffAddCustomer.tsx | Allow automatic assignment when Owner leaves the selector empty; make employee self-assignment explicit; handle a creation receipt without simulating rotation. |
| D:/AFS crm project/frontend/src/features/customer/pages/StaffAddCustomer.test.tsx | Cover default automatic assignment, explicit self-assignment, stable request keys and restricted receipt callbacks. |
| D:/AFS crm project/frontend/src/features/leads/pages/DocumentCollectionPage.tsx | Refresh after creation and avoid opening another employee's application when the receipt says can_view=false. |
| D:/AFS crm project/scripts/document-collection-intake-move-ui-check.mjs | Keep the existing transfer browser fixture explicitly self-assigned, so its manual-transfer scenario remains independent of automatic rotation. |
| D:/AFS crm project/scripts/auto-assignment-rotation-fix-ui-check.mjs | Actual local API/browser verification of seven owners per tab, automatic staff intake and settings pause/resume at three widths. |
| D:/AFS crm project/tests/api/test_auto_assignment_rotation_fix.py | Isolated Mongo/API scenarios, root-cause reproductions, concurrent creation, disabled/history protection, eligibility, failures, exact linkage and the integrated browser fixture. |
| D:/AFS crm project/docs/AUTO_ASSIGNMENT_ROTATION_FIX_REPORT.md | Root-cause record, complete change manifest, scenario evidence and validation/change-control status. |

## Change-control confirmation

No historical bulk reassignment, migration, cursor reset or automatic backfill was performed. Existing manual, transferred and already assigned source records are not rewritten by this fix. Registration/OTP/PIN/login, product definitions/rendering/validation, submission rules, document storage, transfer service/history, Daily Update, loan and insurance workflows and reporting were not redesigned or edited. The existing central engine's destination selection is the only product-related routing change.

No employee permission IDs, definitions, grants or role mappings changed. Eligibility and backend visibility remain authoritative. Settings remain Owner-only. The only frontend changes support the corrected assignment context and its safe creation receipt. No production configuration, secrets, data or services changed. **No commit, push, deployment or production restart was performed.**
