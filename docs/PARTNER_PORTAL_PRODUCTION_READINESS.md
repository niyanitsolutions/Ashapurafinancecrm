# Loan Partner release acceptance — 2026-12-04

**Production acceptance: BLOCKED. No deployment is approved.** Preparation is
local only. No production database, storage, configuration or service was changed.

Partner Insurance Referral/Commission: NOT READY — EXCLUDED FROM LOAN-ONLY RELEASE.

Paid-commission recovery: EXCLUDED BY APPROVED POLICY. Confirmed-payment floors
remain required. A reversal cannot silently reduce earnings below confirmed payments.

## Scope and evidence boundaries

The candidate covers Owner-created Partner accounts and authentication, KYC,
profile/settings, manual loan referrals, Customer registration links and attribution,
Customer Portal and Document Collection integration, review/release, actual loan
disbursements, loan commission rules/ledger/approval/payouts, dashboards, reports,
notifications and audit history. Existing Insurance Management is preserved.
Insurance worker non-regression tests do not establish insurance release acceptance.
The deferred insurance pagination experiment is outside this candidate; the existing
1,000-policy scan remains unchanged and is not a loan release gate.

No authorized external staging target is available. Mocked S3 and local disposable
MongoDB are explicitly different evidence from production storage or topology.
This is a single-company CRM; multi-tenant isolation is not implemented or certified.

## Acceptance matrix

Test counts and final commands are recorded in the implementation report. A pending
or skipped test is never counted as a pass.

Final local results: 2,005 backend passes (19 disclosed skips), 582 clean frontend
passes, seven selected browser cases passed across documented runs, plus six
repeated real account/password cases and four final template regressions. The
Customer Portal case passed on actual disposable MongoDB after correcting its
mock-database/stale-label harness limitations. TypeScript/build and lint passed;
lint has eight warnings and no errors. The complete final npm audit and installed
Python audit report zero known vulnerabilities. This establishes local evidence,
not staging or production acceptance.

| Requirement | Local | Automated test | Staging | Production | Status |
|---|---|---|---|---|---|
| Owner-only creation, Employee denial, password replacement | Actual API and disposable replica tests | Account/auth suites | Unavailable | Unavailable | IMPLEMENTED BUT UNVERIFIED |
| KYC submission, private documents, review and renewal | API plus synthetic storage | KYC/security suites; post-retention renewal regression | Unavailable | Unavailable | IMPLEMENTED BUT UNVERIFIED |
| Loan referrals, registration links, attribution and review/release | API and disposable transactions | Referral/Customer/workflow/security suites | Unavailable | Unavailable | IMPLEMENTED BUT UNVERIFIED |
| Actual disbursement, partial tranches, effective rules, idempotency | Actual service/API paths | Finance suite and real transaction rollback/retry | Unavailable | Unavailable | IMPLEMENTED BUT UNVERIFIED |
| Ledger approval, payouts, reconciliation and payment floor | Synthetic ledger/API | Finance/security suites | Unavailable | Unavailable | IMPLEMENTED BUT UNVERIFIED |
| Dashboards, reports, notifications, browser journeys | Local UI/API | Final results in implementation report | Unavailable | Unavailable | IMPLEMENTED BUT UNVERIFIED |
| Production configuration | Current env rejected safely | Offline preflight tests | Missing approved values | Missing approved values | BLOCKED |
| Mongo topology, indexes, TLS/auth, cache | Disposable replica only | Metadata/rollback/concurrency tests | Unavailable | Unavailable | BLOCKED |
| Private S3/IAM/encryption/version deletion | Template and synthetic storage only | Structural template and KYC tests | Unavailable | Unavailable | BLOCKED |
| Containers, ingress, TLS and upload behavior | Compose syntax; scoped nginx source checks | No running Docker daemon | Unavailable | Unavailable | BLOCKED |
| Worker schedules, health and alert delivery | Source/API checks | No live worker/cache execution proof | Unavailable | Unavailable | BLOCKED |
| Structured log ingestion | Timestamp/level/logger text logs and request IDs; not application JSON | Formatter/rotation inspected; no target parser/ingestion exercise | Unavailable | Unavailable | BLOCKED |
| Host capacity monitoring and alert routing | Requirements documented | No live CPU/memory/disk/backlog alert exercise | Unavailable | Unavailable | BLOCKED |
| Backup and actual restore | Quiesced synthetic dump/restore | Actual tools, restored indexes/decryption/login | No production-shaped rehearsal | No approved RPO/RTO evidence | BLOCKED |
| Partner insurance referrals/commissions | Outside scope | Non-regression only | Excluded | Excluded | EXCLUDED BY APPROVED POLICY |
| Paid-commission recovery | Outside scope; floor retained | Floor regression required | Excluded | Excluded | EXCLUDED BY APPROVED POLICY |

## Configuration remediation and owner actions

The existing production env file still has placeholder/short JWT and encryption
keys, loopback database/cache and development CORS. Do not print or publish its
values. Replacing a historical encryption key would make existing ciphertext
unreadable: recover and inject the correct existing key through the approved secret
store. JWT signing material must be dedicated, unpredictable and at least 32
characters; encryption material must satisfy the existing validator and helper.

`deployment/partner-release/backend.env.example` intentionally contains required
sentinels, not working credentials. Set authenticated TLS MongoDB with bounded
connection/socket timeouts and a transaction-capable replica set or mongos; use
authenticated TLS Redis and private networking. Set exact approved HTTPS frontend
and CORS origins and exact trusted proxy addresses. An offline validation success
does not establish network isolation, credential quality, certificate validity or
historical key compatibility. The current local production configuration failure
cannot safely be resolved by inventing production secrets or endpoints.

The isolated Compose template requires an explicit staging env file and external
isolated MongoDB/cache/storage. It publishes only a loopback web port. It is a
preparation artifact, not a production deployment. Docker reports a missing
`docker_engine` named pipe locally; install/start an approved Docker engine or
provide authorized CI infrastructure before container build/runtime validation.
Pin reviewed image digests and record SBOM/source/configuration versions in CI.

An authorized operator must supply a named isolated staging target, approve
synthetic storage writes/deletions, verify actual bucket/IAM/network policies,
run schedules with the intended UTC worker clock, test notifications and alerts,
approve legal consent/retention text, and rehearse production-shaped restore and
rollback. Agree measurable RPO/RTO and retention before acceptance. No such live
actions are authorized or claimed here.

See [release procedure](PARTNER_PORTAL_RELEASE_RUNBOOK.md),
[security review](PARTNER_PORTAL_SECURITY_REVIEW.md),
[disaster recovery](PARTNER_PORTAL_DISASTER_RECOVERY.md) and
[implementation evidence](PARTNER_PORTAL_IMPLEMENTATION_REPORT.md).
