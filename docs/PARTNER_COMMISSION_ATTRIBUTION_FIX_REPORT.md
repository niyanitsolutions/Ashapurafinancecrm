# Partner-only commission generation and attribution

15 December 2026, Asia/Kolkata. Implemented and verified locally. No production data was read or changed; no commit, push, deployment or production service restart was performed.

## Confirmed code-level causes

The confirmed-event processor already skipped applications with no attribution. It did **not** verify the referral provenance behind an attributed application before selecting a rule. A stale/manipulated Partner ID could therefore influence calculation. Ledger reads checked only the stored ledger Partner ID, without checking the underlying referral/application/event relationship. Financial dashboard aggregates also summed those unverified rows.

The processor hardcoded actual disbursed tranche amounts. The Owner could not choose an approved-amount basis. Rule and ledger responses lacked resolved names, so the UI rendered Partner/product IDs. These are findings from the inspected code and isolated tests; the deployed version and any specific incorrect production records were not inspected or claimed as proven.

## Referral classification and eligibility

One finance-only provenance check is reused by posting, ledger reads, historical Partner entry reads and financial metrics. It does not change customer acquisition or persist a new customer classification.

- Direct applications have no valid trusted referral relationship. Walk-in/manual/Customer Portal/Meta Ads/Self Assisted/Website/other labels never grant eligibility. Direct cases do not look up Partner rules.
- Modern manual referrals require the existing explicit customer authorization and the server-created application/referral audit relationship. Merely entering a person's details as an employee or Partner is insufficient.
- Link referrals require the server-created referral audit and the original stored link's Partner/product relationship. Expired or soft-deleted links may still support existing earned history; this does not reactivate those links or permit new applications.
- Legacy referrals use the actual existing `referral_leads` relationship for that application's lead and exact Partner, not its acquisition-source text.
- Existing audited Owner corrections are recognized. They cannot silently transfer a previously earned or paid ledger to another Partner.
- Posting requires the submitted application, its exact disbursed Loan Case and a matching confirmed event. Event amount, Partner, referral identity and timestamp are taken from the stored confirmed event rather than trusting a replacement caller snapshot.

Invalid attribution generates no commission and performs no rule lookup. A confirmed event with invalid attribution is recorded in the existing Owner exception queue without inventing earnings or breaking disbursement. An invalid Partner is not notified about another customer's event.

The old unscheduled historical loan reconciliation helper now verifies the same trusted relationship and refuses confirmed-event loans, so it cannot bypass or compete with the event ledger. Existing status-based historical reconciliation for genuine older loans and issued-policy processing remain in their original workflows. No historical scan or regeneration was run against production.

## Exact rule matching and amount basis

Rule selection retains exact Partner/product IDs, activation, effective dates, supersession boundaries and existing specificity precedence: Partner/product override, Partner-wide override, product default, then global default. It never matches by display name. Conflicting top-ranked rules are not arbitrarily selected. Legacy contract fallback remains limited to genuine legacy referrals and now also respects any stored exact product restriction.

The existing immutable Owner rule-version wizard has **Commission Calculation Amount Basis** with Approved Amount and Disbursed Amount. Prospective replacements inherit the prior selection. The selected value is stored with the version; each earning snapshots the basis, calculation amount, rate, rule ID/version and originating event/application.

| Approved amount | Confirmed disbursement | Rate | Configured basis | Commission |
|---:|---:|---:|---|---:|
| ₹5,00,000 | ₹4,00,000 | 1% | Approved Amount | ₹5,000 |
| ₹5,00,000 | ₹4,00,000 | 1% | Disbursed Amount | ₹4,000 |

Approved Amount uses the Loan Case's existing `offered_amount`, which the existing loan mapper exposes as approved amount. It never substitutes the requested application amount. Disbursed Amount uses each actual confirmed tranche. Calculation remains Decimal with integer-paise, half-up rounding.

Approval-based percentage earnings apply **once per application**, on its first eligible confirmed disbursement. Additional tranches retain their event record without paying the full approval again, consistent with the existing once-per-case fixed-contract convention. Existing flat-contract behavior and caps remain.

Missing approved amounts, missing/conflicting rules, unsupported basis values or an attempted basis switch on an already-earned ledger produce clear existing Owner exceptions rather than zero/fabricated earnings. Disbursement still completes. A basis switch on an existing ledger requires Owner financial reconciliation or a consistent applicable rule; the processor does not silently offset, recalculate or move paid history. New applications use their applicable new version normally.

## Backward compatibility and financial history

Old rules/postings without `amount_basis` retain their actual historical disbursed-amount semantics. No rule, posting or historical value is backfilled or recalculated. Old rule-publication request-key fingerprints are recognized for unchanged disbursed-basis retries. Existing request keys with genuinely different terms remain conflicts.

Only optional fields on existing rule/posting documents and additive read-response names are used. No database collection, index, migration or production operation was added. The established unique indexes remain: one workflow per application and one commission ledger per case. Tests install these existing indexes only on disposable databases.

The processor retains the existing transaction, event-ID replay check, unique case ledger and optimistic ledger version update. A single application's original case and application IDs are reused. Repeated events/API calls/retries cannot create another ledger or another Partner's earnings. Immutable postings, rule snapshots, decisions, adjustments and payments are retained; approval, holds, payout authorization and reversal mechanisms are unchanged.

## Partner isolation and readable views

Both Partner ledger APIs derive the Partner from the authenticated identity, ignoring a caller's attempted alternate Partner filter. Statement downloads enforce the same ownership/provenance checks. Current Owner and Partner commission views filter before pagination, so counts do not include Direct/unverifiable rows. Confirmed-event ledgers must match their application, product, original referral and stored case events. Genuine original earning history remains visible to its original Partner after an audited attribution correction.

Financial dashboard balances use the same valid ledgers. Eligible-disbursement totals validate the underlying event relationship, including genuine events awaiting a rule, rather than treating an unrelated source label as a Partner earning.

Owner/Partner rule and ledger views resolve Partner, customer and loan product names through existing master relationships. Missing product references show **Unavailable product** rather than a database ID. Posting details show Approved/Disbursed Amount, exact calculation amount, percentage/fixed rate, calculated commission and immutable rule version. Existing approval/payment controls remain. Owner exceptions display their specific reason.

Unverifiable historical rows remain stored and untouched, but are excluded from current Partner financial views; existing Owner historical settlement access remains available for review. No production cleanup or automatic reclassification was performed.

## Exact changed files

| File | Reason |
|---|---|
| `backend/app/features/referral_partner_management/finance.py` | Shared finance provenance, basis configuration/calculation/snapshots, old fingerprint compatibility, safe exceptions and name enrichment. |
| `backend/app/features/referral_partner_management/finance_router.py` | Genuine-ledger pagination, safe display names and statement isolation. |
| `backend/app/features/referral_partner_management/service.py` | Same validation for historical Partner entry reads; prevent confirmed-event loans entering historical reconciliation. |
| `backend/app/features/referral_partner_management/reporting.py` | Align financial totals and confirmed-disbursement metrics with validated relationships. |
| `frontend/src/features/referral_partner_management/financeApi.ts` | Additive typed basis, calculation amount and resolved name fields. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.tsx` | Basis selection in existing version wizard and readable scope names. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.test.tsx` | Owner basis publication, replacement inheritance and name display. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | Customer/Partner/product names, basis values and clear rate units. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.test.tsx` | Calculation/name/fallback display assertions, preserving existing payout tests. |
| `frontend/src/features/referral_partner_management/pages/PartnerReportsPage.tsx` | Show existing commission-exception reasons. |
| `tests/api/test_partner_commission_scope.py` | 34 focused real-MongoDB cases with authoritative indexes and actual acquisition/disbursement APIs. |
| `scripts/partner-portal-ui-check.mjs` | Extend existing browser journey with basis selection and resolved financial names/calculation display. |
| `docs/PARTNER_COMMISSION_ATTRIBUTION_FIX_REPORT.md` | Consolidated implementation and validation report. |

The working tree was clean at task start; earlier committed work was preserved. Generated TypeScript build metadata is restored, and task logs are archived outside the tracked source tree.

## Validation

| Executed check | Result |
|---|---|
| Combined backend commission, historical approval/payout, portal access/security and attribution regression | **78 passed** |
| Focused real-MongoDB commission cases included above | **34 passed** |
| Frontend referral/commission feature suite | **57 passed, 12 files** |
| Existing real-MongoDB Partner browser journeys at 390/768/1366 px | **3 passed** |
| TypeScript | Passed (`tsc -b`) |
| Ruff, changed Python files | All checks passed |
| ESLint, whole frontend | 0 errors; 8 existing Fast Refresh warnings |
| Production frontend build | Passed; existing third-party annotation and bundle-size warnings |
| Diff whitespace and scope review | Passed |

Counts overlap: the 34 focused cases are included in the 78-test backend run. Real persistence/idempotency, receipt uniqueness, transaction rollback and concurrent retries use the repository's existing disposable loopback MongoDB replica infrastructure, not a substituted persistence mock. Dummy private storage and SMS transport are isolated; no real messages or production records are used.

The final browser run uses the production build and verifies both amount-basis choices in the existing Owner wizard, resolved customer/Partner/product names, calculation display, earning approval, partial payment and Partner read-only statements. Existing KYC/rejection, manual/link application, document and suspension assertions were retained. Approved-versus-disbursed monetary calculations are separately verified against real MongoDB for both manual and link-origin applications. Screenshots of the final financial views were reviewed.

### Coverage of the assignment's 40 scenarios

| Required scenario numbers | Executed coverage |
|---|---|
| 1–3, 12–15 | Exact Partner/product tests for P1/P2/P3, Personal/Business products and competing override/default rules. |
| 4–9 | Seven non-Partner source cases; rule lookup is forbidden by a test spy and disbursement must still succeed. |
| 10–11 | Invalid/missing/other Partner IDs, forged referral, absent consent/provenance and unknown origin; no money/rule lookup. |
| 16–17 | Missing-rule resolution regression plus inactive/future/expired rule exceptions. |
| 18–20 | Both bases with different approved/disbursed amounts, for manual and link-origin applications. |
| 21–22 | Immutable earning comparison after rule replacement; old missing-field rules, old request fingerprint replay and historical defaults. |
| 23–25 | Draft/submitted/approved stage tests cannot search a rule or create earnings. |
| 26–30 | Actual disbursement APIs, original application IDs, shared event replay, legacy helper exclusion and existing real transaction/concurrency rollback tests. |
| 31 | Two products/applications for the same customer earn independently. |
| 32–36 | Exact own-Partner lists, alternate Partner query ignored, cross-Partner statement rejected, Direct fabricated history filtered from both APIs/metrics without deleting it, original paid Partner preserved after correction. |
| 37–40 | Resolved names, exact bases/amounts, percentage display and missing/deleted product references in backend/frontend/browser checks. |

Initial test-only issues were resolved without weakening assertions: a replay test needed the dummy user ID from the database rather than the intentionally limited public Partner response, a cloned dummy Direct application needed a distinct creation key to respect the real unique index, and a browser name assertion needed its actual fixture name. A missing percentage unit and a presentation separator were also corrected in the UI. No existing assertions were removed or skipped.

### Reproduction

From the repository root, using the project-local Python and existing local MongoDB test setup:

```powershell
$env:PYTHONPATH='backend;tests/api'
$env:AFS_PARTNER_MONGO_CHECK='1'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_commission_scope.py tests/api/test_partner_finance.py tests/api/test_partner_portal_security.py tests/api/test_partner_portal_access.py tests/api/test_referral_partner_management.py -q
$env:AFS_PARTNER_BROWSER_CHECK='1'
$env:AFS_FRONTEND_VALIDATION_ROOT='D:/AFS crm project/frontend'
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_partner_portal_browser.py -q -s
```

Frontend commands from `frontend`: `vitest run src/features/referral_partner_management --maxWorkers=2`, `tsc -b`, `eslint .`, `vite build`. Existing local Node 22 and Chrome infrastructure was used.

Logs are archived in ignored `frontend/node_modules/.cache/partner-commission-fix/logs`; screenshots are in `frontend/node_modules/.cache/partner-shared-workflow/browser`. Generated TypeScript build metadata was restored to its original tracked contents. Test-owned MongoDB/API/preview/browser processes exited through fixture cleanup. Final scope and whitespace checks passed.

## Remaining limits and scope confirmation

Production provenance/history and runtime performance were not inspected. Read views validate candidate historical ledgers to produce correct filtered totals/pagination, so query cost depends on the Partner's ledger history. Unresolvable references need Owner review; they are not guessed, erased or silently repaired. Basis changes on an already-earned case require explicit financial reconciliation. Existing dependency/deprecation/build warnings remain outside scope.

No customer registration, application/draft/submission, document, employee processing, approval or loan-disbursement implementation files were changed. No permissions, roles, grants, KYC/agreement rules, Partner access or payout/payment authorization rules were modified. Existing historical commission records remain unchanged. No production records, database migrations or index operations were performed; no commit, push or deployment was performed.
