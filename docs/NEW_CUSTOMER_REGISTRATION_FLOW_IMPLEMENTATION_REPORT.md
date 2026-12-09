# New Customer Registration Flow — Implementation Report

Date: 9 December 2026, Asia/Calcutta. Local implementation and validation only.

## Scope and starting state

The working tree was clean on `main`, commit `e9bd0a6` (`auto assign fixed`). Existing assignment-rotation and transfer work was already committed and was preserved. No `AGENTS.md` was found. Authentication/PIN services, OTP transport/policy, role/permission definitions, Employee navigation/workflows, assignment/transfer modules, Insurance, Loan Management and Daily Update source files were not modified.

## Existing flow and root cause

`RegisterPage` verified mobile ownership, then displayed a Customer Account Not Found modal with Create New Account, followed by a separate Complete Registration button. Completion called the existing registration API and existing PIN login, then navigated to `/portal`. Portal Home redirected a missing customer profile to `/portal/profile/setup`. Independently, `CustomerService.start_application` refused to start any application without a Customer profile.

The application already supported a `pending_profile` draft and profile conversion on submission, but its legacy inline fallback only rendered name/email, did not restore that draft in the application detail response, and did not make profile creation and direct application submission atomic. These were the minimal integration points reused here.

## Implemented journey

1. `/register` still asks for mobile, a four-digit PIN and confirmation, then sends the existing OTP request.
2. The existing verification endpoint still determines whether an account exists. Existing-account responses show the existing message and login link; they never invoke account completion or create an application/profile.
3. For a verified new account, the same Verify OTP action calls the existing single-use completion endpoint, performs the existing PIN login, establishes the ordinary authenticated session and navigates directly to `/portal/applications/new`. The two intermediate buttons/modal are removed.
4. The configured active product page and existing Apply Now action are reused. Merely loading/selecting the product page creates nothing. Explicit Apply Now starts the existing **draft** workflow; it does not submit, approve or advance the application.
5. Only an active, mobile-verified `mobile_pin` registration without a Customer profile may bypass the profile gate for a **loan** application. Legacy profile-pending and insurance entry behavior is preserved.
6. The existing application wizard collects product fields and supplemental profile fields. A visible configured product field with an explicit mapped key supplies that value instead of asking twice. Only Full Name is universally required for profile creation; existing product/document requirements and optional profile rules remain in force.
7. Save and continue later/autosave use the original draft API. A deterministic creation request key gives a profile-pending account one resumable draft per product across retries, refreshes and concurrent starts. Different products remain independent; existing profiled customers retain their existing request-key/multiple-application behavior.
8. Submission derives the profile from the persisted, reviewed draft, validates it with `CompleteProfileRequest`, and uses the existing customer creation and application submission services. The new profile, customer/application linkage, status, case and audit writes commit in one supported Mongo transaction. Validation/persistence failure does not report success or retain a partial profile.
9. `/portal/profile/setup` redirects a customer who already has a profile to the existing `/portal/profile` page, which loads the populated values. Returning to Portal Home or My Profile while this registration is still profile-pending directs the new customer to product selection, avoiding a mandatory setup detour or an indefinite blank profile loader.

If registration completion succeeds but automatic PIN login fails, the existing login fallback and success message remain. PIN/proof/OTP values stay in component memory and are cleared on success; none are added to browser storage. A temporary completion failure can retry its existing proof without trying to consume the OTP a second time.

## Field mapping and validation

The backend maps only explicit keys present in the stored, visible product schema; arbitrary/co-applicant fields or label guessing cannot provide identity. The frontend uses matching aliases to avoid duplicate visible inputs. Submitted schema values take precedence over supplemental values. Supplemental optional identity values are preserved securely during draft resume.

| Profile target | Recognized product keys | Supplemental input / behavior |
| --- | --- | --- |
| `full_name` | `full_name`, `full_name_as_per_pan_card`, `applicant_name_as_per_pan_card` | Required Full Name when not already collected |
| `email` | `email`, `email_address`, `personal_email_id` | Optional Email; existing EmailStr validation |
| `date_of_birth` | `date_of_birth`, `dob` | Optional date; canonical ISO API value using existing date input |
| `gender` | `gender` | Existing schema/profile representation; no new mandatory field |
| `pan_number` | `pan_number`, `pan` | Optional PAN; existing uppercase/format validation and encrypted customer storage |
| `aadhaar_number` | `aadhaar_number`, `aadhaar` | Optional Aadhaar; existing profile/product validation and encryption |
| `address.line1` | `address_line_1`, `address_line1` | Optional Address Line 1 |
| `address.line2` | `address_line_2`, `address_line2` | Optional Address Line 2 |
| `address.city` | `city` | Existing address validation when address supplied |
| `address.state` | `state` | Same |
| `address.pincode` | `pincode`, `pin_code` | Same |
| `address.country` | `country` | Optional; existing address country default retained |
| `mobile` | None accepted from application profile | Always the authenticated, verified account mobile |
| Employment/income/product details | Existing product schema fields | Unchanged dynamic fields and validators; not fabricated into Customer fields that do not exist |

An empty optional value cannot overwrite an existing authoritative profile. Existing Customer profiles are reused, not rewritten from subsequent applications. A second draft opened before the first profile was created also reuses that saved profile when later resumed/submitted.

## API and database changes

No new endpoints, database collections, indexes, migration scripts, product settings or status values are introduced.

- Existing registration start/verify/complete/PIN-login API contracts and implementations are unchanged; the frontend now composes their existing success path automatically.
- `POST /applications` accepts the narrowly qualified profile-pending loan case and still delegates to `_create_application`, preserving IDs, source, defaults, assignment and auditing. The server supplies the stable onboarding request key only for this case.
- `PATCH /applications/{id}` continues saving `form_data`/`pending_profile`. For the new integrated case, supplemental PAN/Aadhaar are encrypted using the existing encryption helper. Blank secret inputs retain the saved value.
- Application detail responses add optional `pending_profile` data for the integrated unconverted draft. Supplemental PAN/Aadhaar values are omitted; `has_pan_number`/`has_aadhaar_number` indicate secure saved values. Existing ownership/permission checks still guard access. Existing product `form_data` handling is unchanged.
- Portal dashboard responses add `application_profile_pending` (default false), allowing registration-specific recovery without changing global login or secure-link behavior.
- `POST /applications/{id}/submit` uses the existing service and profile schema, with a transaction only for the new unconverted direct-loan case. It reuses the existing session-bound repository adapter without modifying Referral Partner code. An additive `application_profile_revision` counter on that User serializes concurrent first-profile submissions; it grants no permissions and contains no personal data.

Existing Customer/Application identifiers, source tracking, relationships, required documents, profile masking, employee assignment, case construction, history and outbox/integration behavior remain on their existing service paths. Successful submission clears the temporary profile draft. No separate application insertion path was added.

The new atomic submission requires the project's transaction-capable Mongo replica set, already required by PIN registration and other existing operations. There is no unsafe partial-write fallback. No production migration/startup/deployment was run. For an authorized future rollback, leave the optional response fields and encrypted draft data intact until outstanding integrated drafts are handled; old code will require profile setup again. Do not reinterpret encrypted supplemental draft secrets as plaintext.

## Security

- Existing OTP generation, transport, expiry, cooldown, attempt limits, account detection and single-use registration proof remain unchanged. All SMS transport in validation was mocked; no real OTP was sent.
- PIN hashing/login/session code was reused without modification. No PIN, OTP or registration proof was persisted by the new frontend code.
- The start gate checks the persisted active/verified registration identity. Mobile is derived from the authenticated User, not untrusted form input.
- Existing own-application/profile and Employee permission scopes remain in force. Cross-customer reads, draft-profile changes and submission are rejected without returning the other customer's values.
- Supplemental draft PAN/Aadhaar use existing authenticated encryption. Draft responses return safe saved-value indicators; the client can resume without revealing the saved secret or having to enter it again. Customer profile identity encryption/masking is unchanged.
- Profile validation errors report field names without echoing PAN/Aadhaar input. Audits retain existing IDs/metadata, not raw sensitive profile values.
- Same-user profile creation is serialized in the transaction; the existing unique Customer user index and application creation key guard duplicates. Conflicting concurrent submission returns a retryable conflict; replay of a completed submission uses the existing idempotent path.

## Validation results

Completed regression suites:

- **103 backend tests passed** across `test_customer.py`, `test_customer_documents.py`, `test_portal_modernisation.py`, `test_customer_portal_home.py`, and `test_employee_action_permissions.py`. This covers old customers/applications, secure-link/profile paths, loan APIs, documents, Document Collection visibility, assignment and Employee authorization.
- **17 real-Mongo authentication/registration tests passed** across `test_customer_pin_registration.py` and `test_pin_mongo_integration.py`, using an owned disposable loopback replica set. Includes wrong/expired OTP, cooldown/resend, attempts, mobile ownership, proof replay, existing accounts, login, concurrent account completion and rollback.
- **Existing PIN browser test passed** at 1440 and 390 pixels: registration, direct product navigation, existing PIN login, forgot-PIN, old-PIN rejection, new-PIN login, staff password-tab preservation, no horizontal overflow or browser errors. Its old mandatory-profile assertions were updated to the required product-selection destination; no authentication checks were removed.
- Final customer/PIN frontend regression run: **98 tests passed across 16 files**, including the new registration and inline-profile tests.
- Focused integrated backend API/security/rollback: **7 tests passed** (including the corrected cross-customer denial assertion). **Isolated responsive browser: 1 passed, 7 deselected**, completing all required journeys at **390, 768 and 1366 pixels** with exactly three profiles and six submitted applications.
- Completed totals: **127 backend API/security/regression tests**, **98 frontend tests**, and **two browser test suites** passed (new integrated journey plus existing PIN/login/reset journey). Repeated exploratory runs are not double-counted. Final clean checks have no unresolved test failure; no selected validation test was skipped.
- TypeScript validation and production Vite build passed. The build reports dependency annotation and large-bundle advisories, with no build failure. Scoped ESLint and Ruff passed without errors/warnings on changed files. Git whitespace checks passed.

The focused tests cover verified new PIN accounts, one draft across concurrent starts, mapped/full supplemental profile persistence, safe secret resume, generated IDs, correct mobile/customer/application linkage, one normal workflow case, duplicate submission, concurrent submission, additional applications without profile overwrite, an older pending draft reusing the newly created profile, rollback after injected submission audit failure, missing required fields, unauthenticated access, cross-customer access and unverified profile-gate denial.

The full browser harness uses real local registration/application/profile/assignment endpoints and a disposable replica DB. It runs 390/768/1366-pixel journeys: OTP → products → draft save/resume → submission → populated profile → second loan → existing-account detection/login → assigned Employee view. It waits out the real resend cooldown instead of weakening OTP behavior. The database assertions require exactly three Customer profiles and six submitted applications.

Earlier test iterations are not counted as final passes: fixture setup initially omitted a workflow seed; browser selectors initially used an exact required-field label and the wrong date display format; a same-mobile browser retry hit the preserved cooldown and a combined run hit the preserved request throttle; the completed first responsive run then hit Windows console Unicode encoding while printing results. These harness issues were corrected, including measuring the resend wait after the challenge response and running the full responsive journey in isolation. The cross-customer test was aligned with the existing 403 denial contract. No production auth/validation rule was changed to accommodate tests.

Opt-in browser and Mongo fixtures are enabled explicitly during validation. Output screenshots/cache/build artifacts are local and excluded from the changed-file manifest. Existing pytest/anyio/mongomock/dependency warnings are reported in test output; no unrelated test has been deleted, weakened or disabled.

Representative commands use `PYTHONPATH=backend;tests/api`, `DEBUG=false`, `AFS_PARTNER_MONGO_CHECK=1`:

```text
# With AFS_NEW_REGISTRATION_BROWSER_CHECK=1 and local preview on 18792:
backend/.venv/Scripts/python.exe -X utf8 -m pytest -c backend/pyproject.toml tests/api/test_new_customer_registration_flow.py -q -s
backend/.venv/Scripts/python.exe -m pytest -c backend/pyproject.toml tests/api/test_customer.py tests/api/test_customer_documents.py tests/api/test_portal_modernisation.py tests/api/test_customer_portal_home.py tests/api/test_employee_action_permissions.py -q
# Existing PIN suites use AFS_PIN_TEST_MONGO_URI set to the owned loopback replica fixture.
# From frontend/:
node_modules/.cache/voice-node22/node.exe node_modules/vitest/vitest.mjs run src/features/customer src/features/auth/components/PinAuthPanel.test.tsx --maxWorkers=2
node_modules/.cache/voice-node22/node.exe node_modules/typescript/bin/tsc -b --noEmit
node_modules/.cache/voice-node22/node.exe node_modules/vite/bin/vite.js build
```

## Exact changed-file manifest

| File | Change | Reason |
| --- | --- | --- |
| `backend/app/features/customer/application_onboarding.py` | New | Explicit profile mapping, supplemental draft encryption/public projection and existing-schema validation. |
| `backend/app/features/customer/service.py` | Modified | Narrow new-registration draft gate/idempotency, transactional profile/submission composition and recovery flag; canonical services reused. |
| `backend/app/features/customer/schemas.py` | Modified | Optional safe draft profile response and registration recovery flag. |
| `backend/app/features/customer/mappers.py` | Modified | Restore safe supplemental draft values in the existing detail DTO. |
| `frontend/src/features/customer/api.ts` | Modified | Type the two additive response fields. |
| `frontend/src/features/customer/applicationProfile.tsx` | New | Existing-style supplemental inputs only for details not already collected by the product schema. |
| `frontend/src/features/customer/applicationProfile.test.tsx` | New | Field reuse, optional fields, saved secret indicators and hidden-field fallback tests. |
| `frontend/src/features/customer/pages/RegisterPage.tsx` | Modified | Automatically complete verified new registration/login and navigate to products; remove intermediate actions. |
| `frontend/src/features/customer/pages/RegisterPage.test.tsx` | Modified | Assert direct continuation, unchanged account detection, proof retry and existing registration validations. |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Modified | Restore pending profile, render integrated fields, submit persisted profile and reuse an existing profile for older drafts. |
| `frontend/src/features/customer/pages/CompleteProfilePage.tsx` | Modified | Existing profile setup URL redirects to populated My Profile after submission. |
| `frontend/src/features/customer/pages/PortalHomePage.tsx` | Modified | Registration-specific recovery to product selection; retain legacy setup behavior. |
| `frontend/src/features/customer/pages/ProfilePage.tsx` | Modified | New profile-pending registrant recovers to products instead of an indefinite loader. |
| `scripts/customer-pin-ui-check.mjs` | Modified | Update obsolete intermediate-step/destination assertions and allow an explicit local preview origin; retain existing login/reset checks. |
| `scripts/new-customer-registration-ui-check.mjs` | New | Real local API browser journey at three screen widths, including profile, another loan and Employee view. |
| `tests/api/test_new_customer_registration_flow.py` | New | Replica-set integration, concurrency, rollback, security/mapping and browser harness using existing fixtures. |
| `docs/NEW_CUSTOMER_REGISTRATION_FLOW_IMPLEMENTATION_REPORT.md` | New | Requested flow, scope, mapping, persistence/security and verified validation report. |

## Boundaries and operational notes

No UI redesign, new product list, product/schema configuration change, extra profile master or submitted-application insertion path was added. Supplemental optional fields follow existing profile rules; employment/financial details remain product-specific. Mappings are deliberately explicit rather than guessing applicant identity from arbitrary labels or co-applicants. Unknown custom profile-related keys remain ordinary product answers until explicitly mapped.

Explicit Apply Now still creates a resumable draft through the existing service. Submission remains a separate validated action, including all configured required fields/documents. Existing profiled customers can create further applications as before; the new stable first-registration draft key does not restrict them after profile creation.

Profile-pending users who reload during OTP entry still use the existing registration/session recovery protections; no new plaintext credential persistence is introduced. A successful authenticated registration persists the ordinary refresh session, and the draft is server-owned. PAN/Aadhaar already stored in product form fields retain their existing treatment; this change encrypts the newly collected supplemental draft secrets and preserves Customer identity encryption.

No commit, push, deployment, production migration, production service restart, production configuration/credential change or production data write was performed. All local helper services created for validation are stopped before handoff. Employee permissions, roles/grants/navigation and unrelated CRM module source remain unchanged.
