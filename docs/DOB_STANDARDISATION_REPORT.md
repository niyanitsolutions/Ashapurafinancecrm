# Loan application DOB standardisation

Verified locally on 2 December 2026. No deployment, production connection, production service restart, migration, or customer-record update was performed.

## Before and after

Before: product DOB fields used the general slash-only text date input, without a calendar. Application review/details could show canonical ISO strings. Invalid optional entries could become empty form values, and application draft saves did not validate DOB calendar dates or future dates.

After: product DOB fields share one dedicated control accepting exactly `DD-MM-YYYY` and `DD/MM/YYYY`, displaying valid entries and calendar selections as `DD-MM-YYYY`. Invalid drafts remain visible with a field error and cannot be saved or submitted. APIs and stored application answers retain `YYYY-MM-DD` strings. General-purpose date inputs retain their existing behavior.

## Inventory and scope

The inventory was established before implementation from the product seed catalog, all frontend DOB references, shared renderers/validators, customer routes/services/models/mappers, submitted-answer correction path, customer identity schemas/storage, and related lead/bulk-import/loan-case paths. No additional mobile DOB application form was found.

| Seeded loan-category product | Existing product DOB field | Result |
| --- | --- | --- |
| Personal Loan | Required `date_of_birth` | Updated through shared renderer |
| Business Loan | Required `date_of_birth` | Updated through shared renderer |
| Property Loan | None | Existing fields preserved; rendering/save regression checked |
| Home Loan | None | Existing fields preserved; rendering/save regression checked |
| Education Loan | None | Existing fields preserved; rendering/save regression checked |
| Machinery Loan | None | Existing fields preserved; rendering/save regression checked |
| FD Based Credit Card | None | Existing fields preserved; rendering/save regression checked |
| Used Bike Loan | None | Existing fields preserved; rendering/save regression checked |
| Used Car Loan | None | Existing fields preserved; rendering/save regression checked |

Gold, Mortgage, and Agriculture Loan are explicitly listed in the existing catalog as lacking authored form specifications. No forms or DOB fields were invented for them. Owner-authored schemas continue to use the dynamic renderer, including DOB fields in repeatable sections. DOB recognition covers DOB keys/labels, date-of-birth labels/keys, and birth-date aliases. Live production schema customisations were not queried.

Relevant UI paths: product selection/start, customer `ApplicationPage` draft wizard, review and submitted view, shared `ProductSchemaForm` / `RepeatableGroupsForm`, `DynamicFormField`, and staff `SubmittedApplicationDetails` within application details. The registration schema contains mobile/PIN fields, not product DOB. Customer profile setup/edit, shared identity correction, employee/recruitment DOB, and staff loan-case identity display are separate workflows and were inspected but not modified.

## DOB lifecycle and contracts

1. Manual text uses a strict day-first parser; canonical API dates use a separate parser. Mixed separators, missing digits, ISO text entered manually, impossible dates, and future dates are rejected. Calendar arithmetic handles century leap years without converting DOB through a timestamp.
2. Valid manual/calendar input becomes a canonical ISO date in form state. The displayed value uses hyphens. Invalid input is held as an explicitly invalid draft value, never as the previous date or an empty optional value. Frontend DOB validation blocks that state before draft API calls and submitted-answer updates.
3. The current business date uses the CRM's existing IST date helper. Existing per-field required/optional and min/max constraints remain in force. Drafts may omit required answers, as before; final submission requires them.
4. `PATCH /api/v1/applications/{id}` checks nonempty DOBs, including repeatable sections, before persistence. Existing submit validation and submitted-answer corrections use the central field validator and now reject impossible/future DOBs even without a schema validation block.
5. Application DOB remains a string within `Application.form_data`, a BSON object. Application mappers return `form_data` unchanged. No locale string is persisted and no new datetime conversion is introduced. The separate `Customer.date_of_birth` remains BSON datetime with existing date-schema conversion; it is not overwritten from application answers.
6. Application review, submitted fields, staff detail answers, and repeatable detail answers format canonical DOB as `DD-MM-YYYY`. Loading an existing date emits no change. Submitted-answer edits omit unchanged DOB from their patch. Repeated draft saving keeps the exact same stored date string.
7. Calendar cancellation/empty picker events preserve the date. Customers can deliberately clear the text field according to existing required/optional rules. Read-only application DOB text and its calendar cannot be edited.

No API representation, serializer, integration payload shape, database schema, product schema, dependency manifest, lockfile, eligibility calculation, permission, assignment, status transition, or approval workflow was changed. Existing `form_data` consumers, including lead/bulk-import-related paths, retain the canonical contract. Locale strings are accepted by the customer input UI, not introduced as a new API input contract.

## Complete file change list

| File | Reason |
| --- | --- |
| `frontend/src/shared/dob.ts` | DOB recognition, separate manual/canonical parsing, display formatting, calendar/future validation |
| `frontend/src/components/forms/DobInput.tsx` | Reusable DOB text/calendar control using the existing design system and native browser calendar |
| `frontend/src/features/customer/components/DynamicFormField.tsx` | Route DOB fields to the dedicated control; preserve required/optional and bounds; standardise label |
| `frontend/src/components/forms/ProductSchemaForm.tsx` | Pass existing read-only mode to DOB controls; other controls retain existing behavior |
| `frontend/src/components/forms/fieldValidation.ts` | DOB-only validation and draft checks, including repeatable sections |
| `frontend/src/features/customer/pages/ApplicationPage.tsx` | Block invalid DOB before all draft persistence calls; format review DOB |
| `frontend/src/features/customer/components/SubmittedApplicationDetails.tsx` | Format DOB detail/history values and validate nested DOB edits |
| `backend/app/features/customer/dob.py` | Canonical date-only DOB recognition/calendar/future checks |
| `backend/app/features/customer/field_validation.py` | Enforce DOB checks centrally for submission and submitted-answer correction |
| `backend/app/features/customer/service.py` | Validate nonempty draft DOBs before writing; retain incomplete-draft rules |
| `frontend/src/components/forms/DobInput.test.tsx` | Input matrix, calendar, optional/required, leap years, aliases, nested validation, read-only regression |
| `frontend/src/features/customer/components/SubmittedApplicationDetails.test.tsx` | Updated DOB selector; detail formatting, unchanged patch, invalid optional and corrected DOB coverage |
| `tests/api/test_application_dob.py` | All nine catalog schema save/reload checks; validation matrix; Personal/Business API submission and nested DOB persistence |
| `scripts/dob-ui-check.mjs` | Reproducible local Chromium checks against real renderer and synthetic catalog data; blocks nonlocal requests |
| `docs/screenshots/dob-standardisation/results.json` | 81 product/viewport/timezone results and safety/coverage limits |
| `docs/screenshots/dob-standardisation/0-390.png`, `0-768.png`, `0-1366.png` | Personal Loan responsive evidence |
| `docs/screenshots/dob-standardisation/1-390.png`, `1-768.png`, `1-1366.png` | Business Loan responsive evidence |
| `docs/DOB_STANDARDISATION_REPORT.md` | Inventory, implementation, verification, and limitations |

The existing general `DateInput.tsx`, `dateInput.ts`, and date formatting helpers were not changed. Shared renderer consumers include customer applications, staff application corrections, referral partner lead entry, insurance schema forms, repeatable groups, and schema editor previews. Their DOB fields receive the same control; non-DOB parsing, formatting, and validation branches remain unchanged. Existing comments also describe staff lead use, but the current direct frontend call sites do not include a separate staff lead product renderer.

## Verification

| Check | Result |
| --- | --- |
| Frontend: all `src/components/forms` tests, `shared/dateInput.test.ts`, submitted application details, staff application details | **41 passed**, 7 files |
| Backend: application DOB, field-validation unit tests, customer APIs, product schema engine, submitted application corrections | **69 passed, 13 skipped** |
| Backend product schema governance regression | **11 passed** |
| Focused DOB API tests after adding nested persistence checks | **13 passed**; included in the 69 above, not additional tests |
| Chromium: 9 products × 3 widths × 3 timezones | **81 passed** |
| TypeScript `tsc -b --noEmit` | **Passed** |
| Frontend ESLint | **Passed**, 0 errors; 8 existing Fast Refresh warnings |
| Ruff on all changed Python files | **Passed** |
| Production frontend: TypeScript check and Vite production build | **Passed**; existing Zod annotation and >500 kB chunk warnings |
| `git diff --check` | **Passed** |

Frontend input tests cover both manual separators, exact normalisation, empty optional/required values, mixed/invalid separators, incomplete digits, ISO manual input rejection, impossible dates, leap years including 1900/2000, future manual/calendar values, canonical reload, calendar cancellation, and read-only controls. Detail tests verify unchanged DOB omission and canonical corrected payloads. Backend tests verify invalid payload rejection before writes, canonical DB strings and responses, successful Personal/Business submissions, repeated saves, nested/co-applicant DOB checks, and unchanged historical answers. Existing generic date tests and schema/field regressions passed.

Browser evidence uses widths 390, 768, and 1366, with touch emulation at mobile/tablet sizes, in Asia/Kolkata, America/Los_Angeles, and Pacific/Kiritimati. It checks every seeded product, canonical initial DOB, both manual formats, invalid-format save blocking, calendar date assignment/cancellation, saved payload date, and horizontal overflow. Mobile screenshot was also visually inspected.

Test execution used an isolated Node 22 runtime because the default Node 18 cannot load the installed Vitest. No project dependencies or package versions were changed. Backend commands set `DEBUG=false` only in the test process and explicitly use `-c backend/pyproject.toml` to select the repository's async test configuration. Existing environment files were preserved. Tests used in-memory MongoDB/fake Redis and local synthetic UI fixtures; no production services were contacted.

## Remaining limitations and safety

- The 13 skipped tests require `AFS_PIN_TEST_MONGO_URI` pointing to a disposable loopback replica set. Real MongoDB transaction/rollback guarantees were not reverified; no production database was substituted.
- Native OS calendar popup appearance, physical-device touch interaction, Safari, and Firefox require manual/device verification. Chromium checks exercise the real picker input, activation, selection event, and cancellation; screenshots do not capture native OS popup rendering.
- Custom production schemas were not fetched. Central handling covers their recognised DOB fields, but only the repository's nine authored loan-category schemas were enumerated and rendered locally.
- Full financial/approval workflows and eligibility calculations were not exhaustively rerun for every product. Their source was untouched; relevant customer/schema regressions passed. Products without DOB received rendering/save regression coverage, not newly introduced DOB fields.
- Separate customer identity/profile DOB and employee/recruitment date controls retain their previous formatting. Existing general form read-only handling for non-DOB controls was left unchanged. These are outside product-application DOB scope.
- No existing customer record was read from or written to production. There is no migration/backfill. Canonical dates remain intact by construction and local repeated-save tests. The initial working tree was clean; unrelated source/configuration was not changed.
- Changes remain local and uncommitted. Nothing was pushed or deployed.
