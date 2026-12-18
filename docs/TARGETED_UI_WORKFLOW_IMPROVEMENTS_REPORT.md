# Targeted UI and workflow improvements

## A. Implementation summary

- Document Collection: resolve missing profile references through a unique exact Customer-to-User relationship. Applications without a profile group by their validated Customer login identity. No name/mobile matching, record merging, or business-status changes. Existing parent pagination and independently paginated application expansion remain in place.
- Daily Follow-up: use the requested business-column order; remove Remarks Date and Follow Pending from the main table. Keep the existing Owner bulk-selection checkbox. Customer name cells show identity, relationship label, and a subtle application code. Related applications and workspaces are accessible through the existing History action, with their existing View/Edit/History operations. The additional Details button was removed at the user's request.
- Remarks Date: ignore client changes to the date on edits. Actual successful content changes set it to the current server IST date. Unchanged saves return without a write or history entry; stale versions still conflict. Creation uses the existing date logic.
- Partners: secondary View, KYC Review, and Referral Settings buttons; destructive Deactivate/Delete buttons. A consolidated Partner View reuses existing authorized profile, KYC, referral settings, finance metrics, commission configurations, and ledger/payment APIs. Owner-only sections are not requested by delegated list viewers.
- Commission Rules: server-side Partner-ID grouping with Partner name/code search, status filtering, accurate group pagination, product counts, and all-version details. Defaults remain a distinct group. Create Commission opens the existing multi-product publisher; existing single-product/default publishing remains accessible. The old Create Rule Version trigger is removed.
- Historic Management: a responsive table of actual immutable financial-rule versions, products, types/values, dates, statuses, terms, and prospective replacement actions. Superseded/expired records are identified as historical. The older legacy-rule management route remains accessible and unchanged.

## B. Files and reasons

| File | Reason |
|---|---|
| `backend/app/features/leads/document_collection.py` | Exact relationship-based grouping for missing Customer profile references and registration-only identities. |
| `backend/app/features/daily_operations/service.py` | Server-owned Remarks Date and unchanged-save handling. |
| `backend/app/features/referral_partner_management/finance_router.py` | Extend the existing Owner rules endpoint with grouped reads and Partner-filtered version reads; extend existing metrics with an optional Partner scope. |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Requested columns and compact identity cells; retain linked applications/workspaces within existing History. |
| `frontend/src/features/daily_operations/RecordForm.tsx` | Display edit-time Remarks Date as server-maintained information. |
| `frontend/src/features/daily_operations/DailyOperations.test.tsx` | Verify removed columns/button, preserved row colors, and status access through History. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.tsx` | Consistent actions, Partner View integration, and locally scrolling responsive table. |
| `frontend/src/features/referral_partner_management/components/PartnerDetails.tsx` | Consolidated authorized Partner information, paginated configurations, and payment history. |
| `frontend/src/features/referral_partner_management/components/PartnerDetails.test.tsx` | Existing-response display and delegated-viewer financial/KYC isolation. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.tsx` | Grouped Owner management, version detail/history tables, renamed creation action, preserved Partner-facing presentation. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.test.tsx` | Updated management interactions while preserving amount-basis and replacement assertions. |
| `tests/api/test_targeted_ui_workflows.py` | Real disposable MongoDB grouping, pagination, identity separation, authorization, and Remarks Date scenarios. |
| `tests/api/test_targeted_ui_browser.py` | Isolated four-width production-bundle harness and dummy multi-application fixture. |
| `scripts/targeted-ui-workflows-check.mjs` | Browser interactions and screenshots across the five requested areas. |
| `docs/TARGETED_UI_WORKFLOW_IMPROVEMENTS_REPORT.md` | Consolidated implementation and validation evidence. |

## C. Backend and database

Existing endpoints are extended with optional read parameters; their default response contracts remain available. Group pagination occurs after MongoDB grouping and search. Child configurations remain independently paginated, including inactive and historical versions. Metrics use the existing calculation service with an optional exact Partner ID.

No schema, index, migration, production configuration, calculation, permission, assignment, or publishing-rule changes. Document Collection retains its existing draft/submitted intake scope and workflow gates; approved/disbursed cases are not moved back into intake.

## D. UI behavior

Existing orange theme, Button variants, Modal, Pagination, and horizontal scrolling are reused. All five Document Collection application workflows remain independent. Daily business columns are Date, Loan Type, Bank/NBFC, CX Name, CX Number, Today Case Status, Employee Name, Next Follow-up, Re-Eligible Date, Actions. The pre-existing Owner selection checkbox remains available for bulk assignment.

History retains related application identifiers, statuses, due dates, follow-up editing and histories, and existing comment history. Existing View continues to open the selected application's existing details implementation. No Daily Details button remains.

## E. Data integrity

Verification uses disposable loopback MongoDB test namespaces and synthetic identities. Original Customer/application IDs, history, commissions, payments, KYC records, and relationships are not rewritten. Ambiguous profile mappings are not merged. KYC values retain the existing masking and private-document authorization. Financial totals come from the existing reporting service, not frontend recalculation.

## F. Validation

| Check | Result |
|---|---|
| Backend batch: targeted workflows, Daily Operations, Document Collection corrections/lifecycle, Partner daily commission | 54 passed; 3 opt-in tests skipped. |
| Backend batch: expanded targeted workflows, Partner finance, simple Daily entry, multi-bank, batched follow-up resolution | 36 passed; 7 opt-in tests skipped. |
| Full frontend regression before the final Details removal | 140 files / 808 tests passed. |
| Final affected frontend tests | 5 files / 38 tests passed after Details removal. |
| TypeScript | Passed after Details removal. |
| ESLint | Full project: 0 errors / 8 existing fast-refresh warnings; final changed-file check passed. |
| Ruff | Passed for changed backend files and new API/browser tests. |
| Production frontend build | Passed after Details removal: 601 modules. Existing dependency annotation and bundle-size warnings remain. |
| Browser journeys | Final production-bundle journeys passed at 390 / 768 / 1366 / 1920px after Details removal. No page or server errors. |
| `git diff --check` | Passed. |

Database scenarios include same-name different Partner IDs, defaults, inactive rules, group pagination, exact Customer-User resolution, seven applications with missing profile references, independently paginated children, registration-only grouping, unchanged saves, content/status/next-date changes, rejected saves, reads, history preservation, IST midnight rollover, and Owner authorization.

Browser journeys exercise expand/collapse of six independent drafts, compact Daily columns, linked application access from History, Partner View, grouped commission details, historical versions, and prospective replacement access. Screenshots and viewport JSON results are under ignored `frontend/node_modules/.cache/targeted-ui/browser/`.

Development-stage fixture uniqueness errors and async UI assertion timing failures were corrected in tests; assertions were retained and adapted to the requested UI placement. No business rules or uniqueness indexes were loosened.

## G. Scope and execution protections

No commit, push, deployment, production service restart, production database access/change, real-customer deletion, data backfill, or migration was performed. Other modules, permissions, auto-assignment, financial calculations, registration, OTP, and login workflows are unchanged.

## H. Limitations

- Skipped tests require their separate opt-in infrastructure; they are not claimed as passing. The newly added database tests and browser fixture use the existing isolated real-MongoDB infrastructure.
- Existing legacy rules without version/effective-date fields are not assigned invented metadata. The original legacy management remains available; the new history table displays the actual versioned financial rules.
- Missing optional Partner information is shown as unavailable rather than inferred. Owner-only API failures are surfaced rather than replaced with fabricated values.
- Production behavior and production data were not inspected or claimed as verified.

## I. Git verification

Branch: `main`.

Baseline/current HEAD: `4c13acb496815aa0d9b695245ed43df31df010f4`.

The workspace was clean before this assignment. Changes are uncommitted. Generated TypeScript build metadata was restored to its baseline bytes after final checks. Final status and validation collection are recorded below.


Final verification: `git diff --check` passed; changed source files decode correctly as UTF-8. The final affected frontend run exited successfully with 38/38 tests. Four viewport JSON results each report five requested areas loaded, zero page errors, and zero server errors. No unresolved new test failures remain.

Final modified/new files (all uncommitted):

```text
 M backend/app/features/daily_operations/service.py
 M backend/app/features/leads/document_collection.py
 M backend/app/features/referral_partner_management/finance_router.py
 M frontend/src/features/daily_operations/DailyOperations.test.tsx
 M frontend/src/features/daily_operations/DailyOperationsPage.tsx
 M frontend/src/features/daily_operations/RecordForm.tsx
 M frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.test.tsx
 M frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.tsx
 M frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.tsx
?? docs/TARGETED_UI_WORKFLOW_IMPROVEMENTS_REPORT.md
?? frontend/src/features/referral_partner_management/components/PartnerDetails.test.tsx
?? frontend/src/features/referral_partner_management/components/PartnerDetails.tsx
?? scripts/targeted-ui-workflows-check.mjs
?? tests/api/test_targeted_ui_browser.py
?? tests/api/test_targeted_ui_workflows.py
```
