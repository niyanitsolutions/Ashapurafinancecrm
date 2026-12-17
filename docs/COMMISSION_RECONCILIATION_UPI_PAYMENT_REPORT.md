# Commission reconciliation, Partner UPI KYC and payment management

## Implementation plan and initial findings

The global financial-visibility changes already present in the working tree are
preserved. This assignment starts from that dirty tree; they are not discarded.

1. Extend existing bounded Owner commission recovery to canonical applications and
   confirmed Loan/Daily disbursement evidence. Reuse the existing posting engine,
   case uniqueness, transactional version fencing and immutable event snapshots.
2. Add server-calculated payment preparation, explicit full/partial validation and
   retain existing receipt idempotency, approval, hold, version and payment history.
3. Add normalized UPI syntax validation and compatible encrypted KYC storage. New
   final submissions require it; old approved Partners can supply it without altering
   approved bank details or silently resetting KYC approval.
4. Provide beneficiary details and genuine UPI URI QR only with appropriate verified
   beneficiary evidence. There is no bank-payment QR integration in the project:
   display masked bank details and the integration limitation, not an informational
   QR disguised as a payment code. Structural validation is not VPA ownership proof.
5. Extend existing Owner payment modal and Partner KYC/payment presentation; test
   financial concurrency, historical recovery, UPI/QR payloads and responsive UI.

Existing findings: Daily disbursement already posts inside its transaction; Loan
disbursements also use the existing PartnerFinance engine. Recovery currently accepts
Daily row IDs only. Existing payouts enforce approved minus paid and reserve payment
references atomically. KYC scalar answers are encrypted; normal account display is
masked. QR generation already exists for invoices using qrcode; no verified bank QR
or VPA validation provider is configured in this project.

No production access, data edits, backfill, commit, push, deployment or restart.
Live cause of the reported four-versus-two discrepancy remains unverified.

## Delivered behavior

### Confirmed-event reconciliation

The existing Owner-only `/referral-partners/portal/commission-reconciliation`
endpoint now accepts `record_type: "application"` in addition to its existing
default Daily Follow-up mode. The Owner ledger has a bounded preview/apply control
for up to 100 canonical application database IDs. No page-load repair scan, new
scheduler or background worker was introduced.

Application recovery resolves the original application, Case, actual Partner
attribution and stored disbursement receipts. Daily processing delegates to the
existing Daily bridge; Loan processing delegates each original confirmed event
to `PartnerFinance.post_disbursement`. The existing engine selects the applicable
historical effective contract, basis, rate, bounds and version using the stored
event time. Recovery does not fabricate absent financial amounts or receipts.
Missing/ambiguous contracts, uncertain attribution and incomplete legacy evidence
return explicit review outcomes. Draft, rejected and non-disbursed applications
are not newly made eligible. Direct restrictions remain in the original engine.

Any existing case ledger is preserved. A valid authorized ledger is reported as
existing financial history; an unprovable ledger is flagged for review, never
deleted and recreated. Pending, approved, paid, adjusted and legacy histories are
not recalculated. Existing partially populated ledgers requiring tranche-level
repair remain a review case rather than silently adding earnings.

Preview is read-only. Apply uses per-record transactions, original preview application
versions, the existing Case fence, the unique case ledger index, the engine's event
idempotency and existing conflict handling. Concurrent attempts cannot both create
earnings. Each applied record is audited, and the response includes outcome counts
and individual results. Per-record transactions mean earlier successful records can
remain applied if a later record conflicts; repeating preview/apply is safe and does
not duplicate them. No unsafe partial-transaction fallback was added.

New disbursements retain their existing transactional posting hooks. This task does
not change Employee disbursement or Loan approval transitions. The inspected code
confirms older recovery was Daily-row-only; it does not prove why any specific live
application has a missing commission. No production record was inspected or repaired.

### Full and partial payments

The Owner payment modal reads a new Owner-only, no-store payment-preparation endpoint.
The backend returns current ledger version, earned, approved, already-paid, approved
outstanding, hold state and current masked beneficiary information. Approved outstanding
remains **approved balance minus confirmed paid**, following existing adjustments and
approval accounting. Pending unapproved earnings do not become payable.

Single-ledger payment defaults to **Full Payment** and fills the exact current
outstanding. Full amount is read-only; switching back from Partial restores it.
**Partial Payment** permits a positive amount strictly below outstanding. The form
shows the remaining payable. An exhausted or held ledger cannot record another payment.
Existing grouped allocations and their original workflow remain available.

The existing confirmation endpoint now accepts an optional `payment_type` for backward
compatibility. It rechecks ledger version, hold and current outstanding, exact full
amount and strict partial bounds inside the same transaction as the existing reference
receipt, paid projection, immutable appended payment and audit event. Old clients
without `payment_type` retain the existing positive/non-overpayment validation.
Retry matching also checks payment method and date at BSON millisecond precision;
identical retries return the existing result rather than another payment. Stale versions
and competing payments cannot overpay. Existing earned amounts are not changed.

QR/payment-aid reads never record a payment. Manual Bank Transfer, UPI, cheque and
other supported recording remain usable without any QR provider. Actual payment
completion must still be explicitly confirmed with reference and date. This CRM records
confirmation; it does not execute a bank transfer or assert settlement from QR display.

### Paid and partial styling

The existing shared Owner/My Commissions/Payout History component shows Pending
Approval, Payable, Partially Paid or Paid without changing stored accounting meanings.
Partially Paid is amber/orange. Paid has a green badge, green paid figure and distinct
green card border/background only when confirmed cumulative payments cover all earned
commission. Merely opening the modal, scanning or preparing an aid cannot mark it Paid.
Existing confirmed-payment and approval/adjustment history remains visible.

### UPI KYC and compatibility

`upi_id` is a protected required scalar on new Partner KYC final submissions. The
effective existing form response includes it without overwriting published historical
form documents. Draft saves may omit it; final submission may not. Values are trimmed,
lowercased and stored inside existing encrypted KYC answers. No extra identity system,
collection, index or production migration was introduced.

Backend and frontend structural validators share this policy:

- Maximum 255 total characters, exactly one `@`, nonempty prefix and handle.
- ASCII alphanumeric prefix with dot, underscore and hyphen separators.
- Alphanumeric provider handle with dot/hyphen separators; no provider allowlist.
- No internal whitespace or other special characters.

Mobile-based examples (`9876543210@ybl`, `@ibl`, `@axl`, `@paytm`, `@oksbi`) and
name-based examples (`viki@okhdfcbank`, `rahul.sharma@okaxis`, `user@upi`) are accepted.
Future structurally valid handles are not rejected for absence from a hardcoded list.
This is modular structural validation, not a claim of handle existence, bank ownership
or payment-network acceptance. The policy can be refined in the dedicated validators
when an approved provider publishes its supported contract.

Already approved Partners receive a UPI-only update using existing Partner identity,
KYC version/retention checks, encryption and audit conventions. It preserves all other
answers, documents, bank values and overall KYC approval. It clears any old UPI verification
metadata on change. Existing pending/reupload Partners use the normal KYC form; already
submitted historical KYC without UPI remains reviewable. Missing UPI is an action-required
state, not an invented value or a silent approval reset. Expired KYC retains its existing
renewal requirements. Saving normal KYC refreshes the saved beneficiary view.

## QR architecture and confirmed external dependency

The user confirmed that **no approved UPI ownership-verification or bank-transfer QR
provider is configured** and instructed delivery to continue with honest unavailable
states and provider-independent interfaces. That clarification governs this implementation.

`payment_provider.py` defines the adapter contract and returns **None by default**.
A future approved adapter supplies fresh matched `VerifiedUpiPayee` evidence and/or
a genuine supported bank-transfer payload. It must wrap transport/provider failures
without leaking financial secrets. The existing payment module does not need to be
rewritten to connect that adapter.

The UPI adapter path requires a matching normalized VPA, actual nonempty verified display
name, timezone-aware verification no older than five minutes, and no future timestamp.
Only then is a standard `upi://pay` URI encoded with `pa`, `pn`, exact two-decimal `am`,
`cu=INR` and encoded note. Monetary values use the existing integer-paise/Decimal helper;
non-cent values are rejected rather than silently rounding a payment QR. The QR image
uses the project's existing qrcode dependency. Amountless verified beneficiary QR is
available for the own-details view only when a real adapter exists.

Bank QR comes exclusively from an approved adapter's supported interoperable payload;
plain-text account details are never packaged as a pretend payment QR. The adapter
gets only the required saved bank fields server-side. Ordinary Owner/Partner responses
use masked account numbers. No QR payload copies, full account values or provider
secrets are persisted in logs or audit metadata. Provider operations have bounded
timeouts and failure returns an unavailable state, not a failed manual payment.

With the current default **no provider is enabled**, both methods explicitly show:
**“QR unavailable – verification/provider integration required.”** UPI additionally
identifies a missing ID. No ownership verification is fabricated from a checkbox or
format match. Current saved bank/UPI details are still displayed, and manual recording
is unblocked. Amount/method changes clear old QR images immediately and revalidate the
requested amount and beneficiary against current server state. A changed ledger version
requires reopening rather than silently confirming a stale balance.

References consulted: [NPCI UPI FAQ](https://www.npci.org.in/what-we-do/upi/faqs),
[NPCI linking specification 1.6, mirrored PDF](https://www.labnol.org/files/linking.pdf),
and [SBI's description of name/number-based VPAs](https://sbi.bank.in/en/web/customer-care/upi1).
These describe the protocol and identifier concept; they do not verify any saved
Partner VPA. Live bank QR, actual VPA verification, mobile-app scanning and financial
settlement remain the outstanding approved-provider integration work.

## Isolated validation

All modified data is disposable. The real-Mongo fixture owns a loopback replica set
and temporary data directory. Synthetic object storage/SMS are test doubles. Existing
supported Partner/KYC/application upload/submission/Employee verification, Daily and
full Loan workflows create four Partners, four Customers, eight applications and
eight ledgers. Two synthetic ledger rows are deliberately removed only in that test
database to represent missing historical earnings; the six existing rows are compared
unchanged after recovery. Rule IDs, rates and original earned amounts are preserved.

The focused integration verifies Daily and Loan historical recovery, preview/apply,
repeat recovery, eight ledgers without duplicates, existing histories unchanged,
two concurrent recovery attempts with the same reviewed application batch,
Owner-only preparation, masked bank data and unavailable QR, ₹1,000 partial then ₹980
full on ₹1,980, duplicate retry, stale version, concurrent full payments, zero remaining,
and a second ₹2,200 commission paid as ₹500 + ₹700 + ₹1,000 with three separate records.
It also verifies approved UPI-only update preserves every other KYC answer/document/status.

UPI tests cover all supplied numeric/name examples, uppercase/trim normalization, new
handles and malformed/empty/multiple-@/spaces/overlong identifiers. Final KYC submission
without UPI is rejected; valid normalized UPI persists and is never labelled verified.

A synthetic adapter test exercises the provider interface without a real provider:
matched fresh evidence produces a PNG, the actual URI passed to the encoder is parsed
to confirm exact amount, VPA, display name and encoding; stale evidence and provider
failure produce no QR. PNG integrity is checked. **An independent raster QR decoder
and live payment-app scan were not executed**: no decoder is installed, and Windows
headless Chrome's BarcodeDetector is unavailable. URI parsing/encoder capture is not
misreported as an independently decoded PNG or actual beneficiary verification.

### Test results

| Check | Result |
|---|---|
| Initial KYC/finance/Daily + new payment contracts | 43 passed |
| Expanded focused KYC + payment/UPI contracts | 33 passed (overlaps initial run) |
| Final provider/payment/UPI integration suite | 20 passed, including concurrent reconciliation and concurrent payment checks |
| Extended KYC versions/publish, commission scope and global visibility regression | 127 passed |
| Broader Customer/Partner/authentication/Loan frontend | 284 passed in 46 files |
| Partner frontend including UPI examples and Owner payment preparation | 77 passed after the final stale-aid handling change |
| TypeScript | Passed after final changes |
| ESLint | No errors; 8 pre-existing Fast Refresh warnings |
| Ruff | Passed after import/fixture alias corrections |
| Production frontend build | Passed after final changes |
| Production-bundle browser journey | Passed on final production bundle at all four widths |
| `git diff --check` | Passed |

| Width | Partial/full payment and exact outstanding | UPI-only KYC save | Green Paid/My Commissions/Payout History | Overflow/page errors |
|---|---|---|---|---|
| 390 | Passed | Passed | Passed | None |
| 768 | Passed | Passed | Passed | None |
| 1366 | Passed | Passed | Passed | None |
| 1920 | Passed | Passed | Passed | None |

The browser creates actual Owner and Partner sessions, approves synthetic commissions,
opens the real payment modal, switches full/partial and Bank/UPI methods, records two
confirmed payments, verifies zero outstanding/disabled further recording, updates UPI,
and checks Partner green Paid and payout views. Screenshots/results are under
`frontend/node_modules/.cache/commission-payment/browser/`. Local validation logs are
archived in its sibling `validation/` directory. Test gates are `AFS_PARTNER_MONGO_CHECK=1`
and `AFS_PAYMENT_BROWSER_CHECK=1`; pytest uses `--asyncio-mode=auto` and
`PYTHONPATH=backend;tests/api`. Frontend commands use existing local Node 22.

Initial test iterations found a millisecond retry-date mismatch (fixed), an obsolete UI
payment mock without server preparation (updated), and browser selector mistakes
(`getByDisplayValue` is not a Playwright method; ambiguous Payout History text).
These diagnostic failures are not final passes. Existing assertions were retained,
with the payment test now also asserting automatic outstanding and explicit Partial.
No tests in the executed commands were reported as passes when skipped. There were
no skipped cases in the final focused, extended or four-width commands reported
above. Totals overlap: the 20 payment contracts, KYC cases and global visibility cases
are included in the extended run and must not be added to it again. The original
Daily-disbursement and finance-engine regression command additionally passed its
existing tests. The report intentionally lists each run rather than inflating a
combined count.

Existing warnings remain: pytest-asyncio fixture-loop configuration, AnyIO's pytest
deprecation, mongomock datetime deprecations, eight Fast Refresh ESLint warnings and
Vite third-party annotation/large-bundle warnings. They are not suppressed or fixed
through unrelated refactoring. A browser raster QR decoder/live scan is unexecuted,
as explicitly noted above; actual provider settlement/verification is an external
dependency, not a successful local test.

## Exact files changed for this assignment

Previously uncommitted global visibility files and their report remain preserved and
are not claimed as new work in this assignment. Shared finance-router/ledger edits
extend those changes without replacing them.

| File | Reason |
|---|---|
| `backend/app/features/referral_partner_management/finance.py` | Full/partial and stale payment validation; stronger exact retry matching |
| `backend/app/features/referral_partner_management/finance_router.py` | Owner authoritative preparation and own masked beneficiary read |
| `backend/app/features/referral_partner_management/maintenance.py` | Application-mode confirmed-event reconciliation through existing engine |
| `backend/app/features/referral_partner_management/kyc.py` | Compatible effective UPI field, normalized new submission requirement, historical review compatibility |
| `backend/app/features/referral_partner_management/kyc_schemas.py` | Protected required UPI field for new final submissions |
| `backend/app/features/referral_partner_management/portal_router.py` | Authorized UPI-only update on approved own KYC |
| `backend/app/features/referral_partner_management/upi.py` | Modular normalized structural validator |
| `backend/app/features/referral_partner_management/payment_provider.py` | Future approved-provider contract, disabled default |
| `backend/app/features/referral_partner_management/payment_beneficiary.py` | Masked current details, secure UPI-only update, bounded provider adapter/URI/QR utilities |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | Outstanding/full/partial modal, beneficiary method switching, bounded reconciliation and Paid styling |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.test.tsx` | Server preparation and explicit partial-payment regression |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.tsx` | Existing own payment details and approved UPI-only edit |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.test.tsx` | Valid UPI in existing submission fixture |
| `frontend/src/features/referral_partner_management/kycFormState.ts` | Consistent frontend final UPI validation |
| `frontend/src/features/referral_partner_management/kycFormState.test.ts` | Valid UPI in existing state fixture |
| `frontend/src/features/referral_partner_management/upi.ts` | Matching structural validator |
| `frontend/src/features/referral_partner_management/upi.test.ts` | Numeric/name/new-handle and invalid examples |
| `frontend/src/features/referral_partner_management/components/PartnerPaymentDetails.tsx` | Masked Bank/UPI method details and safe unavailable/edit states |
| `frontend/src/features/referral_partner_management/components/CommissionReconciliation.tsx` | Owner bounded preview/apply control |
| `tests/api/test_partner_kyc.py` | Valid shared UPI fixture, required/normalized/non-verified tests and fixture import alias |
| `tests/api/test_commission_payment_recovery.py` | Disposable recovery, financial concurrency, repeated payments, UPI and future-provider contracts |
| `tests/api/test_commission_payment_browser.py` | Owned replica/API/production-preview browser harness |
| `scripts/commission-payment-ui-check.mjs` | Four-width actual Owner/Partner payment and KYC UI journey |
| This report | Plan, scope, delivered behavior, validation and external integration limitations |

## Preservation and remaining limits

No commission formula, rate, rule version, attribution, approval gate, application
status transition, document workflow, registration, PIN/OTP or employee permission was
changed. Existing financial snapshots, bank details, approvals and payment histories
are preserved. Only genuinely missing synthetic/authorized records are recovered by
the controlled operation; there is no production backfill during development.

The original reported live application counts were not investigated through production
records, so no live root cause is claimed. Recovery deliberately refuses to invent
unavailable historical evidence or repair ambiguous/partially populated financial
history automatically. Those outcomes require Owner review.

No commit, push, deployment, production restart or production data change was performed.
