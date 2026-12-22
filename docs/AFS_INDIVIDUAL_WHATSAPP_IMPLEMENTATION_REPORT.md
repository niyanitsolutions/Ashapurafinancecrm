# Individual WhatsApp actions — Leads and Daily Update

Implemented locally on 22 December 2026. No commit, push, deployment, production database access or production data changes.

## Inspection and exact section coverage

The ten requested sections share four existing row renderers. All already receive the customer contact, so no backend API changes or extra customer lookups are needed. Backend transfer-view inspection confirmed that `daily.customer_number` is assembled from the permitted customer/source record and becomes null when the viewer is not allowed to see it. The new action respects that existing masking.

| Section | Existing renderer | Contact used |
|---|---|---|
| Leads → Fresh Leads | `LeadListPage`, `fresh` | `lead.mobile` |
| Leads → My Leads | `LeadListPage`, `my` | `lead.mobile` |
| Leads → Document Collection | `DocumentCollectionPage` | Application `mobile`, falling back to the same customer group's `mobile`; group-only rows use `group.mobile` |
| Leads → Transferred | `TransferredPage` | `row.daily?.customer_number` |
| Daily Update → Daily Follow-up Data | `DailyOperationsPage`, follow-ups | `row.customer_number` |
| Daily Update → Transferred | Shared `TransferredPage`, daily mode | `row.daily?.customer_number` |
| Daily Update → Re-Eligible | Shared follow-ups, `workflow=reeligible` | `row.customer_number` |
| Daily Update → Disbursed | Shared follow-ups, `workflow=disburse` | `row.customer_number` |
| Daily Update → Top-up | Shared follow-ups, `workflow=topup` | `row.customer_number` |
| Daily Update → Rejected | Shared follow-ups, rejected view | `row.customer_number` |

No WhatsApp action was added to unrelated Leads tabs, Loan Progress Tracking, Sessions or Issues. Expanded Document Collection application rows and grouped/registration-only customer rows are covered. No employee phone, application ID or hardcoded destination is used by implementation.

## Reusable implementation

`WhatsAppAction` is one compact 32px green icon action with an accessible label and tooltip. It sits beside existing actions without removing controls or adding table columns. Existing table scrolling/wrapping rules remain unchanged. Missing, malformed, masked or ambiguous numbers consistently produce a disabled action with **Valid mobile number unavailable**.

`shared/whatsapp.ts` contains the single normalizer and navigation helper. Formatting characters are removed only from a temporary value; stored phone numbers and records are untouched. Unbalanced parentheses, letters, extensions, URL payloads and unknown/invalid numbers are rejected.

For the CRM's existing Indian convention, valid unprefixed 10-digit mobiles and numbers already prefixed with 91 normalize once. Other international numbers require an explicit leading `+` or a caller-supplied calling code. The pinned **libphonenumber-js 1.13.19** dependency supplies full validation metadata rather than hand-written country guesses. It supports valid international inputs, including the tested North American, UK, UAE and Australian examples. No unrelated dependency versions changed in the lockfile. Valid format does not prove that a number has a registered WhatsApp account; WhatsApp handles that outcome.

Links contain only `https://wa.me/` plus validated international digits, with no prefilled text. WhatsApp documents this format for phone/Web click-to-chat. No message is automatically sent, no communication record is written, and no provider credentials or messaging APIs are used. [WhatsApp click-to-chat guidance](https://faq.whatsapp.com/5913398998672934).

## Navigation, reuse and security

Every section uses the same named target, `afs-crm-whatsapp`, and a retained window handle. Explicit clicks navigate/focus that target when available. Browser popup denial or an opening exception leaves the real HTTPS anchor as a same-tab fallback. Modified clicks retain normal browser behaviour. There is no automatic navigation on render, fetch, refresh or filter changes.

Real Chrome testing showed that clearing the opener breaks subsequent cross-origin reuse. The helper therefore uses the browser's standard named-window behaviour without `noopener`, restricted to the fixed trusted `wa.me` origin and digits-only destinations. Cross-origin CRM document access remains blocked by the browser, verified in the test. No arbitrary external host, script URL or customer-provided redirect can be constructed. The fallback anchor requests no referrer. Named targets and popup restrictions are browser behaviours, not a guaranteed app session integration. [MDN window.open documentation](https://developer.mozilla.org/en-US/docs/Web/API/Window/open).

A manually opened WhatsApp Web tab cannot be reliably adopted by a CRM site. The browser test deliberately leaves such a tab untouched and verifies that the CRM-managed target is reused for successive customers instead of multiplying tabs. Browser isolation/COOP, refresh, target closure or WhatsApp's own navigation can sever the handle; the fixed target/fallback is then attempted again. Desktop/mobile application handoff is left to standard HTTPS handling and the operating system. No unsupported protocol is forced.

## Validation

All data used for testing is disposable browser/component fixture data. External WhatsApp destinations are intercepted locally; no real customer is contacted and no message is sent.

| Check | Result |
|---|---|
| Final utility/component/ten-section suite | **43 passed**, including the 100-row case and international metadata validation |
| Final full frontend suite | **147 files, 906 tests passed**, 460.68 seconds |
| Final TypeScript | Passed, exit 0 |
| Final ESLint | Passed, exit 0; eight existing fast-refresh warnings |
| Production build with phone validator | Passed |
| Chrome production-bundle tests | **20 scenarios passed** — ten sections at desktop 1440px and mobile 390px |
| Backend tests | Not required/run: no backend code or API changes |
| Git whitespace and scope review | Passed |

Coverage includes distinct contacts and missing numbers in each of the ten actual page components, expanded application contact selection, no action in unrelated Daily sections, formatting/country validation, row-data updates, blocked opening fallback, target reuse and closure. An additional 100-row component case verifies large-page contact binding.

Focused and full-suite totals overlap and should not be added together. No existing test file or assertion was changed.

Chrome checks execute the actual production components with controlled authentication/permission/API responses. They verify each section's correct links and disabled action, repeated clicks reusing the same actual browser page, navigation from customer A to B and back, a separately opened manual Web tab staying unchanged, browser-enforced cross-origin document isolation and a popup-denied same-tab fallback followed by returning to the CRM. Additional checks exercise search, empty results, pagination to another contact, refresh, tab switching and absence of document-level horizontal overflow. Desktop/mobile screenshots were inspected; existing table-contained horizontal scrolling remains available.

An intermediate full-suite run overlapped navigation implementation changes and reported one stale-module expectation mismatch; the suite is rerun on the final stable implementation. No existing tests or assertions were weakened. Expected error-path/React act/jsdom navigation warnings are distinct from final pass/fail results.

## Exact changed files

Initial Git status was clean. Only these task-related files are changed/added:

| File | Reason |
|---|---|
| `frontend/src/shared/whatsapp.ts` | New phone normalization, URL and reusable-target logic |
| `frontend/src/shared/whatsapp.test.ts` | New format, international, invalid-input and navigation tests |
| `frontend/src/components/buttons/WhatsAppAction.tsx` | New shared accessible action |
| `frontend/src/components/buttons/WhatsAppAction.test.tsx` | New click, update, invalid and fallback tests |
| `frontend/src/features/leads/pages/LeadListPage.tsx` | Fresh/My row action only |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Customer/application/grouped row actions |
| `frontend/src/features/employee_transfers/TransferredPage.tsx` | Shared Leads/Daily transfer action |
| `frontend/src/features/daily_operations/DailyOperationsPage.tsx` | Daily Follow-up, Re-Eligible, Disbursed, Top-up and Rejected row action |
| `frontend/src/features/leads/pages/WhatsAppCoverage.test.tsx` | New actual-page coverage matrix and grouped/large-page tests |
| `frontend/package.json`, `frontend/package-lock.json` | One task-specific pinned phone-validation dependency |
| `scripts/whatsapp-browser-check.mjs` | New isolated Chrome navigation/section/regression checks |
| `docs/AFS_INDIVIDUAL_WHATSAPP_IMPLEMENTATION_REPORT.md` | This consolidated report |

No backend, database schema/index, authentication, authorization, employee grants, financial/transfer business rule, customer record, environment file, login UI or unrelated module changed. Existing creation/edit/delete/transfer/history/search/filter/export code and existing test assertions remain intact.

Existing Partner link sharing, Generate Link communications and the Customer Portal relationship-manager WhatsApp link are outside the ten-section scope and were left unchanged.

## Manual verification still required

Physical Android Chrome with WhatsApp installed/uninstalled, iOS Safari with WhatsApp installed/uninstalled, and WhatsApp Desktop app association were **not tested** in this environment. The automated mobile run is a narrow Chrome viewport, not a physical-device handoff test. Live WhatsApp Web sign-in, cookies, redirects and COOP/session behaviour are also not certified by intercepted destinations. Test these on approved devices after the user's deployment/review process. There is no external configuration or WhatsApp Business API credential requirement for the click-to-chat feature.

Local logs/results are in ignored `frontend/node_modules/.cache/whatsapp-*.log` and `frontend/node_modules/.cache/whatsapp-validation/` paths. The npm installer emitted existing system-Node engine warnings; validation uses the existing cached Node 22 runtime. No commit, push or deployment was performed.
