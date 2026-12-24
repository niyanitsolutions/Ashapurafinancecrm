# Ashapura CRM — requested frontend UI redesign

Date: 24 December 2026

## Scope and implementation

The registration page, shared Transferred view, Rejected Leads view, and every Daily Update main tab and follow-up workflow view receive scoped presentation changes. Existing Fresh Leads styling informed the density, surfaces and orange accents. No backend, database, API contract, authentication, permission, route or business-rule changes were made.

Registration uses the existing `/brand/ashapura-logo.png` asset, Ashapura name and Customer Portal subtitle. Its navy/orange card has responsive margins, clearer heading hierarchy, consistent fields, focus states and validation presentation. Mobile, PIN, confirmation, OTP, resend, continuation and Log in handlers remain unchanged. Other authentication pages retain the default layout.

Transferred uses compact headings, wrapped tab controls, aligned search/direction/status filters, denser cells and wrapped actions. Long case-status text has a native keyboard/touch disclosure that exposes the complete original string. Rejected uses the existing eye/trash ActionButton variants with their original links, delete callbacks, permission conditions, title tooltips and screen-reader labels. Rejection reasons also have full-text disclosure.

Daily Update uses one scoped stylesheet across follow-ups, re-eligible, disburse, top-up, rejected, progress, sessions, issues, Import & Export Centre and Transferred. The existing transfer toolbar is placed in the existing management row using its already-supported portal target. Identity review, Owner assignment and bulk-transfer controls retain their original conditions and callbacks. Import controls have numbered destination/template/upload sections; file handling, mapping, validation, preview, confirmation and results remain intact.

All table columns scroll together rather than allowing a sticky action column to cover text. Minimum cell widths prevent dates and status words breaking into narrow vertical fragments. Pagination can wrap on mobile. The narrowest shell header wraps only when a requested management page is present, keeping the existing QR/account controls reachable without changing the shared shell component.

## Exact files and reasons

| File (relative to frontend/) | Change |
|---|---|
| `src/features/customer/components/CustomerAuthLayout.tsx` | Optional registration-only branded presentation; defaults preserved. |
| `src/features/customer/components/customer-registration.css` | Scoped responsive registration styles. |
| `src/features/customer/pages/RegisterPage.tsx` | Enables the registration presentation and descriptive subtitle. |
| `src/components/tables/CompactText.tsx` | Native disclosure for long text; complete original value retained. |
| `src/components/tables/CompactText.test.tsx` | Short text, complete long text, expansion and collapse checks. |
| `src/features/daily_operations/management-ui.css` | Scoped density, wrapping, tables, filters, focus, mobile and import styles. |
| `src/features/daily_operations/DailyOperationsPage.tsx` | Presentation wrapper, management-row placement and long-text presentation. |
| `src/features/daily_operations/DailyUpdateLayout.tsx` | Scoped layout class/style import; navigation unchanged. |
| `src/features/daily_operations/TransferCentre.tsx` | Scoped wrapper and numbered visual section headings. |
| `src/features/employee_transfers/TransferredPage.tsx` | Scoped wrapper and complete long-text disclosure. |
| `src/features/leads/pages/LeadListPage.tsx` | Rejected-only wrapper, icon-only View/Delete, full rejection-reason access. |
| `scripts/ui-redesign-check.mjs` | Local browser checks with isolated synthetic responses and screenshots. |
| `docs/AFS_UI_UX_REDESIGN_REPORT.md` | This consolidated report. |

## Column inventory: before and after

Source copies were captured before editing in `node_modules/.cache/ui-redesign/before/`. No pre-change browser screenshots were captured; the comparison below is against source definitions. Counts below use an Owner with default column preferences. Existing permission-dependent selection and optional preferences remain conditional exactly as before. No columns were renamed, removed or reordered.

| View | Before | After | Original order retained |
|---|---:|---:|---|
| Leads → Transferred | 10 | 10 | Date; Loan Type; Bank / NBFC; CX Name; CX Number; Today Case Status; Employee Name; Next Follow-up; Re-Eligible Date; Actions |
| Daily Update → Transferred | 10 | 10 | Same shared definition as Leads → Transferred. |
| Leads → Rejected | 12 | 12 | Selection; Code; Name; Mobile; Source; Product; Rejected By; Rejected On; Reason; Status; Created On; Actions |
| Daily Follow-up Data | 11 | 11 | Selection; DATE; LOAN TYPE; BANK / NBFCs; CX NAME; CX NUMBER; TODAY CASE STATUS; EMPLOYEE NAME; NEXT FOLLOW-UP; RE-ELIGIBLE DATE; Actions |
| Re-Eligible | 10 | 10 | Selection; DATE; LOAN TYPE; BANK / NBFCs; CX NAME; CX NUMBER; TODAY CASE STATUS; RE-ELIGIBLE DATE; EMPLOYEE NAME; Actions |
| Disburse | 13 | 13 | Selection; Customer Name; Customer Number; Application ID; Loan Type; Approved Bank Name; Approved Amount; Disbursed Amount; Disbursement Date; Assigned Employee; Remarks; Top-up Remarks; Actions |
| Top-up | 14 | 14 | Disburse order with Next Eligibility Date immediately after Disbursement Date. |
| Daily → Rejected | 12 | 12 | Selection; Rejection reason; the nine base Follow-up fields in their original order; Actions |
| Loan Progress Tracking | 10 | 10 | DATE; CX NAME; CX NUMBER; BANK / NBFC; TODAY CASE STAGE; WHAT'S NEXT?; NEXT FOLLOW-UP; APPROVED AMOUNT; EMPLOYEE NAME; Actions |
| Progress with extra details | 15 | 15 | Base nine fields; DATE OF LOGIN; AGE (DAYS); DATE OF DISBURSE; DISBURSED AMOUNT; UPDATE DATE; Actions |
| Employee Login & Logout | 7 | 7 | DATE; EMPLOYEE NAME; LOGIN TIME; LOGOUT TIME; DURATION; STATUS; Actions |
| Inquiry or Issue | 8 | 8 | DATE; EMPLOYEE NAME; INQUIRY OR ISSUE; ASSIGNED TO; PRIORITY; STATUS; RESOLUTION NOTES; Actions |
| Import preview | 3 | 3 | Row; Mapped values; Validation |

Non-Owner selection columns remain absent according to existing rules. Rejected optional column preferences remain available; the redesign does not force a hidden preference visible or hide a previously visible field.

## Existing actions and interactions

No event handlers or API functions were replaced. The original permission checks, callbacks, request payloads, data mapping and route targets remain intact.

- Registration: mobile/PIN validation, Send OTP, verification, resend cooldown, error handling, continuation and Log in navigation.
- Transferred: current work/all history, search/direction/status, pagination, WhatsApp, history, conditional application View, Update and Transfer.
- Rejected: search/product/source, export, bulk upload, Create Lead, column preferences, View and Owner deletion/confirmation.
- Daily: six follow-up navigation buttons/counts, Export, Add record, transfer selection, bulk transfer, identity review, Owner assignment, search/employee/advanced filters, sorting, pagination and extra progress details.
- Daily row actions: conditional View/Transfer, WhatsApp, Edit, History or Session history, employee Request correction and Owner Delete remain conditional as originally implemented.
- Import: destinations, CSV/XLSX templates/upload, mapping, update option, preview errors, explicit confirmation, results and error-report download.

Filters that apply through the existing URL/change handlers still do so; no duplicate Apply Filters mechanism was added. Existing Clear filters remains available in advanced filters.

## Technical validation

- Relevant frontend suite: **14 test files, 111 tests passed**. Command: `node node_modules/vitest/vitest.mjs run src/components/tables/CompactText.test.tsx src/features/customer/pages/RegisterPage.test.tsx src/features/daily_operations src/features/employee_transfers src/features/leads/pages/LeadListPage.test.tsx`.
- TypeScript: `tsc -b --noEmit` passed. The tracked generated build-info file was restored to its initial HEAD contents after validation.
- ESLint: passed with **0 errors and 8 existing warnings** in unchanged Button, ProductSchemaForm, PasswordStrengthChecklist, DocumentChecklist, DashboardFiltersContext and IntegrationListPage files. No assertions were removed or warnings suppressed.
- Production build: TypeScript build and Vite production build passed. The final stylesheet was also checked with a subsequent Vite build. Existing large-chunk warning and upstream Zod comment-annotation warning remain; dependencies and bundle architecture were not changed for this UI task.
- `git diff --check`: passed.

Existing passing suites cover registration/PIN/OTP callbacks and errors; Daily loading/empty/error/permission states, filters, session history, forms, import preview and confirmation; transfer eligibility, bulk selection, confirmation, retry keys, failures, query parity and exact columns; Daily navigation and six badge counts; assignment controls; follow-up identity and comments; and existing Leads component regressions. New CompactText tests preserve the full original text and toggle behavior.

## Browser and responsive evidence

Browser testing uses a fresh local Chrome context and synthetic API response fixtures. Only local frontend assets are allowed through; external traffic is aborted and API calls are intercepted. Synthetic data exists only in the test script, never in application components. No backend or database is contacted.

The matrix covers 13 page/view configurations at each requested width: registration, Leads Transferred, Leads Rejected, normal follow-ups, re-eligible, disburse, top-up, Daily Rejected, progress, sessions, issues, Import & Export Centre and Daily Transferred. Each progress case also checks extra columns, each transferred case checks both current/history modes, and each import case checks the three-column preview.

Assertions check exact header count/order, visible column styles, page-level horizontal overflow, populated tables, logo, full-text disclosure and uncaught page errors. Intentional table/navigation scrolling is retained. Screenshots are captured for each case.

Initial complete matrix: **117 checks passed** across 320, 375, 390, 480, 768, 1024, 1280, 1440 and 1920px. Additional interaction pass: **26 page/view checks passed** at 320 and 1440px, including invalid registration submission, transition to OTP/cooldown, View/Delete accessible controls, delete cancellation without a DELETE request, transferred search/direction/status request parameters, transfer-history modal, advanced-filter expansion and Clear filters.

Final CSS matrix recheck: **117 / 117 passed**, across all nine requested widths. This is a repeat of the complete matrix after the cell-width and action-overlay corrections. There were no uncaught page errors or page-level horizontal overflow assertions. Mobile and desktop screenshots were inspected, including registration, transferred, rejected, follow-up and issue views.

Artifacts (workspace-local, intentionally outside version control):

- `node_modules/.cache/ui-redesign/final/browser-results.json`
- `node_modules/.cache/ui-redesign/final/screenshots/`
- `node_modules/.cache/ui-redesign/interactions/browser-results.json`
- `node_modules/.cache/ui-redesign/interactions/screenshots/`
- `node_modules/.cache/ui-redesign/{tests,typecheck,lint,build}.log`

Visual review of mobile and desktop screenshots prompted narrow-header wrapping, tighter filter spacing, minimum cell widths and removal of the covering sticky action overlay. All columns remain accessible through horizontal table scrolling.

## Limits and safety confirmation

These tests establish frontend component, layout and intercepted API interaction behavior. They do not prove live SMS delivery, production server authorization, real import persistence, actual export contents, real document access or financial data correctness. Existing service behavior was deliberately not changed or exercised against production. Not every permission/record combination was visually tested; original conditions are retained and existing permission/eligibility tests pass.

Final Git scope: **7 modified existing frontend files and 6 new frontend files** (presentation component/styles, test, browser script and report). Existing tracked source changes total 30 inserted and 18 removed lines; the generated build-info change was removed. No pre-existing user edits were overwritten; the working tree was clean at the initial inspection.

No backend files, migrations, database records or production configuration were changed. No customer data was read or modified. No commit, push, deployment or production-service restart was performed. All task changes are frontend files only.
