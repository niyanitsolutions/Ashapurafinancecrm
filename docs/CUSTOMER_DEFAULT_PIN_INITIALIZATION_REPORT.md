# Assisted customer default PIN initialization

Date: 15 December 2026 (IST).

## Findings

Partner manual creation and Employee Add Customer created Customer users with a private random password, no PIN and a forced password-change flag. They did not initialize the requested DOB-year credential.

The extended browser check also confirmed that initializing a PIN alone was insufficient: the old `must_change_password` flag sent a successful PIN login to the password-change page. Successful assisted PIN initialization now clears this customer-only flag, consistent with existing PIN enrollment/reset behavior. Employee/Partner authentication flags are not changed.

Forgot PIN eligibility requires an existing configured PIN and binds the OTP challenge to that account. A legacy missing-PIN account can receive the non-enumerating recovery SMS without receiving a valid reset authorization. Missing assisted credentials are therefore a confirmed related code condition; they do not prove the cause of any supplied production screenshot. Actual provider delivery, challenge expiry/attempt state and the live customer's credential state remain unverified. No OTP restriction or provider configuration was weakened or changed.

## Implementation and safeguards

The existing secure `hash_pin` utility hashes the four-digit year from a valid customer DOB. Neither credentials nor hashes are returned in intake/recovery responses or audit metadata. DOB values must be valid, not future dates and within the supported birth-date range. Missing DOB never generates a guessed or random PIN.

New Partner Add Customer collects DOB explicitly. Employee Add Customer reuses the existing product-schema DOB field; where absent, a DOB field is added only to that staff form. Direct Customer Portal registration, its chosen PIN, OTP and login components are unchanged.

Initialization runs inside the existing assisted creation transaction after establishing exact User, Customer and application relationships. It requires reliable provenance:

- Employee/Owner creation: existing `staff_assisted` origin and exact matching application/account creator whose real role is Employee/Owner.
- Partner creation: manual Partner attribution, customer authorization through the existing flow, exact matching account/application creator with Partner role, and existing audited referral-creation evidence.

Names, mobile matches, DOB alone, source labels and inferred Partner ownership are insufficient. Direct registrations and uncertain historical accounts are not initialized by guessing.

An existing nonempty PIN is always preserved, including a PIN that differs from the DOB year. Atomic matching on missing PIN and credential epoch prevents concurrent initialization from replacing a configured/reset PIN. Initialization increments the existing PIN epoch and writes a credential-free audit event in the same transaction. No additional user/identity/customer record is created by backfill.

Older clients may omit DOB because the API field remains compatible. Such a missing-DOB account receives no invented credential and is reported for manual review by the recovery preview. New explicit DOB inputs are required; existing product-schema validation is preserved, so a product that permits missing DOB still receives the same safe no-initialization handling. Existing authorized Customer PIN enrollment/recovery remains available under its existing rules.

## Existing-account recovery

Owner-only `POST /api/v1/referral-partners/portal/assisted-pin-initialization` accepts up to 100 explicit existing application IDs per request. Default `apply: false` performs a read-only preview. Counts and per-record IDs/versions distinguish:

- Eligible missing credential.
- Existing PIN preserved.
- Missing or invalid DOB.
- Uncertain provenance.
- Missing account/customer linkage.
- Missing schema requiring review.
- Concurrent change or record changed since preview.
- Successfully initialized records during an explicit apply.

The response also includes `account_summary`: unique account references in the requested batch, eligible Employee and Partner accounts separately, initialized accounts, existing PINs preserved, missing/invalid DOB, uncertain source, missing linkage and manual-review records. Eligible account counts are deduplicated by account ID across applications. These are scoped batch outcomes, not invented production-wide totals or mutually exclusive partitions of every application record.

The existing Customer DOB is preferred. If absent, only a visible DOB field in the actual stored product form may supply the value. Co-applicant data, arbitrary similarly named fields and unrelated accounts cannot supply credentials.

Apply requires the versions returned by preview. Each record is revalidated and processed in its own transaction; the bounded batch is resumable/idempotent, not globally atomic. A failure cannot commit that record's PIN without its audit entry. Existing configured credentials are preserved on retries. Apply outcomes, including review skips, receive audit entries. Counts describe the explicit reviewed batch; no production-wide count was invented.

No automatic production backfill, migration, index change, startup repair or production customer-record inspection was performed. The endpoint is prepared and tested for a future separately controlled Owner review/apply operation.

## Validation

Disposable real-Mongo tests verify both assisted creation paths, secure hashed storage, PIN login, optional legacy missing DOB, invalid/future DOB rejection, existing-PIN preservation, uncertain-origin and missing-linkage skips, dry-run no-write behavior, repeat initialization, missing legacy credential epochs and concurrent retries.

The existing Forgot PIN flow is exercised with mocked accepted SMS transport: account-bound OTP verification, successful reset, OTP reuse rejection, old-PIN rejection and new-PIN login. Existing registration/OTP tests are reused unchanged on a test-owned Mongo replica for validation, expiry, attempts/resend, audit rollback, single-use proof, concurrency, non-enumeration and historical lead isolation.

The extended four-width browser journey creates a Partner customer and an Employee customer through their actual forms, verifies each new customer's PIN login, resets through Forgot PIN and verifies old/new credential behavior. Test credentials remain synthetic; no real SMS is sent.

Final numeric test/check results appear in the consolidated [workflow report](PARTNER_SUBMISSION_AND_COMMISSION_WORKFLOW_FIX_REPORT.md). That report also lists every changed file. No authentication routes, registration services, employee permission grants or role mappings were modified.
