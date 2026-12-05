# Partner Portal implementation audit and execution report

## Loan-only release preparation additions — 2026-12-04

Current release decision: **BLOCKED for production**. Local-only preparation does
not authorize staging or production writes, commit, push, deployment or restart.

Partner Insurance Referral/Commission: NOT READY — EXCLUDED FROM LOAN-ONLY RELEASE.

Paid-commission recovery: EXCLUDED BY APPROVED POLICY; confirmed-payment floors
remain enforced. Earlier insurance acceptance statements in this historical report
are superseded by the loan-only scope and the current readiness matrix.

### Additional files and reasons

| File | Reason and affected behavior |
|---|---|
| `backend/.env.example` | Mark development-only use and correct the existing timezone setting name; no role changes. |
| `backend/app/features/referral_partner_management/kyc.py` | Permit fresh document upload after retention removed old document IDs; retain fresh review. |
| `backend/app/middleware/logging.py` | Redact Partner bearer-link token paths; ordinary request paths retain existing logging. |
| `docker/nginx/nginx.conf` | Scoped 11 MiB Partner upload allowance and link access-log protection; other API limits/routes unchanged. |
| `frontend/package.json`, `frontend/package-lock.json` | Remove vulnerable Router/Zod versions, align the resolver and security-fix Vite/Vitest/transitive build dependencies; clean frontend regression required. |
| `.dockerignore` | Exclude local secrets, caches, databases/backups and working dependencies from container build context. |
| `deployment/partner-release/backend.env.example` | Required production/staging secret and endpoint schema; intentionally unusable placeholders. |
| `deployment/partner-release/frontend.env.example` | Same-origin production API path without secret values. |
| `deployment/partner-release/Dockerfile.web` | Locked clean install and static frontend image preparation. |
| `deployment/partner-release/compose.staging.yml` | Explicit isolated target configuration, health checks, bounded logs and private ports; not run. |
| `deployment/partner-release/partner-storage.yaml` | Proposed private encrypted/versioned S3 resources, TLS-only policy and retention protection; not applied. |
| `deployment/partner-release/partner-iam.example.json` | Proposed prefix-scoped object access added alongside existing CRM policies; not applied. |
| `scripts/partner_portal_preflight.py` | Read-only, secret-safe production configuration/topology/index/loan gate validation; insurance excluded. |
| `tests/api/test_partner_kyc.py` | Preserve original retention assertions and add full fresh upload/submission after purge. |
| `tests/api/test_partner_rollout.py` | Configuration secrecy, canonical unique indexes, metadata and loan-only exclusion checks. |
| `tests/api/test_partner_release_operations.py` | Actual disposable dump/restore/decryption/login; API isolation matrix; nginx scope/log redaction checks. |
| `tests/api/test_partner_release_templates.py` | Structural assertions for private storage/IAM, staging ports/health/logs and clean builds. |
| `tests/api/test_partner_account_creation_mongo.py`, `tests/api/test_partner_portal_browser.py` | Allow an explicitly selected clean locked frontend tree inside the workspace; existing browser assertions preserved. |
| `tests/api/test_employee_permission_browser.py` | Same clean-tree selection and lockfile-sensitive build freshness; existing grants and browser assertions preserved. |
| `docs/PARTNER_PORTAL_IMPLEMENTATION_REPORT.md` | Current evidence, scope and file inventory; earlier results remain explicitly historical. |
| `docs/PARTNER_PORTAL_RELEASE_RUNBOOK.md` | Loan-only target validation, deployment prerequisites and preservation/rollback procedure. |
| `docs/PARTNER_PORTAL_PRODUCTION_READINESS.md` | Current acceptance matrix and unresolved owner/infrastructure gates. |
| `docs/PARTNER_PORTAL_SECURITY_REVIEW.md` | Security evidence, dependency remediation and unverified live controls. |
| `docs/PARTNER_PORTAL_DISASTER_RECOVERY.md` | Actual synthetic restore boundary and required production-shaped rehearsal. |

### Verification limitations

The clean locked frontend build and ESLint passed. The first fresh complete
frontend run reported 581 passed and one five-second timeout in the unchanged
Insurance Management PolicyLoginUpdateModal test. This failure is recorded rather
than hidden by insurance exclusion; existing Insurance Management must remain
compatible. Follow-up results will be recorded below. The complete backend run
uses four workers and explicitly owned loopback replica infrastructure for the
Mongo opt-in suites. Browser acceptance is a separate explicit run; skipped
browser tests in the backend run are not passes.

No actual S3/IAM, TLS ingress, worker/cache deployment, external staging or
production restore was verified. Docker's daemon named pipe is unavailable.
Current production configuration fails safely on invalid secret/configuration
requirements. Valid production secrets/endpoints and the historical encryption
key must come from the owner; creating fake values would not resolve acceptance.

### Fresh final loan-release regression evidence

All results below are from the corrected loan-only source and the clean locked
frontend dependency tree, not the historical December 3 results.

| Check | Actual result | Local evidence |
|---|---|---|
| Complete backend, four workers | **2,005 passed, 19 skipped**, 2,395 warnings; 1,231.03 seconds | `loan-final-backend.xml`, `.log` |
| Complete clean frontend, final security-fixed toolchain | **582 passed, 110 files**, 207.32 seconds; Vitest 5.1.2 | `loan-secure-frontend.log` |
| TypeScript no-emit then Vite production build | Passed; Vite 6.4.6; 21.54-second bundle build | `loan-secure-build.log` |
| Clean ESLint | Exit 0; no errors, eight warnings | `loan-secure-eslint.log` |
| Complete npm advisory audit, including build/test dependencies | Exit 0; zero known vulnerabilities | `loan-secure-all-audit.json` |
| Installed Python advisory audit | Exit 0; no known vulnerabilities found | `loan-python-audit.json`, `.log` |
| Actual disposable dump/restore | Passed; 23 collections plus exact indexes; synthetic decryption and restored Partner API login/password replacement passed | `final-restore-evidence.json`; full backend XML |
| Production configuration-only check | **BLOCKED**, exit 1; sanitized runtime settings validation failure | `loan-final-production-config.log` |
| Isolated Compose syntax | Exit 0, no services started; local Docker config read warning | Recorded command output |
| Docker runtime | **BLOCKED**, missing `docker_engine` named pipe, exit 1 | Recorded command output |

Evidence files are under the ignored local
`frontend/node_modules/.cache/partner-portal-review/` directory. The clean source
copy is `frontend/node_modules/.cache/loan-release-secure-20261204/`; its source
hash inventory is `loan-secure-clean-source-sha256.json`. `npm ci --ignore-scripts --no-audit`
installed the exact lockfile there, rather than relying on the old working
node_modules tree. No development server or existing dependency directory was
replaced. The final build warns about a large frontend chunk; this is not
presented as performance acceptance. Existing jsdom canvas limitations and
expected mocked API failures appear in frontend output; they are not suppressed.

The runtime-only audit originally missed 18 build/test package advisories. Vite
6.4.6, Vitest 5.1.2 and compatible transitive patches remove those findings from
the exact final lockfile. The final clean install used Node 22.23.3 and the npm CLI
directly, avoiding the host Node 18 launcher. The final complete npm audit covers
the resulting 388-package dependency inventory and reports zero findings. These
time-bound checks do not replace image scanning or penetration testing.

The first clean frontend run had 581 passes and one unchanged insurance-modal
five-second timeout. Its focused rerun passed all four tests without source or
assertion changes; the subsequent entire clean suite passed all 582 tests.
The first browser invocation omitted explicit pytest configuration and produced
async-fixture setup errors. That invocation is retained as
`loan-browser-invocation-error.log`; the corrected invocation explicitly selects
`-c pyproject.toml`. Browser results are recorded separately after completion.

The complete backend run includes 24 auth tests; six real account/password tests;
26 legacy Partner tests; eight remediation tests; six finance tests; ten KYC tests;
four security tests; five referral tests; four release-operation tests; four
template tests; and 23 rollout tests. It also runs the existing Employee,
Customer, loan, workflow, Document Collection and Insurance Management regressions.
Insurance tests provide preservation evidence only, not release acceptance.

Nineteen backend tests were skipped: 17 opt-in browser cases, one unrelated
daily-reeligible isolated-Mongo browser case and one POSIX resource-limit test
requiring a Linux runner. Seven relevant browser cases (account, three Partner
widths, Customer PIN, Customer Portal, Employee permissions) are selected in the
separate browser run. Remaining unrelated browser skips and the Linux-only test
are unverified; the exact skip file/line/reason list is in the full backend log.
Warnings include existing pytest-asyncio fixture-scope, AnyIO, mongomock and Redis
deprecations; they remain visible.

Reproducible commands from the appropriate source directory:

```text
backend/.venv/Scripts/python.exe frontend/node_modules/.cache/partner-portal-review/run-loan-backend.py
# Wrapper owns a disposable replica, sets only local test URIs, and invokes:
python -m pytest -n 4 -q -ra --junitxml=<review-cache>/loan-final-backend.xml
# Clean frontend directory, with the Node 22 executable:
node node_modules/vitest/vitest.mjs run --maxWorkers=2
node node_modules/typescript/bin/tsc -b --noEmit
node node_modules/vite/bin/vite.js build
node node_modules/eslint/bin/eslint.js .
node "C:/Program Files/nodejs/node_modules/npm/bin/npm-cli.js" audit --package-lock-only --json --registry=https://registry.npmjs.org
# From repository root; offline and intentionally fails on current production env:
backend/.venv/Scripts/python.exe scripts/partner_portal_preflight.py --config-only --env-file backend/.env.production
# Explicit placeholder file used only for syntax; no up/build/deployment:
docker compose -f deployment/partner-release/compose.staging.yml config --quiet
```

The restore observation was 83.750 seconds during the complete concurrent suite;
archive SHA-256 `c2a5e01bead3a169b381f79939f2d66a9769708259c2c8db180c1463298d2d9e`.
This is a quiesced synthetic scoped restore, not a production RTO or PITR claim.

### Final browser harness corrections and preservation evidence

The nested clean-copy development server initially produced `No QueryClient set`
errors; that intermediate run had five browser failures and eight passes. No
application provider or authentication code was changed to conceal them. When an
explicit clean frontend root is supplied, the two Partner fixtures now require
and serve the built static bundle with Vite preview. Their default development
server behavior remains unchanged without that option. This exercises the release
artifact rather than a development optimizer running inside node_modules.

The final static Partner run passed **10 tests** in **181.74 seconds**, including
six real account/password/concurrency cases, the original Owner/Employee/Partner
account journey and KYC/referral/financial journeys at 390, 768 and 1366 pixels.
Evidence: `loan-secure-partner-browser.xml` and `.log`.

The static Customer/Employee run passed Customer PIN and the Employee permission
matrix, but failed the Customer Portal journey at staff Document Collection:
mongomock cannot execute its existing `$unionWith` aggregation. A standalone
diagnostic reproduced that limitation after passing save/resume and the six
Customer viewports. The Customer browser fixture now copies only synthetic setup
into the existing owned disposable replica fixture and creates the same Customer
and workflow indexes there. Every original browser assertion remains unchanged.
No Customer or Employee authentication implementation was modified.
Its final real-Mongo result is recorded after completion below. The intermediate
failure remains visible in `loan-secure-customer-employee-browser.xml` and the
diagnostic log; it is not counted as a successful full suite.

The final build-context guard also excludes `.aws`, `.codex` and `.agents` in
addition to environment files, working dependencies and backups. The fresh
template regression passed **4 tests** in **64.64 seconds**, with one existing
pytest/AnyIO warning (`loan-final-templates.xml` and `.log`). These final changes
are test-harness/build-context changes; backend feature source has not changed
since the complete 2,005-pass backend run.

Additional changed file: `tests/api/test_customer_portal_browser.py`, to verify the
actual existing Customer/Document Collection Mongo aggregation rather than remove
or mock away its assertions. Browser wrappers require `-c pyproject.toml`,
`AFS_PARTNER_MONGO_CHECK=1`, the relevant browser opt-in flags and the explicit
clean frontend root. They own loopback test services and never connect to configured
application/staging/production databases.

## Current acceptance scope ? supersedes historical insurance acceptance

**2026-12-04: LOAN BUSINESS ONLY. Production acceptance is BLOCKED.**

Partner Insurance Referral/Commission: NOT READY — EXCLUDED FROM LOAN-ONLY RELEASE.

Paid-commission recovery: EXCLUDED BY APPROVED POLICY. The payment floor remains
mandatory. Earlier insurance experiments, test counts and acceptance descriptions
below are historical; they do not establish current loan release acceptance.
The deferred pagination experiment is preserved in ignored local review artifacts,
not included as a release feature. Existing Insurance Management is preserved.
See [current readiness matrix](PARTNER_PORTAL_PRODUCTION_READINESS.md),
[security review](PARTNER_PORTAL_SECURITY_REVIEW.md),
[recovery preparation](PARTNER_PORTAL_DISASTER_RECOVERY.md) and
[release runbook](PARTNER_PORTAL_RELEASE_RUNBOOK.md). Final fresh evidence follows
at the end of this report. No live deployment is authorized.

## Baseline and scope

Inspection date: 2026-12-03. Working tree was clean at the start of this batch.
The committed Owner-only account creation and hash-based password-reuse rejection
are preserved. This document describes evidence, not production verification.
Employee models, routes, permissions, assignments, profile and navigation are protected.
No production deployment, historical financial backfill or automatic KYC approval is authorized.

## Architecture inspected

Cutover safety addition: retire only the automatic legacy commission cron, retain
its callable reconciliation function for explicit Owner-authorized operations,
and route future confirmed disbursements on legacy referral mappings through the
same event ledger. Resolve legacy attribution only for finance; never persist it
as a new Customer document-access grant. Active legacy percentage contracts may
be snapshotted for their existing referrals; ambiguous/missing or unapproved fixed
contracts require Owner review. Existing financial rows remain untouched.

Financial implementation plan: preserve the existing `commission_rules` and
unique-per-case `commission_entries` collections. New rules are immutable,
effective-dated versions; each new case ledger embeds immutable event postings
and append-only decisions/payments, with integer paise projections for balances.
The confirmed Partner loan disbursement operation and posting share a MongoDB
transaction. Additional confirmed tranches stay in the existing Loan Case;
there is no second disbursement ledger. Historical rows are never backfilled.
Owner-only financial routes must reject legacy settlement shortcuts for new
ledgers. Missing rules create review exceptions rather than invented earnings.
Every financial mutation uses CAS and a durable request/event key.

Sources: `docs/architecture/ARCHITECTURE.md`, `docs/database/COLLECTIONS.md`,
`docs/database/DATABASE.md`, `docs/decisions/DECISIONS.md`, `docs/PERMISSIONS.md`,
`docs/SECURITY.md`, `docs/DOCUMENT_PASSWORD_ACCESS_SECURITY.md`,
`docs/AFS_UNIFIED_ARCHITECTURE_ASSESSMENT.md`, `docs/PARTNER_ACCOUNT_CREATION_2026_12_03.md`,
Customer/Partner/Loan/Workflow/Reminders/storage/security source modules and their tests.
Some older docs describe notification scaffolds; current in-app notifications live
in `features/reminders`, while delivery adapters live in `features/communication`.

The canonical identity is `users` (unique mobile), linked by user_id to Customer,
Employee or Partner profiles. Session role contexts do not union permissions.
Partner endpoints use the existing Partner role dependency; Owner-only actions use
the existing Owner dependency. Canonical Applications use dynamic
`application_form_definitions`; submission invokes Customer conversion and existing
loan/insurance case creation. Document Collection reads canonical Applications.
Private Customer documents use S3 keys and authorized downloads; sensitive fields
use the existing authenticated encryption helpers. The event bus is in-process,
not a durable financial outbox. Mongo sessions are mandatory for new multi-record
Partner operations; no standalone write fallback is permitted.

Existing Partner collections: `referral_partners` (unique user_id), `referral_leads`
(unique lead_id), `commission_rules` (category/partner index), `commission_entries`
(unique case_id and partner/status index). Existing commission snapshots are retained.
The current worker scans terminal workflow states; it is not proof of a confirmed
financial transaction. The current loan disburse action records one case snapshot,
not an independent multi-tranche ledger. Existing payouts settle one entire entry;
partial payout and adjustment history are absent.

## Original requirements audit (before implementation)

Status vocabulary: IMPLEMENTED AND TESTED (IT), IMPLEMENTED BUT NOT FULLY TESTED
(IU), PARTIALLY IMPLEMENTED (P), NOT IMPLEMENTED (N), BLOCKED BY DEPENDENCY (B),
REQUIRES EXTERNAL CONFIGURATION (E). Columns separately identify backend (BE),
frontend (FE), and database (DB); no screen alone establishes completeness.

| Requirement | Existing implementation and paths | BE/FE/DB | Evidence / remaining work |
|---|---|---|---|
| 4 account creation | referral_partner_management/{router,service,schemas}.py; ReferralPartnerListPage.tsx | IT/IT/IT | Prior 50 Auth/Partner API and 5 real Mongo/browser tests; preserve Owner-only creation |
| 4 password security | auth/service.py; ForceChangePasswordPage.tsx | IT/IT/IT | Same-password rejection, unchanged flag/hash, genuinely different replacement tested |
| 4 recovery/logout | existing Auth endpoints and forms | IT/IT/IT | Existing recovery regression; reuse providers and rate limits |
| 4 initial KYC state | approval_status=pending_approval | P/P/P | Add separate KYC status; do not equate account activation with KYC |
| 5 role routing/isolation | RequireReferralPartner; HomeRedirect; PartnerDep | IT/IT/IT | Existing role tests; preserve Employee-role sessions and existing grants |
| 5 nine navigation entries | ReferralPartnerPortalLayout.tsx has Dashboard/My Leads/Commissions | P/P/N | Add KYC, referrals, links, applicable rules, payouts, security |
| 6 personal/bank KYC | no Partner KYC model or endpoints | N/N/N | Reuse encryption and profile identity; mask banking data |
| 6 Aadhaar/PAN documents | Customer documents exist; Partner access intentionally denied | N/N/N | Partner-owned encrypted files, actual file validation, audited access; no government-verification claim |
| 6 residence conditionals | Product form condition engine exists | N/N/N | Own/rented proof and PDF/image document conditions |
| 6 photograph/signature | recruitment SignaturePad exists; not Partner-authorized | N/N/N | Partner-scoped upload/draw and private storage |
| 6 agreements/consent | no versioned Partner agreement acceptance | N/N/N | Immutable version references and acceptance timestamps |
| 7 KYC builder | customer product builder exists, different domain | N/N/N | Isolated versioned KYC configuration with protected fields |
| 8 review/re-upload/history | only overall Partner approval flag exists | N/N/N | Document-level reasons, append history and full-review approval gate |
| 9 settings/modes/products | no Partner mode or product restrictions | N/N/N | Owner-only prospective settings, snapshot mode on referral |
| 10 manual referrals | add_lead directly creates Lead and mapping | P/P/P | Canonical Application draft, dynamic form, explicit Partner review before AFS |
| 11 secure customer links | Customer SecureLink is Lead-bound | N/N/N | Product/Partner-bound tokens, expiry/revocation/use fencing, canonical login |
| 12 attribution/intake | referral_leads links Partner to Lead | P/P/P | Stable Application attribution, duplicate/concurrency checks, lock and audited corrections |
| 13 commission rule UX | CommissionRulesPage; existing CommissionRule | P/P/P | Product/effective-period versions, conflict checks and Partner-visible rates |
| 14 calculation trigger | worker/referral_partner.py scans terminal statuses | P/N/P | Confirmed event reference and transaction integration; no arbitrary status trigger |
| 14 partial disbursements | unique commission_entries.case_id | B/N/B | Retain index and use append-only event postings within the existing case ledger, or approve index migration |
| 14 missing rules | method silently returns None | N/N/N | Persist an Owner-visible exception; no unrelated rate fallback |
| 14 reversal/adjustment | no Partner adjustment records | N/N/N | Owner-authorized append-only adjustments tied to real financial corrections |
| 15 approval/payout | approve/settle endpoints and ledger page | P/P/P | Atomic outstanding checks, partial payout records/idempotency, statements |
| 16 Partner metrics | dashboard loops mappings and computes external status | P/P/P | Scoped aggregation, referral/document/event/payout metrics without N+1 |
| 17 Owner reports | generic Dashboard/Reporting infrastructure exists | P/N/P | Partner metrics/filters/exports from persisted financial data |
| 18 notifications | reminders Notification and communication adapters exist | P/P/P | Partner lifecycle/financial events, durable transaction-local notification writes |
| 19 suspension/lifecycle | deactivate and approve exist | P/P/P | Separate KYC and account state, block writes/links, preserve history |
| 20 transactions/idempotency | account creation uses session transaction | P/P/P | Apply to KYC/referrals/finance, stable keys and justified indexes |
| 21 security/privacy | existing bcrypt/Fernet/S3/role checks | P/P/P | Partner-specific private access, file limits/signatures, masking, retention, consent |
| 21 bank/government verification | no approved Partner verification provider | E/E/E | Upload/reviewer approval must never claim bank ownership or statutory authentication |
| 21 legal/privacy approval | no attached retention/contract legal approval | E/E/E | Owner-approved terms/retention and staging review required before live collection |
| 22 UI | existing orange/white tables, modals and portals | P/P/P | Reuse; responsive and accessible states, no placeholder controls |
| 23 tests | account/legacy referral/commission tests exist | P/P/P | Add full KYC/referral/link/financial and role-isolation journeys |
| 24 performance | pagination exists; dashboard N+1 and worker cap 1000 | P/P/P | Bounded pagination/aggregation and idempotent retries |
| 25 integration batch | only account workflow complete | P/P/P | Finish and validate all integration before completion claim |
| 26 migration/rollback | no Partner KYC migration | N/N/N | Missing KYC remains pending review; no fabricated consent or commission backfill |
| 27 documentation | account report exists | P/P/P | This consolidated report tracks remaining implementation and evidence |
| 28-29 acceptance | many required workflows absent | P/P/P | Whole enhancement is not yet complete |

The earlier test counts are historical session evidence, not tests rerun in this
batch. Full frontend historical evidence was 572 passes and two timeouts, with
both affected files subsequently passing serially; do not call that a single
all-green full suite.

## Implementation plan and change control

1. Add isolated Partner KYC configuration/submission/document/review services.
   New collections are justified by immutable form versions, document versions and
   consent records that existing Partner profiles cannot represent. Reuse the
   existing encryption, storage, audit model and in-app notifications.
2. Extend existing Partner profile/settings and referral mapping models, preserving
   stable IDs. Store canonical Customer/Application records only; integrate
   narrow Partner-attribution hooks into Customer submission and Document Collection.
3. Extend the existing rule/calculation/payout service. Preserve legacy financial
   snapshots and unique indexes. New partial events require event-level immutable
   postings within the existing case ledger, with conditional append/idempotency.
   No second commission engine or disbursement-status polling for new referrals.
4. Add Partner workspace and Owner KYC/settings screens in the existing feature
   folder. Reuse existing portal authentication, tables, form inputs and modals.
5. Add real replica-set, mocked-storage/provider and browser tests. Preserve all
   Employee APIs/grants and run affected regressions. No deployment.

Files planned before editing, classified by purpose:

- Documentation: this report.
- Partner-specific implementation: existing referral_partner_management models,
  schemas, service, router, mappers, indexes; new kyc.py, kyc_schemas.py,
  portal_service.py, portal_router.py and financial.py in that feature folder.
- Partner frontend: existing api.ts, Partner portal/list/dashboard/commission pages,
  ReferralPartnersLayout.tsx; new PartnerKycPage.tsx, PartnerKycAdminPage.tsx,
  PartnerReferralsPage.tsx and PartnerSettingsPage.tsx.
- Required integration: app/main.py to register Partner routes/indexes;
  frontend/src/app/router.tsx to mount Partner pages; Customer submission/service,
  Leads Document Collection read model and Loan disburse service only where needed
  for explicit Partner attribution/financial events. No Employee authorization edit.
- Required shared dependency: existing WorkflowEngine only if optional transaction
  event deferral is required; default behavior must remain unchanged and tested.
- Tests: Partner API/Mongo/browser suites and Partner frontend component tests.
- Migration: only a justified Partner preflight/review script if required; no
  automatic historical financial entries or schema/index deletion.

Additional file scope will be explained before editing. No runtime source has
been changed at this audit checkpoint.

Execution scope addition: `worker/tasks/partner_retention.py` and one additional
cron registration are required to enforce the published KYC retention deadline.
Deletion must be retryable: deny expired downloads first, delete the exact
encrypted object version, then record a metadata tombstone and audit. No shared
Bin cleanup, Employee retention, application documents or financial history is
deleted by this worker. Privacy approval and S3 delete-version permissions remain
production prerequisites.

Data-safety integration addition: the existing centralized Bin registry needs a
Partner-only deletion/purge guard for referral or financial history. It adds no
role grant or permission mapping and changes no other Bin resource. This is
required by the explicit prohibition on deleting historical Partners. Partner
mutations also touch the existing profile inside their transaction so an Owner
suspension/settings change cannot race a new referral commit.

## Final implementation assessment

The audit above records the baseline and proposed plan, not the final runtime state. The following sections describe the resulting implementation. Production deployment is outside this task; no commit, push or deployment has been performed.

| Requirement area | Final classification | Evidence and limits |
| --- | --- | --- |
| Owner account creation; Employee denial; forced different password | Implemented and validated | Existing committed service/API security retained; account/auth regression and real Mongo/browser checks |
| KYC configurable form, protected defaults, conditional fields, preview | Implemented and validated locally | API schema constraints, protected field rules, interactive Owner editor/preview |
| Private document validation, encrypted PDF handling, signature, consent | Implemented and validated locally; requires external configuration | Provider storage mocked in tests; private AWS IAM/key custody not verified |
| KYC rejection/reupload/history/approval, separate activation | Implemented and validated locally | Immutable submission/terms history, document review and expiry gates |
| Retention and agreement notifications | Implemented locally; requires external configuration | Bounded durable workers and expiry denial; approved policy and running workers required |
| Manual canonical Customer/Application referral and mandatory review | Implemented and validated locally | Held applications cannot enter Employee intake before final release |
| Customer link registration and attribution | Implemented and validated locally | Hashed single-claim token, canonical Customer auth, immutable mode snapshot |
| Duplicates, transactional retries and data isolation | Implemented and validated locally | Real replica-set rollback/concurrency checks, narrow Partner DTO and cross-Partner tests |
| Actual-event commissions, effective versioned rules, partial disbursements | Implemented and validated locally | Integer paise, event/rule snapshot, missing-contract exception, no historical backfill |
| Partial/grouped payout confirmation, holds, adjustments | Implemented and validated locally | Owner-confirmed records, CAS/idempotency, overpay rejection and grouped rollback |
| Automatic recovery of commissions already paid after loan reversal | Partially implemented / blocked | Append-only reversal cannot reduce entitlement below confirmed paid amount. Existing CRM has no approved reversal/recovery source or policy; no automatic recovery invented |
| Dashboards, filters, exports, statements, notifications | Implemented and validated locally | Canonical counts and confirmed event amounts; historical leads reported separately |
| Employee permissions and historical preservation | Implemented and validated locally | No Employee model, permission mapping or navigation edits; shared integrations scoped to Partner-attributed work |
| Government/bank verification, malware scanning, automated money transfer | Not implemented; requires external provider/policy | No such verification or transfer is represented as successful by the portal |
| Production readiness | Requires external configuration and staging verification | Local provider mocks and replica tests do not establish production compatibility |

## Data flow, permissions and security

Authorized Owners alone create Partner identities and initial passwords. The existing password-change service verifies the candidate against the stored hash, rejects reuse before mutation, and clears `must_change_password` only with a successfully saved replacement. Partner OTP invitations and Employee creation paths stay disabled.

Account activation and KYC approval are separate. Legacy active accounts require explicit KYC review; none is silently approved. Protected Partner creation actions require current terms, unexpired approved KYC and an active account. Read-only historical access is retained within existing role rules. Owner configuration, sensitive reveal, review, attribution correction and financial mutation use backend Owner dependencies. Employee roles/grants and session context resolution remain unchanged.

Manual referrals create/reuse canonical Customer identities and Applications using existing services in a bound Mongo session. Customer submission remains held, Partner review is explicit, and final release is required before intake/case creation. Link modes are snapshotted prospectively. Attribution correction is audited and requires an explicit sharing authorization; financial postings retain their original attribution. Resolving a legacy referral mapping for finance never grants new Customer document access.

KYC content is encrypted separately from metadata; ordinary views mask account and PAN values. Downloads reauthorize Partner/Owner access, check retention and avoid public URLs. Uploads enforce byte limits, decoded type/content validation, strict consent and transient PDF passwords; normalized images remove metadata. Signature drawing/upload is limited to these two Partner methods while the shared recruitment default remains compatible. Worker deletion targets exact encrypted object versions and preserves audit tombstones. No Customer/financial history is deleted.

## Financial behavior and cutover

Confirmed Loan Case disbursement events are authoritative. The same transaction writes workflow/audit/event receipt and commission posting or a missing-rule exception. Rules are immutable effective versions with Partner overrides, validated contract types and explicit fixed-fee approval. Legacy percentage contracts can be snapshotted for future confirmed events on their existing mappings; ambiguous or unapproved fixed contracts require review. No old terminal status is treated as a new financial event.

The existing commission ledger remains unique per case and embeds immutable postings plus append-only decisions/payments. Integer paise prevents binary rounding drift. Partial and grouped payouts are Owner confirmations of external payments, not initiated bank transfers. The old settle/approve shortcuts reject new ledgers. Rule edits cannot rewrite used contracts. The automatic historical status-scanning commission cron is retired; its callable function remains available only for explicit authorized reconciliation. Existing financial rows are untouched.

## Database rollout and rollback

1. Back up the target database and private objects; rehearse on an isolated staging snapshot. Preserve encryption keys and object versions.
2. Run `scripts/partner_portal_preflight.py` from backend with the intended configuration and PYTHONPATH. It is read-only: inspect replica/mongos support, duplicates, current indexes and unreviewed historical Partners. Review conflicts before startup/index creation.
3. Keep existing unique mobile, user_id, lead_id and case_id indexes. New indexes/collections are additive. Never fabricate KYC approvals or financial backfill. Owners must approve retention/legal texts and resolve cutover exceptions.
4. Deploy only after separate authorization, with replica transactions enabled, private storage ready, and both new workers scheduled. Ensure the retired legacy cron is absent on every worker.
5. Rollback must preserve new collections/events and object keys. Stop new Partner writes/workers first and back up again. Do not blindly run an older build whose legacy commission cron or immediate-lead action could process new ledgers. Use a reviewed compatibility rollback; do not drop indexes, delete records, restore stale financial balances or resurrect retained personal content.

## External prerequisites and staging acceptance

MongoDB replica set or mongos is mandatory; standalone operation fails rather than performing partial writes. Production topology/version, write permissions and failure recovery need staging verification. Storage requires a private S3 bucket, server-side encryption, version-aware delete permissions, existing canonical upload CORS, and secure Fernet key custody/rotation planning. Real AWS policy/versioning and SMS/email delivery were not exercised; tests substitute synthetic providers.

Publish legally approved consent, agreement, retention and commission contracts. Operate retention and agreement-notification workers and monitor retry failures/exceptions. Verify expiry cleanup, sensitive reveal audit, suspension races, concurrent disbursements, grouped payout rollback and scoped downloads against staging. Owner rule/settings pickers currently fetch bounded initial lists; validate expected catalog size before broad rollout. PDF preview depends on browser support, with authorized download available.

## Validation evidence

At the full-suite checkpoint: backend **1859 passed, 93 skipped**; frontend **579 passed across 109 files**. Those runs preceded the final history/privacy, legacy-event and interactive signature refinements. Subsequent affected-suite and browser results are recorded below; these counts must not be described as a fresh complete backend run. Opt-in integration tests require explicit Mongo/browser environment flags and synthetic providers. Earlier failures included obsolete legacy test creation setup, constructor setup, grouped aggregation and browser fixture login-rate exhaustion; these were corrected without dropping historical assertions or relaxing production rate limits. The user explicitly approved migration of the three obsolete creation setups to historical fixtures.

TypeScript, production build, feature ESLint and runtime Ruff checks passed at the final verification stage. Existing Vite bundle-size/annotation and pytest deprecation warnings remain. New pytest fixture imports intentionally reuse fixture names (Ruff F811 is ignored for those test files only during the test lint command).

## Exact changed-file inventory

Generated screenshots/build metadata are restored; test logs are excluded from source. `New` identifies untracked source/doc files; every other row modifies an existing tracked file.

| File | State | Required purpose |
| --- | --- | --- |
| `backend/app/features/bin/registry.py` | Modified | Prevent Partner history deletion/purge; other resource policies unchanged. |
| `backend/app/features/bin/service.py` | Modified | Serialize Partner-only bin mutation with concurrent referral creation. |
| `backend/app/features/customer/models.py` | Modified | Optional immutable Partner attribution on canonical Applications. |
| `backend/app/features/customer/repository.py` | Modified | Exclude held Partner referrals from staff intake searches. |
| `backend/app/features/customer/service.py` | Modified | Reuse canonical validation/customer conversion in bound transactions; hold/release and duplicate fence for Partner referrals. |
| `backend/app/features/leads/document_collection.py` | Modified | Hide unreleased referrals and expose safe released referral source metadata. |
| `backend/app/features/loan_management/service.py` | Modified | Atomically record actual Partner disbursement events and commission outcomes, including future legacy events. |
| `backend/app/features/referral_partner_management/finance.py` | New | Versioned actual-event commission accounting, append-only adjustment/payment and grouped payout transactions. |
| `backend/app/features/referral_partner_management/finance_router.py` | New | Owner mutation and own-Partner financial/report/statement endpoints. |
| `backend/app/features/referral_partner_management/indexes.py` | Modified | Additive Partner indexes; preserve legacy unique indexes. |
| `backend/app/features/referral_partner_management/kyc.py` | New | Encrypted private KYC, consent, review, content validation, masking, retention and history services. |
| `backend/app/features/referral_partner_management/kyc_schemas.py` | New | Protected versioned KYC configuration and strict request validation. |
| `backend/app/features/referral_partner_management/mappers.py` | Modified | Return separate KYC state. |
| `backend/app/features/referral_partner_management/models.py` | Modified | Separate KYC/settings/activity state without changing identities. |
| `backend/app/features/referral_partner_management/portal_router.py` | New | Owner configuration/review and scoped Partner referrals/KYC/link/history APIs. |
| `backend/app/features/referral_partner_management/portal_service.py` | New | Canonical referrals, mandatory review/release, secure links, duplicate gates and audited corrections. |
| `backend/app/features/referral_partner_management/reporting.py` | New | Batched aggregate canonical referral and confirmed-event financial reports. |
| `backend/app/features/referral_partner_management/repository.py` | Modified | Exclude portal rules from legacy commission candidate selection. |
| `backend/app/features/referral_partner_management/router.py` | Modified | Mount new scoped APIs before dynamic legacy routes. |
| `backend/app/features/referral_partner_management/schemas.py` | Modified | Expose KYC state in existing Partner responses. |
| `backend/app/features/referral_partner_management/service.py` | Modified | KYC-gated activation/referral eligibility, reject retired immediate creation, preserve history and freeze used rules. |
| `backend/app/features/referral_partner_management/session_db.py` | New | Bind existing repositories to a shared Mongo session and return controlled transaction conflicts. |
| `backend/app/features/referral_partner_management/upload_limits.py` | New | Bound only Partner payloads before parsing. |
| `backend/app/features/reminders/constants.py` | Modified | Register Partner notification event type. |
| `backend/app/features/workflow_engine/engine.py` | Modified | Optional Partner transaction boundary and safe status notifications; normal transition behavior retained. |
| `backend/app/features/workflow_engine/models.py` | Modified | Add confirmed Partner disbursement events to existing Loan Case details. |
| `backend/app/main.py` | Modified | Register Partner route families and scoped upload limiter. |
| `backend/app/worker/tasks/partner_notifications.py` | New | Durable paginated agreement notification delivery. |
| `backend/app/worker/tasks/partner_retention.py` | New | Version-aware private retention cleanup and audited tombstones. |
| `backend/app/worker/tasks/referral_partner.py` | Modified | Document explicit reconciliation-only legacy scan after automatic cron retirement. |
| `backend/app/worker/worker_settings.py` | Modified | Schedule retention/agreement delivery and retire historical commission scanning. |
| `docs/PARTNER_PORTAL_IMPLEMENTATION_REPORT.md` | New | Consolidate audit, status, exact file inventory, tests, limitations and rollout. |
| `docs/REQUIREMENTS.md` | Modified | Update Partner authentication requirements without changing Customer/Employee rules. |
| `docs/SECURITY.md` | Modified | Document Partner privacy, authorization and provider prerequisites. |
| `docs/api/API.md` | Modified | Document new guarded API families. |
| `docs/architecture/ARCHITECTURE.md` | Modified | Document canonical integration and transaction boundaries. |
| `docs/database/COLLECTIONS.md` | Modified | Catalog every additive Partner collection and preserved ledger/index design. |
| `frontend/src/app/router.tsx` | Modified | Mount Owner/Partner pages and public Customer referral-link route under existing guards. |
| `frontend/src/features/auth/pages/ChangePasswordPage.tsx` | Modified | Optional Partner security return path; default existing behavior retained. |
| `frontend/src/features/dashboard/pages/DashboardPage.tsx` | Modified | Owner-only Partner metric widget. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Modified | Display released Partner referral source metadata. |
| `frontend/src/features/recruitment/components/SignaturePad.tsx` | Modified | Optional draw/upload restriction for KYC; recruitment keeps original default methods. |
| `frontend/src/features/referral_partner_management/api.ts` | Modified | Typed Partner API client for api. |
| `frontend/src/features/referral_partner_management/components/KycFormPreview.test.tsx` | New | Component regression tests for KycFormPreview. |
| `frontend/src/features/referral_partner_management/components/KycFormPreview.tsx` | New | Partner UI implementation: KycFormPreview (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/components/PartnerMetrics.tsx` | New | Partner UI implementation: PartnerMetrics (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/components/PrivateKycPreview.tsx` | New | Partner UI implementation: PrivateKycPreview (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/components/ReferralPartnerPortalLayout.tsx` | Modified | Partner UI implementation: ReferralPartnerPortalLayout (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/financeApi.ts` | New | Typed Partner API client for financeApi. |
| `frontend/src/features/referral_partner_management/kycApi.ts` | New | Typed Partner API client for kycApi. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.test.tsx` | New | Component regression tests for PartnerFinancialLedgerPage. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | New | Partner UI implementation: PartnerFinancialLedgerPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.tsx` | New | Partner UI implementation: PartnerFinancialRulesPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | New | Partner UI implementation: PartnerKycAdminPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerKycHistoryPage.tsx` | New | Partner UI implementation: PartnerKycHistoryPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.test.tsx` | New | Component regression tests for PartnerKycPage. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.tsx` | New | Partner UI implementation: PartnerKycPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | New | Partner UI implementation: PartnerLinkPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | New | Partner UI implementation: PartnerReferralsPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerReportsPage.tsx` | New | Partner UI implementation: PartnerReportsPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerSecurityPage.tsx` | New | Partner UI implementation: PartnerSecurityPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/PartnerSettingsPage.tsx` | New | Partner UI implementation: PartnerSettingsPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerDashboardPage.tsx` | Modified | Partner UI implementation: ReferralPartnerDashboardPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerLeadsPage.tsx` | Modified | Partner UI implementation: ReferralPartnerLeadsPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.tsx` | Modified | Partner UI implementation: ReferralPartnerListPage (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnersLayout.tsx` | Modified | Partner UI implementation: ReferralPartnersLayout (existing role guards and scoped APIs). |
| `frontend/src/features/referral_partner_management/portalApi.ts` | New | Typed Partner API client for portalApi. |
| `frontend/src/features/reminders/notificationDestination.ts` | Modified | Route Partner notifications to their own portal. |
| `scripts/partner-account-creation-ui-check.mjs` | Modified | Expect KYC landing after successful forced password replacement. |
| `scripts/partner-portal-ui-check.mjs` | New | Real browser KYC/signature/builder/referral/Customer/financial/suspension journeys at three widths. |
| `scripts/partner_portal_preflight.py` | New | Read-only transaction/index/history rollout inspection. |
| `tests/api/test_owner_account_management.py` | Modified | Supply required Partner initial/confirmation passwords while preserving secondary Owner assertions. |
| `tests/api/test_partner_finance.py` | New | Regression coverage for finance; uses service/API paths and opt-in real infrastructure where applicable. |
| `tests/api/test_partner_kyc.py` | New | Regression coverage for kyc; uses service/API paths and opt-in real infrastructure where applicable. |
| `tests/api/test_partner_portal_browser.py` | New | Regression coverage for portal browser; uses service/API paths and opt-in real infrastructure where applicable. |
| `tests/api/test_partner_portal_security.py` | New | Regression coverage for portal security; uses service/API paths and opt-in real infrastructure where applicable. |
| `tests/api/test_partner_referrals.py` | New | Regression coverage for referrals; uses service/API paths and opt-in real infrastructure where applicable. |
| `tests/api/test_partner_rollout.py` | New | Regression coverage for rollout; uses service/API paths and opt-in real infrastructure where applicable. |
| `tests/api/test_referral_partner_management.py` | Modified | Real KYC activation setup and user-authorized historical fixtures preserving legacy assertions. |

No dependency manifest/lockfile, Employee role/grant definition, Employee navigation, identity service or committed password security implementation is changed. Shared Customer/Workflow/Bin/Signature components are included only for the Partner integration described above.

### Final affected checks (2026-12-03)

- Auth/Employee visibility/action permissions/permission-flow and real account transaction checks: **50 passed, 1 skipped** (the opt-in account browser test is run separately with both flags enabled).
- Final Partner finance, KYC, referral, security, rollout, legacy management and Owner management checks: **65 passed**, including actual replica-set transactions.
- Complete frontend: **582 passed, 110 files** (`vitest run --maxWorkers=2`). JSDOM reports its known canvas implementation limitation; real signature drawing is exercised in Chrome.
- Latest new browser journeys: **2 passed** at 390/768; desktop initially timed out on initial login navigation, then isolated **1366 rerun passed**. All three widths therefore pass the final script, including signature drawing, form preview/publication, KYC approval/rejection, manual review, Customer link form, partial payout, statement and suspension.
- TypeScript no-emit and Vite production build: passed; feature ESLint: passed; runtime Ruff: passed. New test Ruff passes with fixture-name F811 ignored and import fixes applied. `git diff --check`: passed.

Full backend checkpoint **1859 passed/93 skipped** remains the full regression evidence; final changed paths are covered by the affected suites above. Skipped opt-in/provider checks are not described as production verification.

- Final Owner/Employee/temporary-Partner browser and replica-set account suite with both opt-in flags: **7 passed**, including responsive Owner creation, Employee denial and forced-password replacement.

## December 3 checkpoint diff and handoff (superseded by remediation below)

Exact source inventory: **79 files**, comprising **40 modified tracked files** and **39 new files**. `git diff --stat` covers tracked files only: **498 insertions, 311 deletions**; new source/doc files are separately enumerated above. Generated screenshots, build metadata and temporary logs are excluded. Validation logs/XML/screenshots are retained locally under ignored `frontend/node_modules/.cache/partner-portal-review`.

The implemented source is ready for review and a development commit/push, subject to the documented incomplete paid-recovery workflow. It must not be represented as full production acceptance or deployed until staging/provider/legal prerequisites and that scope limitation are resolved. No commit, push or deployment was performed. There are no unrelated Employee permission or role changes. Existing Partner identities, historical leads, unique indexes and stored financial rows are preserved; production preservation still requires the described staging snapshot verification.

## Audit remediation - 2026-12-04

This section supersedes the December 3 readiness recommendation. Only the three audit findings are remediated; the broader Partner implementation is preserved. No commit, push, deployment or production-service restart is authorized or performed.

### Insurance scheduling before and after

Before the Partner enhancement, the daily combined `check_commission_triggers` scanned both disbursed loans and issued insurance policies. Retiring that entire cron removed automatic insurance commission processing. Direct invocation of the old helper in legacy tests did not verify scheduling.

The worker now registers `check_insurance_commission_triggers` at the existing 03:00 worker-clock slot. It scans only `insurance / policy_issued` and reuses the unchanged legacy calculation, referral mapping, candidate-rule selection, premium base and commission ledger. Insurance policy issuance itself is unchanged: the next scheduled pass processes it, rather than a new synchronous issuance hook. The old combined helper stays unscheduled, so no historical loan-status commission backfill is restored. New loan commissions still post with actual confirmed disbursements.

Repeated scans use the existing per-case check and unique `commission_entries.case_id` index. A competing insert's DuplicateKeyError is suppressed only when the case ledger now exists; unrelated duplicate failures are re-raised. A real disposable replica-set test runs three workers concurrently and verifies one entry. The existing 1,000-case scan bound is retained; large insurance catalogs still need separate pagination/cutover review.

### Ordinary Customer transaction isolation

`CustomerService._create_application` no longer starts sessions, transactions or Partner fence writes for ordinary Customer loan requests. An existing attributed application can still be resumed through a read-only lookup. If none exists, ordinary creation follows the original code/validation/assignment/response path. Its normal request-key behavior remains unchanged.

New attributed creation must receive the existing `PartnerSessionDB` composition from the authorized Partner service; an unbound attributed call is rejected before writes. Manual creation and Customer link claims retain their original transaction, eligibility and duplicate-fence logic. Real Partner rollback/concurrent-request regression tests remain required; mocked sessions alone are not transaction evidence.

Isolation evidence is limited to the exercised boundaries: ordinary API creation with session creation prohibited, read-only resume with unchanged fences, attributed unbound rejection, manual/link transaction unavailability without partial Applications, and concurrent Partner transactions. This does not claim a new global uniqueness policy or serialize an entirely ordinary request racing the very first Partner request for the same Customer/product. No global active-application constraint or ordinary-path fence was introduced.

### Employee record-access isolation

The original Employee assignment check now runs before the Partner hold check. Existing router permission dependencies remain unchanged. Therefore an Employee without view permission is denied at the router; an Employee viewing another assignee's record receives the original assignment denial; an assigned Employee cannot see a held Partner application; and a released Partner application follows the existing permission/assignment rules. Ordinary applications have no attribution and bypass only the Partner hold condition. Search still excludes held Partner records and retains ordinary assignment scope.

The focused API test checks denied/no-grant access, assigned-held denial, cross-assignee denial, Owner and referring-Partner access, released detail/list access, ordinary detail/search results and unchanged permission/mapping collection snapshots. It seeds release metadata specifically to test downstream authorization; actual Partner review/release execution is separately covered by the existing referral suite. No Employee page or navigation change is needed.

### Employee permission comparison

No Employee permission IDs, definitions, grants, role mappings, existing assignments, permission-engine code, router permission dependencies, pages or navigation are edited by this remediation. Synthetic test setup uses the existing Owner grant APIs before capturing permission snapshots; the tested access operations leave `permissions`, `roles`, `role_permissions`, `employee_roles` and `temporary_access` unchanged. This is local regression evidence, not an inspection or alteration of production grants.

### Remediation files and purpose

| File | Change in this remediation |
| --- | --- |
| `backend/app/worker/tasks/referral_partner.py` | Add insurance-only scheduled execution with existing calculation/ledger guards and controlled competing-insert handling. |
| `backend/app/worker/worker_settings.py` | Register insurance processing without restoring the combined historical loan scan. |
| `backend/app/features/customer/service.py` | Remove ordinary Customer transaction/fence writes, require a bound session for attributed creation, and restore Employee assignment-check ordering. |
| `tests/api/test_partner_audit_remediation.py` | New focused service/API and real-Mongo tests for the three findings. No existing test assertions removed or weakened. |
| `docs/PARTNER_PORTAL_IMPLEMENTATION_REPORT.md` | Record remediation evidence, remaining gaps and qualified recommendations; correct the legacy repository inventory description. |

The pre-existing implementation inventory has 79 paths; adding the focused test makes **80 proposed paths**. Only the five files above are edited by this remediation. No frontend source, migration, dependency, identity model or permission definition changes are required.

### Paid-commission recovery remains incomplete

The financial service's confirmed-payment protection is unchanged: an adjustment cannot reduce earned commission below confirmed paid amounts. No returned-payment, recovered-money or reversal record has been fabricated. Unpaid earnings can be adjusted under the existing Owner action; paid recovery remains a separate incomplete workflow.

Required business decisions: which authoritative loan reversal/correction events trigger recovery; partial-reversal allocation to original postings and rule versions; recovery by future-earning offsets versus actual repayment/receivable; Owner authorization, Partner consent/dispute and notification policy; bank evidence and reconciliation for returned funds; accounting/tax treatment; and immutable, idempotent recovery audit/ledger design. Policy and implementation require separate approval. This remediation does not mark recovery complete.

### Infrastructure and remaining verification limits

Partner transactions still require a replica set or mongos and the preserved unique ledger/identity indexes. Ordinary creation no longer requires a session. Private storage/IAM, encryption-key custody, version-aware retention deletion, worker operation, legal retention/consent/contracts and production topology/failure recovery still require staging verification. Scheduled insurance operation requires rollout of the new worker registration. Its existing scan bound and worker-clock timezone assumption remain disclosed limitations. Synthetic S3/Redis and disposable local Mongo tests do not establish production/provider readiness.

### Fresh remediation validation

Only results executed on December 4 against the corrected source are remediation evidence. Earlier December 3 suite counts above are historical. The first focused iteration found two new fixture setup errors (missing Customer profile and nonexistent form); the fixtures were corrected while preserving the assertions. The corrected focused run passed **7 tests**, including real concurrent insurance workers. Broader results and commands follow after completion.

The final focused run, after adding the paid-payment-floor regression, passed **8 tests / 0 skipped / 0 failures** in 27.75 seconds. This additional test confirms that an attempted adjustment below paid commission returns validation error and leaves the entire ledger unchanged. It is preservation coverage, not a paid-recovery implementation.

Commands executed from `backend` (PowerShell; output redirection retains full warnings/results):

```powershell
$env:DEBUG='false'
$env:PYTHONPATH='D:\AFS crm project\backend'
$env:AFS_PARTNER_MONGO_CHECK='1'
.venv/Scripts/python.exe -m pytest -c pyproject.toml ../tests/api/test_partner_audit_remediation.py -q --tb=short -rs --junitxml=../frontend/node_modules/.cache/partner-portal-review/remediation-focused-final.xml *> ../frontend/node_modules/.cache/partner-portal-review/remediation-focused-final.log
```

Focused output: `8 passed, 7 warnings in 27.75s`. The real insurance concurrency test ran rather than skipping. Its Mongo process uses a disposable local directory and ephemeral port; no existing MongoDB service is restarted. Warnings are existing pytest-asyncio/AnyIO/mongomock deprecations.

Broader regression command (the remediation module contained seven tests when collected; the eighth is covered by the final focused run above):

```powershell
$env:AFS_PARTNER_BROWSER_CHECK='1'
.venv/Scripts/python.exe -m pytest -c pyproject.toml ../tests/api/test_partner_audit_remediation.py ../tests/api/test_referral_partner_management.py ../tests/api/test_partner_finance.py ../tests/api/test_partner_referrals.py ../tests/api/test_partner_portal_security.py ../tests/api/test_partner_kyc.py ../tests/api/test_partner_account_creation_mongo.py ../tests/api/test_owner_account_management.py ../tests/api/test_customer.py ../tests/api/test_customer_pin_registration.py ../tests/api/test_customer_portal_redesign.py ../tests/api/test_customer_portal_home.py ../tests/api/test_customer_documents.py ../tests/api/test_document_collection_lifecycle.py ../tests/api/test_workflow.py ../tests/api/test_loan_management_redesign.py ../tests/api/test_loan_management_visibility.py ../tests/api/test_insurance_policy_leads.py ../tests/api/test_insurance_policy_leads_enhancements.py ../tests/api/test_insurance_manual_lead.py ../tests/api/test_insurance_employee_visibility.py ../tests/api/test_insurance_coordinated_changes.py ../tests/api/test_insurance_analytics.py ../tests/api/test_insurance_transition_definition_lookup.py ../tests/api/test_insurance_re_eligibility_automation.py ../tests/api/test_insurance_schema_categories.py ../tests/api/test_employee_action_permissions.py ../tests/api/test_permission_flow_regressions.py ../tests/api/test_auth.py -q --tb=short -rs --junitxml=../frontend/node_modules/.cache/partner-portal-review/remediation-regression.xml *> ../frontend/node_modules/.cache/partner-portal-review/remediation-regression.log
```

Runtime source was unchanged between these validation runs. No existing tests were deleted, weakened or given new skip conditions. New fixture imports intentionally share names with pytest fixtures, so the focused test lint command ignores F811.

```powershell
.venv/Scripts/python.exe -m ruff check ../tests/api/test_partner_audit_remediation.py app/worker/tasks/referral_partner.py --ignore F811
.venv/Scripts/python.exe -m ruff check app/features/customer/service.py app/worker/worker_settings.py --select F821,F822,F823
```

Both commands returned `All checks passed!`. `git diff --check` also passed. Frontend source was unchanged by remediation, so no new frontend unit/build result is claimed; the existing account browser smoke is included in the broader command with both opt-in flags enabled. December 3 frontend results remain historical.

Focused coverage map:

| Test | Evidence |
| --- | --- |
| `test_ordinary_customer_creation_needs_no_partner_session_or_fences` | Actual ordinary creation API succeeds with `start_session` configured to fail; no Partner fences, links or referral mappings are written. |
| `test_existing_partner_resume_needs_no_new_fence_and_attributed_creation_is_bound` | Existing attributed Application resumes without session/fence mutation; unbound attributed creation is rejected. |
| `test_partner_creation_still_requires_session` | Actual manual Partner API cannot fall back to partial nontransactional creation. |
| `test_customer_link_claim_requires_session_without_partial_application` | Actual authenticated Customer claim cannot bypass its Partner transaction or partially consume the link. |
| `test_employee_assignment_precedes_partner_hold_and_ordinary_access_is_preserved` | Actual detail/search endpoints retain grants/assignment rules, hide held Partner Applications and preserve permission/mapping snapshots. |
| `test_scheduled_insurance_issuance_idempotency_and_loan_isolation` | Registered cron callable processes actual issued-policy API output; wrong status, missing referral and inactive contract are excluded; repeated insurance scans leave loan and insurance ledgers unchanged. |
| `test_real_insurance_workers_share_unique_case_ledger` | Three concurrent workers plus retry against a disposable real replica set produce exactly one commission. |
| `test_confirmed_payment_floor_stays_protected` | Actual adjustment API rejects reducing earnings below confirmed payments and leaves the ledger unchanged. |

The existing real Partner referral rollback/concurrent-retry and financial disbursement/payment rollback tests are included in the broader command. No mocked-session result is substituted for those real transaction checks.

The broad invocation initially skipped the 16 opt-in Customer PIN registration tests because `AFS_PIN_TEST_MONGO_URI` was unset. Those tests were then explicitly rerun against a separately owned disposable loopback replica set: **16 passed, 0 skipped, 0 failures in 20.31s**. The URI was obtained from the existing `partner_replica_db` fixture's ephemeral port and supplied only to the child pytest process; no application database or pre-existing Mongo service was used.

Child command (from backend, with the DEBUG/PYTHONPATH values above and `AFS_PIN_TEST_MONGO_URI` pointing to that owned replica set):

```powershell
.venv/Scripts/python.exe -m pytest -c pyproject.toml ../tests/api/test_customer_pin_registration.py -q --tb=short -rs --junitxml=../frontend/node_modules/.cache/partner-portal-review/remediation-customer-mongo.xml
```

Actual output: `16 passed, 1 warning in 20.31s`. Full stdout/stderr is retained in `remediation-customer-mongo.log`. This explicit rerun is the evidence for those integration cases; their initial skips are not counted as passes.

Runtime and final focused-test SHA-256 hashes are retained in `frontend/node_modules/.cache/partner-portal-review/remediation-source-sha256.json`. These identify the corrected files for future review; they do not turn local provider mocks into production verification.

### Completed regression results and recommendations

Fresh broader output: **`460 passed, 16 skipped, 258 warnings in 957.34s (0:15:57)`**, with zero failures/errors in the JUnit XML. Every skip was one of the 16 Customer PIN registration cases subsequently rerun successfully against the owned real MongoDB server. The explicit rerun output is **`16 passed, 1 warning in 20.31s`**, with zero skips/failures/errors. The final focused output is **`8 passed, 7 warnings in 27.75s`**, also with zero skips/failures/errors. These overlapping runs must not be added together as a unique-test count.

The fresh broad run covers existing insurance issuance/eligibility, legacy commission snapshot/idempotency, new actual-event loan commissions and partial payouts, Customer creation/documents/portal behavior, Partner referrals and real concurrent rollback/retry, Employee permissions/assignment/visibility, Partner KYC, secondary Owner account management, authentication and the original account browser smoke. The completed XML/logs are retained under the ignored review-cache directory named above. Real Partner Mongo checks and account browser checks had their opt-in flags enabled. No Mongo topology blocker occurred. Existing pytest/AnyIO/mongomock/arq deprecation warnings remain; they were not suppressed to obtain a passing result.

Generated tracked account-browser screenshots/results were restored to their pre-run content. Final source hashes match the corrected runtime and final focused tests. Protected Employee/access-control/constants source paths have an empty diff against HEAD. No existing test was removed or weakened. This is a focused backend regression run, not a fresh full-repository or frontend-unit-suite run.

**Development commit recommendation: approved for this scoped remediation**, with the paid-recovery gap and verification limits above explicitly retained. The three audit findings have focused evidence and the affected regression suites pass. This recommendation does not perform or authorize a commit/push automatically and does not declare every Partner Portal requirement complete.

**Production deployment recommendation: not approved.** Paid-commission recovery remains incomplete pending business policy and approved implementation; production storage/IAM, legal policies, replica topology, worker rollout/operation, scan capacity and staging recovery/rollback checks remain prerequisites. No production deployment, restart, commit or push was performed.

## Local production release preparation - 2026-12-04

The user explicitly selected **release with paid-commission recovery excluded** and **local preparation only**. This supersedes the earlier requirement to obtain recovery policy before deciding release scope: the exclusion is now approved for this candidate. Recovery itself remains unimplemented; confirmed-payment floors remain enforced and tested. No returned funds or recovery records are invented. No staging/production endpoint was contacted, and no deployment, commit, push or service restart was performed.

### Preparation delivered

| File | Purpose in this phase |
| --- | --- |
| `scripts/partner_portal_preflight.py` | Strengthen the read-only release gate: offline secret-safe configuration checks, required canonical/request indexes, duplicate counts without identity values, published KYC policy/agreement metadata, insurance scan capacity and controlled connection failures. |
| `tests/api/test_partner_rollout.py` | Add offline safety/no-connection tests and disposable real-Mongo checks for missing indexes, metadata, capacity, duplicate detection and privacy. Original preservation assertions remain. |
| `docs/PARTNER_PORTAL_RELEASE_RUNBOOK.md` | New operational gate checklist covering the approved recovery exclusion, secure configuration, real storage/workers, staging acceptance, backup/restore and safe rollback. |
| `docs/PARTNER_PORTAL_IMPLEMENTATION_REPORT.md` | Record this scope decision, actual validation, local configuration rejection and limits on production readiness. |

No application runtime, Employee authorization, grant, role mapping, frontend source, live environment file or dependency was changed in this phase. The runbook is the only additional proposed source/document path; the complete proposal now contains **81 paths** (the prior 80 plus the runbook).

### Fresh local validation

Final command from backend, with DEBUG=false, PYTHONPATH set to backend and AFS_PARTNER_MONGO_CHECK=1:

```powershell
.venv/Scripts/python.exe -m pytest -c pyproject.toml ../tests/api/test_partner_rollout.py ../tests/api/test_partner_audit_remediation.py -q --tb=short -rs --junitxml=../frontend/node_modules/.cache/partner-portal-review/release-local-final.xml
```

Actual final result: **`24 passed, 7 warnings in 31.86s`**, zero skips/failures/errors. This includes real disposable replica tests and the paid-payment-floor protection. An earlier duplicate-data test fixture was correctly rejected by the canonical identity unique index; it was moved to a separate pre-index legacy namespace on the owned disposable server. No canonical index or assertion was removed to make the test pass.

From frontend, using the cached Node 22 executable:

```powershell
./node_modules/.cache/voice-node22/node.exe node_modules/vitest/vitest.mjs run --maxWorkers=2
./node_modules/.cache/voice-node22/node.exe node_modules/typescript/bin/tsc -b --noEmit
./node_modules/.cache/voice-node22/node.exe node_modules/vite/bin/vite.js build
```

Actual frontend result: **582 passed across 110 files** in 209.11s. TypeScript and production build passed; build completed in 28.22s with the existing large-bundle warning. Existing JSDOM canvas diagnostics remain; no frontend implementation was changed. The generated TypeScript build metadata was restored to its pre-run tracked content.

Ruff for the preflight and rollout tests passed (fixture-name F811 ignored); `git diff --check` passed. Logs/XML are retained under ignored `frontend/node_modules/.cache/partner-portal-review` as `release-local-final.*`, `release-frontend.log` and `release-build.log`. The preceding same-day broader backend results remain applicable to unchanged application runtime files; this phase did not rerun the entire backend repository or reclassify old skips as new passes.

### Offline production configuration result

```powershell
.venv/Scripts/python.exe ../scripts/partner_portal_preflight.py --config-only --env-file .env.production
```

The local file was **rejected** with exit 1 and the fixed message `Runtime settings validation failed; verify required variables, secret injection and DEBUG`. The check made no database/storage requests and printed no secret values. The file was not changed or filled with generated secrets: overwriting an existing encryption key can destroy historical decryptability. Actual deployment configuration must be supplied through approved secret management and revalidated in the target runtime context.

The current Compose file is a development stack even with its nginx profile enabled. No production deployment manifest was guessed or applied without a named platform, network/TLS arrangement and approved runtime secret source. The runbook documents this explicitly.

### Readiness decision

**Local release-candidate preparation: complete within the authorized local-only scope. Development review/commit recommendation: approved for the scoped candidate**, with recovery explicitly excluded. This is a recommendation only; no commit/push was performed.

**Live production readiness/launch approval: not established and deployment not approved.** Remaining gates require the actual approved environment: valid runtime configuration, topology/index/capacity review, private S3/IAM/version deletion and key custody, worker execution/monitoring, approved legal/retention agreements, production-shaped staging acceptance, HTTPS/static assets/network isolation and backup/restore/rollback rehearsal. The accepted recovery exclusion is not itself a blocker to this scoped candidate. Local success must not be presented as evidence that those external gates passed.

The preflight always reports `production_approval: not_established`, including when its technical checks pass; a successful read-only script cannot grant deployment approval.

## Consolidated final loan-only decision — 2026-12-04

| Category | Evidence-based result |
|---|---|
| Loan Partner functionality verified locally | Complete backend: 2,005 passes; final locked frontend: 582 passes; real transactions, finance, KYC, security, role denial and restored authentication exercised. |
| Browser acceptance | All seven selected browser cases have passing evidence: original account journey, three Partner widths, Customer PIN, Customer Portal and Employee permission matrix. The Partner selection also reruns six real account/password tests, for 13 distinct selected cases across the recorded runs. |
| Customer integration final result | **1 passed**, seven warnings, **44.97 seconds**, on real disposable MongoDB and the final built frontend (`loan-secure-customer-portal-browser.xml` / `.log`). All six Customer viewports, save/resume, private upload, submission, secure-link reuse and staff Document Collection passed. |
| Intermediate failures | Retained, not erased: missing explicit pytest configuration; nested development-optimizer context error; mock Mongo `$unionWith`; obsolete Document Collection label wait; screenshot-file write error. None is represented as a passing complete invocation. |
| Insurance Partner | NOT READY; excluded. Existing insurance worker matches the pre-pagination-experiment audited bytes. No Insurance Management source changed. |
| Paid recovery | Excluded by approved policy; confirmed-payment floor regression passed. |
| Infrastructure | BLOCKED: current production secrets/endpoints/origins fail validation; no authorized staging/cloud target; Docker daemon unavailable; live storage/IAM/worker/monitoring/image/backup/restore gates unverified. |
| Development commit recommendation | Approved for development review on the recorded local evidence and explicit release exclusions. This is not authorization to commit or push. |
| Production deployment / LOAN PARTNER PRODUCTION READY | **NOT APPROVED / BLOCKED.** All required target gates have not passed. |

The Customer browser retained every original behavioral assertion and replaced
only its obsolete `Customer submitted` label wait with stronger checks: expand the
existing group, find the exact Customer-created application by ID, verify its
Submitted status and Customer Portal source. The committed baseline already
renders source and status separately; no Employee page was changed to satisfy
the test. Screenshot output can now be directed to ignored evidence storage,
avoiding a Windows write failure on a tracked screenshot. The final API/service
assertions still verify one secure-link application, one submitted independent
application and the untouched staff draft. The Customer PIN and Employee cases
passed in the earlier three-case run; its failed Customer case is superseded by
this final real-Mongo pass, not silently reclassified.

Final template-specific changes passed the four-case targeted regression. The
clean frontend source/lockfile SHA-256 inventory matches all 548 corresponding
working-source files. Generated tracked screenshots/build metadata were copied to
ignored evidence and restored to their clean initial content; new generated PNGs
were moved out of the candidate. Permission/role/grant/Employee source paths and
Insurance Management paths have no candidate modifications. Shared-source changes
and remaining untested defaults are explicitly mapped in the security review.

No commit, push, deployment, production migration, key rotation or production
service restart occurred. Owner actions remain: inject approved persistent secrets
and private TLS endpoints; authorize named isolated staging; provide Docker/CI and
image scanning; verify actual bucket/IAM/encryption and ingress uploads; exercise
workers, notification delivery, log ingestion and alerts; agree RPO/RTO and prove
production-shaped database/object restore and compatibility rollback. See the
readiness matrix and runbooks for exact boundaries. Local results cannot waive
these requirements.

Final tracked Git diff: **49 files changed, 841 insertions, 760 deletions**.
The **53 new files** are additional to that tracked-only summary. The full
102-path inventory below gives the reason for every candidate file.
`git diff --check` passed. Source fingerprints and the full tracked patch are
retained in the ignored review cache.

## Complete current candidate file inventory

Against HEAD: 49 modified tracked files; 53 new files; 102 total paths. Generated tracked test outputs are restored after preserving evidence locally. The full tracked patch and SHA-256 manifest are retained in the ignored review cache.

| File | State | Scope reason |
|---|---|---|
| `.dockerignore` | New | Exclude local secrets, dependencies and evidence from image build context. |
| `backend/.env.example` | Modified | Development-only guidance and correct TIMEZONE variable; no live values. |
| `backend/app/features/bin/registry.py` | Modified | Protect Partner referral/financial history from deletion; other resource guards unchanged. |
| `backend/app/features/bin/service.py` | Modified | Transactions only for Partner delete/bulk-delete; other resources retain existing execution. |
| `backend/app/features/customer/models.py` | Modified | Optional Partner attribution, absent by default on existing applications. |
| `backend/app/features/customer/repository.py` | Modified | Hold unreleased Partner records out of staff lists; ordinary records still match. |
| `backend/app/features/customer/service.py` | Modified | Canonical Partner application composition, review hold and read-only resume; ordinary Customer/staff paths preserved. |
| `backend/app/features/leads/document_collection.py` | Modified | Partner review hold and referral source projection; existing assignment scope retained. |
| `backend/app/features/loan_management/service.py` | Modified | Review hold plus actual-disbursement transactional Partner ledger; ordinary disbursement path retained. |
| `backend/app/features/referral_partner_management/finance.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/finance_router.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/indexes.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/kyc.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/kyc_schemas.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/mappers.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/models.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/portal_router.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/portal_service.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/reporting.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/repository.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/router.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/schemas.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/service.py` | Modified | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/session_db.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/referral_partner_management/upload_limits.py` | New | Partner KYC/referral/finance/authorization/data integration. |
| `backend/app/features/reminders/constants.py` | Modified | Partner notification entity types; existing types retained. |
| `backend/app/features/workflow_engine/engine.py` | Modified | Transactions and safe notifications only for attributed Partner applications. |
| `backend/app/features/workflow_engine/models.py` | Modified | Default-empty actual Partner tranche events; no historical event inference. |
| `backend/app/main.py` | Modified | Register Partner referral-link routes. |
| `backend/app/middleware/logging.py` | Modified | Redact Partner link token paths; normal request paths unchanged. |
| `backend/app/worker/tasks/partner_notifications.py` | New | Partner retention or agreement-notification worker. |
| `backend/app/worker/tasks/partner_retention.py` | New | Partner retention or agreement-notification worker. |
| `backend/app/worker/tasks/referral_partner.py` | Modified | Separate existing insurance scan from retired automatic loan status scan; no pagination change. |
| `backend/app/worker/worker_settings.py` | Modified | Partner notification/retention scheduling and preserved insurance-only scheduling; loan earnings are event-based. |
| `deployment/partner-release/Dockerfile.web` | New | Unapplied isolated release configuration/storage/build preparation; no live infrastructure change. |
| `deployment/partner-release/backend.env.example` | New | Unapplied isolated release configuration/storage/build preparation; no live infrastructure change. |
| `deployment/partner-release/compose.staging.yml` | New | Unapplied isolated release configuration/storage/build preparation; no live infrastructure change. |
| `deployment/partner-release/frontend.env.example` | New | Unapplied isolated release configuration/storage/build preparation; no live infrastructure change. |
| `deployment/partner-release/partner-iam.example.json` | New | Unapplied isolated release configuration/storage/build preparation; no live infrastructure change. |
| `deployment/partner-release/partner-storage.yaml` | New | Unapplied isolated release configuration/storage/build preparation; no live infrastructure change. |
| `docker/nginx/nginx.conf` | Modified | Scoped Partner upload allowance and token-log protection. |
| `docs/PARTNER_PORTAL_DISASTER_RECOVERY.md` | New | Partner architecture, contract, release scope or evidence documentation. |
| `docs/PARTNER_PORTAL_IMPLEMENTATION_REPORT.md` | New | Partner architecture, contract, release scope or evidence documentation. |
| `docs/PARTNER_PORTAL_PRODUCTION_READINESS.md` | New | Partner architecture, contract, release scope or evidence documentation. |
| `docs/PARTNER_PORTAL_RELEASE_RUNBOOK.md` | New | Partner architecture, contract, release scope or evidence documentation. |
| `docs/PARTNER_PORTAL_SECURITY_REVIEW.md` | New | Partner architecture, contract, release scope or evidence documentation. |
| `docs/REQUIREMENTS.md` | Modified | Partner architecture, contract, release scope or evidence documentation. |
| `docs/SECURITY.md` | Modified | Partner architecture, contract, release scope or evidence documentation. |
| `docs/api/API.md` | Modified | Partner architecture, contract, release scope or evidence documentation. |
| `docs/architecture/ARCHITECTURE.md` | Modified | Partner architecture, contract, release scope or evidence documentation. |
| `docs/database/COLLECTIONS.md` | Modified | Partner architecture, contract, release scope or evidence documentation. |
| `frontend/package-lock.json` | Modified | Exact reproducible corrected dependency tree. |
| `frontend/package.json` | Modified | Security-fixed Router/Zod/resolver and Vite/Vitest build/test versions. |
| `frontend/src/app/router.tsx` | Modified | Partner/Owner routes and KYC routing; Employee route guards retained. |
| `frontend/src/features/auth/pages/ChangePasswordPage.tsx` | Modified | Optional Partner back-link; default existing profile destination retained. |
| `frontend/src/features/dashboard/pages/DashboardPage.tsx` | Modified | Owner-only Partner metrics; Employee render branch unchanged. |
| `frontend/src/features/leads/pages/DocumentCollectionPage.tsx` | Modified | Conditional Partner attribution display; existing ordinary source fallback retained. |
| `frontend/src/features/recruitment/components/SignaturePad.tsx` | Modified | Optional allowed signature methods for Partner KYC; recruitment default methods retained. |
| `frontend/src/features/referral_partner_management/api.ts` | Modified | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/components/KycFormPreview.test.tsx` | New | Partner UI regression assertions. |
| `frontend/src/features/referral_partner_management/components/KycFormPreview.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/components/PartnerMetrics.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/components/PrivateKycPreview.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/components/ReferralPartnerPortalLayout.tsx` | Modified | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/financeApi.ts` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/kycApi.ts` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.test.tsx` | New | Partner UI regression assertions. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialLedgerPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerFinancialRulesPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycAdminPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycHistoryPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.test.tsx` | New | Partner UI regression assertions. |
| `frontend/src/features/referral_partner_management/pages/PartnerKycPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerLinkPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerReferralsPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerReportsPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerSecurityPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/PartnerSettingsPage.tsx` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerDashboardPage.tsx` | Modified | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerLeadsPage.tsx` | Modified | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnerListPage.tsx` | Modified | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/pages/ReferralPartnersLayout.tsx` | Modified | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/referral_partner_management/portalApi.ts` | New | Partner/Owner portal UI or API integration; no Employee permission definitions. |
| `frontend/src/features/reminders/notificationDestination.ts` | Modified | Partner notification destination; Employee fallback unchanged. |
| `scripts/customer-portal-ui-check.mjs` | Modified | Verify the submitted Customer application by exact ID, status and source in the existing grouped Document Collection UI; replace obsolete label wait. |
| `scripts/partner-account-creation-ui-check.mjs` | Modified | Expect KYC destination after forced change while preserving account/security assertions. |
| `scripts/partner-portal-ui-check.mjs` | New | Partner read-only rollout checks or local browser verification. |
| `scripts/partner_portal_preflight.py` | New | Partner read-only rollout checks or local browser verification. |
| `tests/api/test_customer_portal_browser.py` | Modified | Owned real Mongo for existing Customer/Document Collection $unionWith pipeline; all browser assertions preserved. |
| `tests/api/test_employee_permission_browser.py` | Modified | Clean locked frontend selection and cache freshness; existing permission grants/assertions retained. |
| `tests/api/test_owner_account_management.py` | Modified | Supply required initial/confirmation passwords; secondary Owner assertions retained. |
| `tests/api/test_partner_account_creation_mongo.py` | Modified | Clean frontend root option; original account creation and access tests retained. |
| `tests/api/test_partner_audit_remediation.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_finance.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_kyc.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_portal_browser.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_portal_security.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_referrals.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_release_operations.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_release_templates.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_partner_rollout.py` | New | Partner regression/security/release verification using service/API or explicitly disposable infrastructure. |
| `tests/api/test_referral_partner_management.py` | Modified | Authorized historical fixture migration and KYC setup; history/edit/status/commission assertions retained. |
