# Loan Partner security review — 2026-12-04

Partner Insurance Referral/Commission: NOT READY — EXCLUDED FROM LOAN-ONLY RELEASE.

Paid-commission recovery: EXCLUDED BY APPROVED POLICY. Production security
acceptance remains BLOCKED on actual environment verification.

## Local controls and regression evidence

- Account creation uses the existing backend Owner dependency. Employee creation
  and the retired invitation API are denied. Password replacement verifies the
  existing hash; same-password rejection preserves hash and forced-change flag.
- Partner self-service routes scope records to the authenticated Partner. Actual
  API access-matrix tests deny other Partners' profiles, referrals, documents,
  ledger and Owner/Employee routes. These are role/ownership checks in one CRM,
  not proof of multi-tenant isolation.
- Private KYC uses the existing encryption helper and authorized document access.
  Retention removes document data while retaining audit metadata. Renewal now
  tolerates purged document references and requires fresh submission/review.
- Referral link bearer tokens are redacted in application request logs. The
  scoped nginx link location disables access logs; the prepared backend command
  disables duplicate Uvicorn access logs. Verify all upstream/CDN/APM logging too.
  Ordinary Employee request paths retain existing logging behavior.
- Loan disbursement and commission postings share a transaction. Durable event
  keys, unique indexes and compare-and-set versions prevent duplicate financial
  mutation. Payments require Owner confirmation; adjustments cannot erase paid
  amounts. There is no automatic recovery or silent historical backfill.
- Production preflight reports fixed labels, duplicate-group counts and metadata;
  it does not print identities, secrets, connection strings or exception bodies.

The implementation report records exact final test results. Mock storage cannot
prove live IAM, expiry, key custody or public-access prevention. Source inspection
of nginx cannot prove ingress upload behavior without running that ingress.

## Dependency remediation

The clean install uses the checked-in npm lockfile. Router was updated to 7.18.7
and Zod to 4.6.7, with compatible resolver 5.2.2. No Employee schema/page source
was rewritten. These remove the vulnerable versions identified by
[router route expansion advisory](https://github.com/advisories/GHSA-2rq8-3rm6-2w8f),
[router deserialization advisory](https://github.com/advisories/GHSA-qhgm-jj2j-75wj)
and [Zod array advisory](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5).
The npm runtime audit returned zero known vulnerabilities after correction.
The installed Python environment audit also returned no known vulnerabilities.
These are time-bound dependency checks, not a penetration test or absence-of-risk
claim. Clean frontend regression/build evidence is required for the shared library
updates; any failure remains disclosed until resolved or reproduced as transient.

The broader build/test audit subsequently found 18 affected package entries
(three critical, six high, nine moderate). Runtime-only auditing had not covered
these. Vite is now pinned to 6.4.6 and Vitest to 5.1.2, with compatible transitive
security fixes in the lockfile. This includes the Windows
[cross-spawn command-injection fix](https://github.com/advisories/GHSA-ghv9-86vm-4v8m)
and [Tinypool worker-options fix](https://github.com/advisories/GHSA-85c8-ppgw-ccpr).
The complete final lockfile audit reports zero vulnerabilities. The clean install,
582 frontend tests, build and lint passed on this toolchain. Use Node 22.12 or newer
within the supported Node 22 line (local runner 22.23.3); the host's default Node
18 is unsupported and was not used for final frontend execution. Container image
vulnerability scanning and reviewed immutable base-image digests remain blocked
on an authorized image-build/scan environment.

## Deployment gates

Keep existing encryption material; validate decryption of synthetic and approved
historical samples in staging without revealing content. Use a separate JWT secret,
production OTP, debug off, exact HTTPS origins and restricted trusted proxies.
Do not use wildcard CORS, embedded AWS keys, public database/cache ports or a Vite
development server in production.

Prepared S3/IAM artifacts require actual target review: all public-access blocks,
owner-enforced ownership, encryption, versioning, TLS-only policy and prefix-scoped
runtime object permissions. Add to existing CRM permissions rather than replacing
them. Explicit version deletion must be tested against retention rules. Existing
Insurance Management and Employee identity/permission services must remain intact.

Confirm TLS termination, credential rotation/custody, rate-limit cache operation,
safe error responses, upload enforcement, monitoring/alert recipients and private
document audit logging on the authorized target. No live cloud security policies,
external penetration testing or production access review passed during local work.

## Shared-source scope and regression map

The current diff contains no changes to Employee permission definitions/IDs,
access-control services, role mappings, seed grants, Employee models/management
pages or Employee navigation sources. Shared files below do change, so this is
not a claim that no file rendered to staff was touched. Existing assignment and
permission checks remain authoritative; the new review hold applies only to
unreleased Partner-origin applications.

| Shared change | Required Partner effect | Ordinary behavior / regression evidence |
|---|---|---|
| Customer model/repository | Optional attribution and pre-release hold | Missing/null attribution matches existing lists; Customer suite and `test_employee_assignment_precedes_partner_hold_and_ordinary_access_is_preserved` passed. |
| Customer service | Canonical attributed creation/submission and read-only resume | `test_ordinary_customer_creation_needs_no_partner_session_or_fences` and `test_existing_partner_resume_needs_no_new_fence_and_attributed_creation_is_bound` passed; ordinary creation has no new transaction requirement. |
| Loan service | Review gate and transactional actual-disbursement ledger | Existing loan regression suites passed; `test_actual_disbursement_override_partial_payment_and_retry` and real financial rollback/retry test passed. Ordinary cases retain existing disbursement branch. |
| Workflow engine/model | Attributed-case transactions, safe notifications and tranche events | Default-empty events and attribution guard preserve ordinary transition branch; existing workflow and loan tests passed. No insurance transition logic changed. |
| Bin registry/service | Prevent deletion of Partner history and compose Partner deletion transaction | Other resource keys retain their guards/paths; existing Bin suite and `test_cross_partner_isolation_owner_correction_and_history_guard` passed. |
| Document Collection backend/frontend | Hold new Partner referrals until release; show Partner source after release | Existing assignment scoping and source-name fallback retained; lifecycle suite, `DocumentCollectionPage.test.tsx` and referral release tests passed. This is a conditional shared-page display change, not a new Employee permission. |
| Auth ChangePasswordPage | Optional Partner back destination | Default remains `/profile`; existing auth API tests passed. No dedicated new UI test of the default back destination was added; Partner browser coverage is reported separately. |
| Recruitment SignaturePad | Restrict Partner KYC signature methods | Recruitment default remains draw/type/upload; existing `SignaturePad.test.tsx` and recruitment tests passed in the complete clean suite. |
| DashboardPage | Render Partner metrics for Owner only | Explicit Owner branch leaves Employee rendering unchanged by inspection; full frontend suite passed. No dedicated new Employee-dashboard DOM assertion was added. |
| Router/notification destination | Partner/Owner pages and Partner alert destination | Existing staff guards/fallback remain in diff; route/notification regressions passed. Employee browser matrix is reported separately, not inferred from source. |
| Logging/nginx | Token protection and scoped Partner upload allowance | Actual log regression verifies normal Employee path retained; nginx test is structural only. Running ingress/upload behavior remains blocked on Docker/target access. |
| Reminders/main/worker registration | Partner route/entity/task registration and event-based loan processing | Existing schedules retained except the deliberate retirement of automatic historical loan scanning. Existing insurance-only behavior remains; no pagination experiment included. Worker execution on actual cache remains blocked. |
| Shared Router/Zod/resolver packages | Remove vulnerable dependency versions | Full clean locked frontend suite, TypeScript, build and lint passed. No Employee schema/page source changed. Target browser evidence remains separate. |

Legacy Partner tests changed only setup for three historical lead fixtures and
the required KYC activation setup. The existing history/edit/status/commission
assertions remain in the diff. `test_retired_immediate_lead_creation_is_disabled_even_after_kyc`
adds explicit rejection coverage and passed, alongside all 26 legacy Partner tests.
The original Owner creation flow remains in place; account/password, Employee
denial and concurrent identity-creation tests passed against real disposable MongoDB.
Production historical-data preservation still requires a production-shaped staging
snapshot and reconciliation; local tests do not inspect production records.
