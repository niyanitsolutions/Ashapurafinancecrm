# Owner-created Partner accounts

## Inspection and implementation plan

The December 3 authorization replaces only Partner creation/invitation. Other
Partner Portal enhancements remain separate outstanding work.

The backend uses FastAPI feature routers/services/repositories and MongoDB.
`users` is the authoritative shared identity collection with a unique mobile
index. `UserRepository.require_available_mobile` also detects legacy formatting
and deleted identities. A User has one primary role; adding a Partner profile to
an unrelated identity would require additional access architecture, so creation
must reject occupied mobile numbers without changing those identities.

Partner profiles reference users through `user_id`, which already has a unique
index. The creation API currently has a matrix create gate but calls Auth's OTP
invitation service, whose separate check already denies Employee invitations.
The UI nevertheless offers creation to Employees with that matrix grant. Partner
list/detail access is separately permission-controlled and must stay unchanged.

Reuse bcrypt and `PasswordStr`, existing active-account login, password recovery,
`must_change_password`, Partner pending approval, existing profile serialization,
and the audit model. Never infer mobile verification from Owner creation. Create
identity/profile/audit inside a mandatory session transaction; use the existing
atomic code counter (gaps after failed creation are acceptable). Existing unique
indexes prevent duplicate identities; do not migrate existing data or indexes.

Changed files and purposes (listed before editing):

- `backend/app/features/referral_partner_management/router.py`: Owner-only POST.
- `backend/app/features/referral_partner_management/service.py`: atomic password-based creation, duplicate handling and service-level Owner check.
- `backend/app/features/referral_partner_management/schemas.py`: initial/confirmation password validation and temporary-password flag.
- `backend/app/features/referral_partner_management/dependencies.py`: describe creation versus view gates and enforce first-login password change for Partner APIs.
- `backend/app/features/auth/constants.py`: retire new Partner OTP invitations; retain Customer invitations and all recovery behavior.
- `frontend/src/features/referral_partner_management/api.ts`: typed creation payload.
- `frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.tsx`: Owner-only creation modal, validation and temporary-password generation.
- `tests/api/test_referral_partner_management.py`: update creation fixtures and add authorization/identity/password regressions.
- `tests/api/test_auth.py`: assert retired invitation behavior and retain recovery/single-use-ticket coverage.
- `frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.test.tsx`: Owner/Employee visibility, password and submission behavior.
- This report: plan, final file inventory, checks and limitations.

Directly required validation additions identified during implementation:

- `tests/api/test_partner_account_creation_mongo.py`: launch an owned temporary
  loopback replica set; prove concurrent uniqueness and identity/profile/audit
  rollback, and host the real API/frontend browser journey.
- `scripts/partner-account-creation-ui-check.mjs`: Chromium journeys for Owner,
  Employee with historical view/create grants, and a new temporary-password Partner.
- `docs/screenshots/partner-account-creation/owner-create-390.png`: mobile form evidence with passwords masked.
- `docs/screenshots/partner-account-creation/owner-create-768.png`: tablet form evidence with passwords masked.
- `docs/screenshots/partner-account-creation/owner-create-1366.png`: desktop form evidence with passwords masked.
- `docs/screenshots/partner-account-creation/results.json`: three-width browser assertion results.

No permission catalogue, grants, roles, unrelated access rules, production data,
deployment, dependency updates or service restarts are in scope. Existing pending
invitations may finish their already-issued verification flow; issuing new Partner
signup OTPs is disabled. Existing Partner login and recovery remain available.

## Implemented behavior

The existing POST `/referral-partners` now requires an active Owner, independently
of historical matrix grants. The service repeats this check for non-HTTP callers.
Employee Partner list/detail permissions and all other management actions retain
their existing checks. The permission catalogue and stored grants are unchanged;
an old Partner create grant no longer authorizes this action.

The modal accepts name, mobile, optional email, initial password and confirmation.
It reuses the password-strength checklist and provides show/hide icons. Temporary
passwords use browser cryptographic randomness and require a first-login change.
The existing authentication guard and change-password page are reused. Partner API
dependencies also block temporary-password accounts until the change succeeds;
existing accounts with `must_change_password=False` keep their previous behavior.

Creation stores only a bcrypt hash and never marks the mobile verified. Identity,
Partner profile and audit record commit together with up to three attempts on
MongoDB transient transaction errors. Any occupied mobile, including a formatted
legacy or deleted identity, fails without modifying that identity. Stable mobile
uniqueness makes repeated creation safe: a retry returns conflict rather than
creating a second account or resetting a password. No new indexes are required.
The audit entry uses the shared `AuditLog` model directly so it can join the same
session; the existing writer does not accept a session argument.

No new signup OTP can be requested for a Partner through `/auth/send-otp`, by an
Owner or Employee. Customer signup, existing Partner password login, and
rate-limited forgot-password recovery remain on the existing Auth services.

## Operational prerequisites and scope limits

Account creation requires a MongoDB replica set with transactions. It deliberately
fails rather than making partial writes on a standalone server. The pre-existing
local Mongo service is standalone; validation starts its own isolated replica-set
process instead of changing that service. No migration, backfill or index change
is required. Business-code gaps after failed transactions are expected and safe.

This change implements the authorized account-creation replacement. It retains
the existing `pending_approval` Partner state and existing approval/referral gate.
It does not implement the broader versioned KYC, referral link, assignment or
commission enhancements from the original specification and makes no claim that
the complete Partner Portal enhancement is finished. Owner approval is the current
gate; it must not be described as government identity verification or completed
document KYC. No production deployment or production service restart was performed.

## Validation

All backend runs use the repository source explicitly through `PYTHONPATH`,
`DEBUG=false`, and `pytest -c backend/pyproject.toml`. External identity/financial
services were not contacted. OTP recovery tests use the existing mock database and
fake Redis, with no configured delivery provider. Frontend commands use the
already-cached Node 22 executable at
`frontend/node_modules/.cache/voice-node22/node.exe`; the host default Node cannot
start the installed Vitest. No dependencies were installed or upgraded.

- Initial affected API run: **46 passed**, 1 warning.
- Broader backend regression run: **196 passed**, 1 warning, covering Partner
  management/commission snapshots, Auth, Employee action permissions, permission
  flow regressions, Leads and Customers. These include the initial 46 tests; the
  counts are not additive.
- Additional existing-account, direct-service authorization and retired-payload
  checks: **3 passed**, 23 deselected, 1 warning.
- Final real Mongo/Chromium run: **4 passed**, 7 warnings. Includes a concurrent
  duplicate race, profile/audit-failure rollback, and browser journeys at **390,
  768 and 1366 pixels** using normal logins and SPA navigation. Test-owned API,
  Vite and replica-set processes are stopped after validation. The pre-existing
  local Mongo service is left unchanged. Hard-reload session behavior is outside
  these browser assertions; the harness uses in-app navigation.
- Final Partner UI tests: **5 passed**, no failures.
- Full frontend run: **572 passed, 2 timed out** (574 tests, 107 files). The two
  timeouts were in unchanged NativeConnectionsPanel and AddInsuranceLeadModal
  tests. Rerunning both files serially with the default test timeout produced
  **12 passed**. This is not represented as a fresh all-green full-suite run.
- TypeScript `tsc -b --noEmit`: passed.
- Final Vite production build: passed, **545 modules**. Third-party Zod annotation
  warnings and the large-bundle advisory remain; no dependency changes were made.
- ESLint for the three affected frontend source/test files: passed.
- Strict mypy with `--follow-imports=silent` for the five affected backend modules:
  **success, 5 source files**. This does not claim full-backend mypy coverage.
- Ruff for the five affected backend modules and new Mongo/browser test: passed.
  The two updated API test files retain three existing diagnostics: one naive
  datetime and two unused variables. Checking their original `HEAD` content with
  Ruff confirms the same three diagnostics; unrelated lines were left intact.
- `git diff --check`: passed. The generated TypeScript build cache was returned to
  its clean starting content so it is not included in the changes.

The new report and evidence describe this account-creation change only. Existing
Partner accounts, mobile uniqueness, Partner view grants, lifecycle/commission
actions and Customer invitation/recovery paths remain covered by regression tests.

## Temporary-password security correction

The pre-push review found that the existing shared change-password service allowed
the current password to be submitted as the replacement, clearing the forced-change
flag without changing the credential. The authorized correction adds a
`verify_password(new_password, user.password_hash)` check after authentication of the
current password and before creating a replacement hash or writing account data.
Reuse raises `validation_error` (HTTP 422): "New password must differ from your
current password." No plaintext-to-hash equality comparison is used.

On rejection, the stored password hash, `must_change_password`, record version and
other identity fields remain unchanged; no successful password-change audit is
written. A different password uses the existing single repository update to save
its bcrypt hash and clear the flag together. The existing Partner API dependency
continues to deny portal access while the flag is true. The same check applies to
normal password changes without changing their successful replacement path.

Files changed for this correction:

- `backend/app/features/auth/service.py`: reject current-password reuse through
  the existing verifier before any password or flag write.
- `tests/api/test_auth.py`: normal-account API reuse rejection, unchanged account
  and audit state, and subsequent successful replacement.
- `tests/api/test_referral_partner_management.py`: temporary-Partner API rejection,
  unchanged hash/flag, continued portal denial, and successful replacement.
- `tests/api/test_partner_account_creation_mongo.py`: actual AuthService and
  repository checks against a disposable Mongo replica set for rejection and
  successful replacement, including password-change audit behavior; reuse the
  existing Employee-membership compatibility regression on the same replica set.
- `scripts/partner-account-creation-ui-check.mjs`: reject reuse on the forced-change
  screen at all three widths, remain on that screen, then replace successfully.
- This report: record the correction, exact scope and validation.

The existing browser evidence under `docs/screenshots/partner-account-creation/`
is regenerated by the browser run: `owner-create-390.png`, `owner-create-768.png`,
`owner-create-1366.png`, and `results.json`. It contains synthetic accounts and
masked password fields. No frontend production source, Partner creation logic,
permission, role, migration, dependency or deployment changes accompany this fix.

Correction validation results:

- Auth and Partner API suites: **50 passed**, 1 warning. Reuse rejection preserves
  account data and flag state; valid changes and the existing creation, recovery,
  commission and authorization regressions pass.
- Real Mongo/service/concurrency/rollback and three-width Chromium run: **5
  passed**, 7 warnings. The real-service regression checks the actual persisted
  bcrypt hash and flag before and after both rejection and successful replacement.
  Chromium checks same-password HTTP rejection through the existing UI before
  completing the genuinely different replacement at **390, 768 and 1366 pixels**.
- Existing secondary-Owner password-change regression: **1 passed**. Two
  Employee-membership checks initially skipped because their independent opt-in
  Mongo URI was unset; both were then executed through the owned replica fixture:
  **2 passed**, 5 deselected, 1 warning. Their successful changes preserve primary
  Customer/Partner credentials, profile data and session-role behavior.
- Applicable frontend Partner creation, login and idle-timeout suites: **12
  passed across 3 files**. No frontend production source was changed.
- Ruff for `auth/service.py` and the updated Mongo tests: passed.
- `git diff --check`: passed.
- Strict affected Auth-service mypy reports the pre-existing `no-any-return` in
  `consume_otp_verified_ticket` (current line 207). Checking the original `HEAD`
  source through mypy's in-memory API reports the same diagnostic (baseline line
  201). This unrelated typing issue was preserved; it is not a new diagnostic
  introduced by the password-reuse check.

The confirmed temporary-password defect is fixed and its regression checks pass.
Production still requires MongoDB replica-set transactions for account creation.
There was no commit, push, deployment or production service restart.
