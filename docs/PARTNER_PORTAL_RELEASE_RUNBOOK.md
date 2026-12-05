# Partner Portal release candidate

Prepared 2026-12-04. Scope: LOAN BUSINESS ONLY, including audited Partner remediations.
The user approved **paid-commission recovery excluded** and **local preparation
only**. No staging or production connection, deployment, commit, push or service
restart is authorized by this preparation.

## Release scope

- Owner-only Partner creation, different-password enforcement, KYC and agreements.
- Canonical referrals, mandatory manual review, Customer links and scoped access.
- Actual-event loan commissions, Owner-confirmed
  payments and existing append-only adjustments.
- Paid recovery is excluded. Confirmed payments remain protected: adjustments
  cannot reduce earnings below paid amounts. Do not represent a loan reversal as
  returned money or create a recovery entry without evidence and approved policy.

This is a locally validated candidate, not certification of the deployed system.
See [implementation report](PARTNER_PORTAL_IMPLEMENTATION_REPORT.md) for actual
commands/results and known boundaries.

## Configuration and topology gate

Use secret injection or an existing approved runtime configuration. Never paste
credentials into commands, reports, tickets or source control. Do not rotate an
existing encryption key as part of deployment: historical encrypted KYC and
credentials depend on it. Back up and protect that key separately.

From backend, with PYTHONPATH set to backend's absolute path:

```powershell
.venv/Scripts/python.exe ../scripts/partner_portal_preflight.py --config-only --env-file <approved-runtime-env-file>
```

This command is offline. It checks production mode, disabled debug/development
OTP, dedicated secrets, private-bucket configuration, HTTPS origins and restricted
proxy trust. It prints fixed failure labels rather than secret values. Process
environment overrides env-file values; run it in the same environment as the
intended backend and worker. Exit 1 means a configuration blocker. Exit 0 means
only those configuration checks passed.

The supplied `deployment/docker-compose.yml` is a development stack: it uses
development env files, exposes database/cache ports and runs the Vite dev target.
Enabling its nginx profile does not convert the stack into a reviewed production
deployment. Do not use that command as a production release procedure. The actual
production platform must serve built static assets, enforce HTTPS, keep MongoDB
and Redis private/authenticated, and run backend and worker with matching secure
configuration. Database transport, network policy and TLS termination need review
on the actual target; the offline check does not prove them.

MongoDB must be a replica set or mongos with transaction support. Ordinary
Customer creation does not acquire Partner transactions; Partner mutations still
require them. No standalone fallback is permitted for Partner writes.

## Read-only database gate

Only after explicit authorization for a named isolated staging target:

```powershell
.venv/Scripts/python.exe ../scripts/partner_portal_preflight.py --env-file <approved-staging-env-file>
```

The check reads topology, index metadata, duplicate-group counts, KYC agreement
metadata and loan financial exceptions. Insurance capacity is outside this release. It does not create indexes,
alter records, auto-approve KYC, backfill money or change permissions. No duplicate
identity/request values, personal content or connection strings are printed.
Database/settings failures return a fixed message and a nonzero exit code.

Before additive index rollout, missing indexes are expected blockers to review.
After the approved normal startup/index procedure, rerun the check: required
unique mobile/user/lead/case indexes and the Partner request index must exist.
Never drop an existing unique index or delete duplicate history to force success.
Resolve conflicts through an approved data-reconciliation plan.

Partner Insurance Referral/Commission: NOT READY — EXCLUDED FROM LOAN-ONLY RELEASE.
The existing 1,000-policy insurance scan is preserved, not fixed or accepted here.

An empty technical blocker list still prints `production_approval: not_established`.
Storage, worker execution, legal authorization and deployment behavior cannot be
certified by database reads alone.

## Prepared artifacts (not applied)

Use `deployment/partner-release/backend.env.example` and `frontend.env.example` as
secret-free configuration schemas. `compose.staging.yml` requires the explicit
`AFS_STAGING_ENV_FILE` variable and external isolated services. Its web target uses
a clean locked static build. `partner-storage.yaml` and `partner-iam.example.json`
are proposed private-storage policies; review/apply only to a separately authorized
target. Do not replace existing CRM IAM grants. Docker runtime and cloud policy
validation remain blocked; Compose syntax alone does not establish readiness.

The scoped nginx Partner upload limit is 11 MiB (multipart overhead included);
application limits remain authoritative. Verify a valid maximum-size document and
an oversized rejection through the actual target ingress. Partner-link access logs
are disabled at nginx and tokens are redacted in the application. Confirm CDN/APM
and load-balancer logs do not retain link tokens.

## Private storage and consent gate

An authorized operator must verify against the actual bucket and runtime role:

- Public access is blocked; bucket policy/ACLs do not expose private objects.
- Server-side encryption is enabled. The runtime can put/get private KYC objects
  and delete their exact versions when versioning is enabled.
- Canonical Customer upload CORS and allowed origins match the deployed frontend.
- Signed URLs and authorized private downloads work for the correct user and are
  denied for Employees and other Partners.
- Encryption-key custody/restore is proven using synthetic encrypted content.
- Retention deletion removes the intended version, preserves audit metadata and
  can retry a failed deletion without exposing content.

Use synthetic documents for these rehearsals, with separate authorization for
storage writes/deletions. The local tests use mocked storage; no real AWS policy
or object lifecycle was verified. Manual KYC is not government/bank verification.

Publish genuinely approved retention, consent and agreement text through the
Owner flow. A saved `retention_policy_approved` boolean is not proof of legal
approval. Review legacy pending KYC explicitly; never infer approval from an old
active account.

## Worker and financial gate

Verify backend/worker run the same reviewed source and configuration. Confirm:

- `deliver_partner_agreement_notifications` and `purge_expired_partner_kyc` run.
- Existing unrelated insurance scheduling is preserved; it is outside acceptance.
- Combined `check_commission_triggers` remains unscheduled on every worker.
- New loan earnings appear only with a confirmed disbursement event; retries and
  concurrent attempts do not create duplicate postings/payments.
- Missing rules produce review exceptions, without invented earnings.
- Confirmed-payment floors, approval/hold rules and grouped rollback are intact.

Review worker health and alerts for job failure, growing exception queues,
retention retry backlog and notification backlog. Confirm the worker timezone
matches the documented cron assumption. An Arq health check alone does not prove
that each scheduled task executed successfully.

## Staging acceptance and release decision

On an explicitly authorized isolated staging snapshot, rehearse with synthetic
data: Owner creation; Employee denial; temporary-password reuse rejection; KYC
submit/reject/reupload/approve; activation; manual referral hold/review/release;
Customer links; duplicate and concurrent requests; Employee assignment/search;
confirmed loan earnings; partial/grouped payouts; statement/privacy
checks; suspension; retention; new agreements; and worker restart/retry.

Verify current production-shaped data/index volume, provider delivery, HTTPS,
browser routing/static assets, backups and restore. Local tests do not replace
these checks. Record the exact source hash, configuration version without secret
values, operator, environment and evidence for each gate.

Approval requires the release owner to accept the explicitly excluded recovery
scope and confirm all external gates. Stop if any gate fails. Obtain separate
authorization before deployment or production database/object mutations.

## Rollback and preservation

### Operational response before release acceptance

- Backend unhealthy: inspect safe request-ID/error logs and dependency health;
  stop financial write retries until database outcome is reconciled. Do not
  infer success from an HTTP timeout or create a new payment reference to retry.
- Worker failed/backlogged: inspect job failures and notification/retention retry
  metadata. Preserve durable financial events and retry the same keys after the
  cause is resolved; loan commissions commit with disbursement, not a scan job.
- MongoDB unavailable: reject Partner transactions; there is no standalone
  fallback. Restore topology/network health and reconcile indeterminate commits.
- Storage unavailable: retain failure/audit metadata, deny document operations
  and retry using the existing authorized flow. Do not make objects public.
- Duplicate commission or payout mismatch: stop the affected Partner financial
  activity, compare confirmed disbursement references, postings, approval/payment
  history and receipts. Escalate to the authorized finance owner; never delete
  history or silently reduce confirmed payments.
- Capacity/alerts: configure disk, CPU, memory, database/cache availability,
  worker heartbeat, job failure, queue age, retention backlog and reconciliation
  alerts with named recipients and exercise delivery before acceptance.

Existing application logs are request-ID text logs with bounded local rotation;
the prepared Docker JSON log envelope is not structured application JSON logging.
Structured log ingestion/parser acceptance, actual host monitoring, alert routes
and service restart behavior remain unverified. JSON application formatting is
not implemented; an approved ingestion strategy must be demonstrated. Health
currently checks MongoDB/cache, not S3; synthetic private-storage connectivity
must be a separate staging check. Do not claim storage readiness from `/health`.

### Preservation procedure

Back up the database, private objects/object versions and encryption material
before cutover; rehearse restoring them in an isolated environment. Record the
reviewed image/source versions for backend, frontend and worker.

If rollback is needed, first pause new Partner financial writes and relevant
workers through an approved operating procedure. Preserve newly written events,
payments, consent, audit records and keys. Do not restore stale financial balances
over confirmed payments, drop new collections/indexes, resurrect expired private
content or run an older combined commission cron against the new ledger. Use a
reviewed compatibility rollback; restore rehearsal is a release prerequisite.

Production deployment remains **not approved by local preparation alone**.
