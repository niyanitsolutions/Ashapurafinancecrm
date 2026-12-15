# Partner submission, commission and Employee UI fix

Date: 15 December 2026 (IST).

## Confirmed causes and production boundary

Code inspection confirmed three independent gaps:

1. `PartnerApplicationPage` called the `review` action at the end of the shared Customer wizard and exposed a second top-level release action. The backend also required `partner_review` before release. This forced two confirmations for a manually entered referral.
2. Employee Daily Follow-up saves commit through `daily_operations/workspace_activity.py`. They did not call the Partner commission engine. That engine accepted confirmed Loan Management disbursement events and required the Loan Case's disbursed state. A Daily Follow-up disbursement therefore did not supply the financial event the engine needed.
3. My Referrals derived its external status from application/Loan Case state alone. It did not read the canonical Daily Follow-up status, whose transitions deliberately do not change the Loan Case workflow.

These are confirmed code-level causes, reproduced using disposable data. No production customer records, financial history, employee settings, credentials or database connections were inspected. The cause and repair eligibility of any particular live customer's missing commission remain unverified. No production reconciliation was executed.

The previous shared-application, customer-link, commission-attribution and login/consent implementation reports were consulted. Their attribution evidence, explicit consent, secure document handling and financial authorization rules remain in use.

## Implementation

### Manual submission

The existing Customer wizard remains the only application form. For `origin=manual`, its final button is **Submit to AFS** and its single confirmation calls the existing `submit_to_afs` action. The backend permits a manual draft to use this action directly; the same canonical submission validation and transaction still run. Missing documents roll back release metadata and case creation.

Draft saving, reopening, original customer/application IDs, upload handling and access checks remain intact. Customer-link drafts retain their existing Partner-review/direct-submission settings and consent rules. Previously reviewed drafts can still finish through their compatible existing release action.

### Daily Follow-up commission bridge

The existing Daily Follow-up transaction invokes a narrow Partner financial bridge after its validated save. The bridge:

- Requires the exact canonical application working key, submitted loan application, genuine audited referral attribution and a released referral.
- Validates approved/disbursed amounts against the saved record and its immutable first disbursement history entry.
- Stores a stable `daily:<record-id>` receipt in the existing Loan Case financial-event list. The receipt identifies the actual Daily Follow-up ID/version, confirmation time, amounts and original referral. It is not an invented Loan Case stage transition.
- Calls the existing commission engine for Partner/product matching, effective dates, approved/disbursed basis, paise rounding, exceptions, ledger posting and notifications.
- Uses the existing transaction, case version and unique case ledger boundary. A repeated save cannot create another earning. Existing financial ledgers, including paid ledgers, are preserved. Changed disbursement amounts and cross-channel financial ambiguity require review rather than automatic additional earnings.

The Loan Case business status, Employee processing, Daily Follow-up validation, disbursement calculations and payout/approval workflows are unchanged. Missing rules continue to produce existing Owner financial exceptions; valid Employee saves are not turned into invented commissions.

New postings also preserve the approved amount as a calculation snapshot. The existing ledger shows approved and disbursed amounts, selected basis, rate, rule version and commission. Historical postings without an approved snapshot show that it was not recorded rather than reconstructing history from today's case values.

### Partner visibility

My Referrals reads only the scoped application's canonical Daily Follow-up status, permitted status label and due date. It applies the existing business-date projection for pending/next follow-up and exposes permitted neutral statuses, including disbursed and rejected. Hold/re-eligibility labels are neutral; reasons, remarks, Employee identities and internal notes are not serialized. Unknown custom internal statuses retain the existing generic review presentation.

All queries remain constrained by the authenticated Partner's ID. No source label grants attribution.

### Employee actions

Fresh Leads and My Leads expose **+ Add Customer** using the existing `StaffAddCustomer` modal and retain **Create Lead**. Document Collection removes only **Create Lead**, retaining Add Customer and Bulk Upload. The existing Lead/Customer creation and view permissions gate these controls and the existing backend authorization still applies.

## Safe historical recovery

Owner-only `POST /api/v1/referral-partners/portal/commission-reconciliation` accepts a bounded list of existing Daily Follow-up record IDs. It defaults to a read-only preview:

```json
{"records": [{"id": "<existing-daily-follow-up-id>"}]}
```

The response includes per-record results and versions, plus counts for the requested batch. An apply request must explicitly set `apply: true` and supply each previewed version. Each record is independently transactional and revalidated; completed records can be retried safely. This is a resumable batch, not a claim of one transaction spanning the entire list. Apply outcomes are audited in that record's transaction.

Eligible missing Daily Follow-up earnings replay the real saved disbursement. Existing earnings are preserved. Direct acquisition, uncertain attribution, missing history, invalid evidence, conflicting rules and historical amount corrections are reported for review. The tool does not infer financial events from a status label or current amount alone. Existing Loan Management exception resolution remains available for its already stored confirmed events.

There is no startup backfill, background repair, production script execution or financial-history rewrite. Preview totals cover the explicit batch, not an uninspected production installation. Operators must review the preview before any future authorized apply operation.

## Disposable nine-customer result

All nine applications were created through the manual Partner API, uploaded through the shared document mechanism, reopened and submitted directly with one action. Actual Employee APIs moved them to Daily Update, saved pending and next follow-up states, then saved disbursement. No test patched a workflow stage to make these nine commissions pass.

Each has an approved amount of INR 500,000 and a disbursed amount of INR 400,000. The configured dummy rules and verified earnings are:

| Customer | Product | Basis | Rate | Commission (INR) |
|---|---|---|---:|---:|
| P1-C1 | Personal Loan | Disbursed | 1% | 4,000 |
| P1-C2 | Personal Loan | Disbursed | 1% | 4,000 |
| P1-C3 | Business Loan | Disbursed | 2% | 8,000 |
| P2-C1 | Personal Loan | Approved | 1.5% | 7,500 |
| P2-C2 | Business Loan | Approved | 2.5% | 12,500 |
| P2-C3 | Personal Loan | Approved | 1.5% | 7,500 |
| P3-C1 | Business Loan | Disbursed | 3% | 12,000 |
| P3-C2 | Personal Loan | Disbursed | 1% | 4,000 |
| P3-C3 | Business Loan | Disbursed | 3% | 12,000 |

Checks verify the same application/referral/customer relationships, correct Partner ledger and product rules, canonical displayed status after follow-up/disbursement, and one posting after repeated saves. A named Follow-up option is exercised through the existing status registry alongside pending/next follow-up. All three Partners' lists contain exactly their own customers/earnings; foreign referral details and financial statements return 404. A missing-commission historical fixture is previewed without writes, reconciled and retried without duplication.

Each of P1/P2/P3 also gets a separate customer link and a freshly OTP-registered customer who signs in using the unchanged PIN login API. Claims are retried without creating duplicate applications, explicit consent is submitted, and the original Partner-review mode is honored. The resulting total is twelve applications and nine earned manual commissions; undistributed link applications do not earn merely by being submitted.

Six Direct acquisition labels are tested through staff intake, document confirmation, normal staff submission, Employee movement and Daily Follow-up disbursement. Only the synthetic acquisition label varies in those fixtures; these are not tests of the external Meta/Website ingestion transports. A spy rejects any attempt to look up Partner rules. No Partner earning or Partner referral visibility is created. Existing commission-scope tests independently cover Direct sources and genuine attribution boundaries through Loan Management.

## Files changed

| File | Purpose |
|---|---|
| `backend/app/features/customer/assisted_pin.py` | Narrow assisted-customer PIN initialization/provenance checks; see the PIN report. |
| `backend/app/features/customer/staff_intake.py` | Invoke secure initialization inside existing staff intake transaction. |
| `backend/app/features/daily_operations/workspace_activity.py` | Call financial bridge inside existing Daily Follow-up transaction. |
| `backend/app/features/referral_partner_management/daily_commission.py` | Validate actual Daily Follow-up evidence and reuse existing engine. |
| `backend/app/features/referral_partner_management/finance.py` | Accept verified Daily receipts, preserve duplicate/cross-channel boundaries and snapshot approved amount. |
| `backend/app/features/referral_partner_management/finance_router.py` | Owner-only bounded preview/apply recovery endpoints. |
| `backend/app/features/referral_partner_management/maintenance.py` | Dry-run classification, versions, transactional replay and audit outcomes. |
| `backend/app/features/referral_partner_management/portal_service.py` | Single manual release and assisted DOB credential integration. |
| `backend/app/features/referral_partner_management/portal_router.py` | Scoped permitted canonical follow-up status projection. |
| `frontend/src/features/customer/pages/StaffAddCustomer.tsx` | DOB fallback when the product form has no DOB field. |
| `frontend/src/features/customer/pages/StaffAddCustomer.test.tsx` | Preserve existing intake tests with valid DOB input. |
| `frontend/src/features/leads/pages/LeadListPage.tsx` | Reuse existing Add Customer modal in Fresh/My Leads. |
| `frontend/src/features/leads/pages/EmployeeLeadActions.test.tsx` | Existing grants and both action-button locations. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Remove only Create Lead. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.test.tsx` | Updated required button absence; other scoped actions retained. |
| `frontend/src/features/referral_partner_management/pages/PartnerApplicationPage.tsx` | Manual-only single-confirmation adapter. |
| `frontend/src/features/referral_partner_management/pages/PartnerApplicationPage.test.tsx` | Shared wizard save/conflict and direct manual confirmation. |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | Collect required DOB in assisted Partner creation. |
| `frontend/src/features/referral_partner_management/portalApi.ts` | Optional DOB transport compatibility. |
| `frontend/src/features/referral_partner_management/financeApi.ts` | Optional approved snapshot type for existing postings. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | Display both recorded financial amounts without changing actions. |
| `scripts/partner-portal-ui-check.mjs` | Existing browser journey extended for single submission, assisted PIN/reset and Employee actions. |
| `tests/api/test_partner_portal_browser.py` | Four widths; isolated Employee and mocked SMS setup. |
| `tests/api/test_partner_referrals.py` | Replace obsolete two-step manual expectation; real rollback coverage retained in new Mongo test. |
| `tests/api/test_partner_daily_commission_workflow.py` | Nine real workflows, three fresh links, six Direct labels, PIN/recovery/concurrency scenarios. |
| `tests/api/test_assisted_pin_registration_regression.py` | Reuse unchanged OTP/registration/concurrency tests on a fixture-owned Mongo replica. |
| `docs/PARTNER_SUBMISSION_AND_COMMISSION_WORKFLOW_FIX_REPORT.md` | Consolidated report. |
| `docs/CUSTOMER_DEFAULT_PIN_INITIALIZATION_REPORT.md` | Credential-specific findings, safety and validation. |

## Validation

| Check | Final result |
|---|---|
| Partner referral/finance/access/security, assisted workflows, PIN, Daily Update and multi-bank regression | **110 passed** |
| Real-Mongo Partner commission attribution, rule/basis, Direct-source, isolation and paid-history scope suite | **34 passed** |
| Unchanged registration/OTP and concurrent credential contracts on owned Mongo | **16 passed** |
| Final focused nine-customer, fresh-link, Direct, assisted PIN and recovery/concurrency run | **5 passed**; included in the broad suite above |
| PIN account-summary verification after final reporting refinement | **3 passed**; same test IDs included above |
| Frontend affected features and Employee controls | **82 passed**, 15 files |
| Final production-build browser journey | **4 passed**: 390, 768, 1366, 1920 px |
| TypeScript | Passed, `tsc -b --noEmit` |
| Ruff, every changed Python file | All checks passed |
| ESLint, whole frontend | 0 errors; 8 existing Fast Refresh warnings |
| Production frontend build | Passed; existing third-party annotation and large-bundle warnings |
| Whitespace/scope review | Passed |

The first three backend batches contain 160 distinct checks. The focused/repeated checks overlap and must not be added again. Existing pytest/plugin and mongomock deprecation warnings remain. An obsolete manual two-step test was updated to the requested one-step behavior; missing-document rejection and rollback now run against real MongoDB rather than a session mock. Date-entry fixtures use the existing on-screen DD/MM/YYYY format. No security assertions were disabled.

The final focused test injects a commission-audit failure and verifies that the Daily Follow-up record, Loan Case event list and ledger all roll back. Retrying succeeds. Concurrent saves and credential initialization yield success/conflict or preserved-state outcomes without duplicate postings or overwritten PINs.

All MongoDB integration runs use the existing opt-in fixture, which starts and cleans up its own disposable loopback replica set. Only private storage/SMS transport boundaries are mocked; no real SMS or production storage/database calls are used. Browser tests cover actual Partner and Employee forms, new customer PIN login/reset, shared document/review submission, customer-link consent, Owner earning approval/partial payout and Partner read-only statements. The nine-customer Employee Daily Update journey runs separately through actual APIs; the older browser financial fixture still uses its documented Owner stage override to isolate the existing Loan Management/payout UI. Mobile financial and desktop submitted-application screenshots were inspected. Synthetic private-storage thumbnails can appear as placeholders because external object URLs are blocked; live storage delivery is not claimed as tested.

Reproduction from the repository root uses the local Python environment:

```powershell
$env:PYTHONPATH='backend;tests/api'
$env:AFS_PARTNER_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest --asyncio-mode=auto tests/api/test_partner_daily_commission_workflow.py tests/api/test_partner_commission_scope.py tests/api/test_partner_finance.py tests/api/test_partner_referrals.py tests/api/test_partner_portal_security.py tests/api/test_partner_portal_access.py tests/api/test_pin_auth.py tests/api/test_daily_operations.py tests/api/test_daily_multi_bank.py tests/api/test_daily_simple_entry.py tests/api/test_assisted_pin_registration_regression.py -q
$env:AFS_PARTNER_BROWSER_CHECK='1'
$env:AFS_FRONTEND_VALIDATION_ROOT='D:/AFS crm project/frontend'
backend/.venv/Scripts/python.exe -m pytest --asyncio-mode=auto tests/api/test_partner_portal_browser.py -q
```

Frontend commands run from `frontend`: affected `vitest run ... --maxWorkers=2`, `tsc -b --noEmit`, `eslint .`, and `vite build`, using the existing local Node 22 executable. Test logs are archived under ignored `frontend/node_modules/.cache/partner-submission-fix/logs`. Browser screenshots remain under ignored `frontend/node_modules/.cache/partner-shared-workflow/browser`. Generated tracked TypeScript build metadata was restored.

## Database changes and remaining limits

No new collection, index or migration was required. The existing financial-event dictionary gains Daily Follow-up receipt metadata, new immutable postings may include an approved-amount snapshot, and the existing User PIN fields are initialized only for eligible missing credentials.

Production records, rules, missing-earning counts and actual SMS delivery are unverified. Recovery cannot fabricate missing historical confirmation evidence, choose between conflicting rules/provenance, reinterpret an existing paid ledger, or automatically authorize an amount correction across financial channels. Those records receive review outcomes/existing exceptions. Historical approved amounts that were never snapshotted are not reconstructed for display. Custom internal follow-up labels do not become externally visible automatically.

No commit, push, deployment, production restart, production migration/index operation or production data change was performed.
