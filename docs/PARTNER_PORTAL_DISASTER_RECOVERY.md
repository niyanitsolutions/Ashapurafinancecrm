# Loan Partner disaster recovery preparation — 2026-12-04

Partner Insurance Referral/Commission: NOT READY — EXCLUDED FROM LOAN-ONLY RELEASE.

Paid-commission recovery: EXCLUDED BY APPROVED POLICY. Financial restoration must
preserve confirmed payments and must not invent recovery entries.

## Actual local rehearsal

`test_real_quiesced_dump_restore_and_restored_partner_login` starts an owned
loopback replica set and uses actual `mongodump`/`mongorestore` executables. It
backs up synthetic identities, KYC ciphertext, audit/session data and a synthetic
loan ledger, restores into a new empty random namespace without `--drop`, compares
all documents and index metadata, decrypts a synthetic encrypted field, and tests
restored Partner login/forced password replacement through the actual API.
The source is quiesced during this database-scoped dump. It is **not** a live
oplog/PITR, multi-node failover, cloud-object restore or production-volume test.
Exact collection counts, elapsed time and archive digest are retained in the local
test evidence; timings are observations, not agreed RTO guarantees.

MongoDB tools 100.20.1 were installed only into ignored local tooling after matching
the official archive SHA-256. No production data was copied. Disposable namespaces
and processes belong to the test; application databases and existing services are
not targets. See the implementation report for the final run result.

## Required authorized staging rehearsal

1. Agree business RPO/RTO, retention, encryption-key escrow and incident approvers.
   Record the exact backup source, timestamp, source/configuration/image versions,
   encryption-key version and offsite location without recording secret values.
2. Use an isolated authorized destination with blocked customer/provider delivery.
   Confirm its identity and emptiness before restore. Never run a generic restore
   against a production URI. The existing `scripts/backup.py` and `scripts/restore.py`
   are legacy loopback stubs; they are not approved production procedures and were
   not run. In particular, do not invoke their destructive restore shortcut.
3. Restore a production-shaped approved snapshot with a consistent strategy for
   the actual replica/sharded topology. A scoped dump alone is not PITR. Follow
   [mongodump](https://www.mongodb.com/docs/database-tools/mongodump/) and
   [mongorestore](https://www.mongodb.com/docs/database-tools/mongorestore/):
   oplog replay has full-dump restrictions and must not be combined with the
   database/namespace filtering used by this local rehearsal.
4. Restore private objects and intended versions separately; preserve the existing
   encryption key securely. Reconcile DB document metadata with object presence,
   expiry and deletion history. Do not resurrect legitimately expired KYC.
5. Verify identities/roles, indexes, decryption, login, KYC access and negative
   access checks. Reconcile actual disbursements to immutable postings, approvals,
   payments and audit history. Never overwrite confirmed payments with a stale
   balance snapshot or run the retired combined commission scan.
6. Resume workers in a controlled order; test event retries, notification backlog,
   retention deletion and alerts. Measure achieved RPO/RTO and record discrepancies.
   Destroy only the explicitly owned disposable environment after evidence review.

## Cutover and rollback

Before deployment, obtain separate authorization and verified backups for database,
private object versions and encryption material. Record known-compatible backend,
worker and frontend images. Stop new Partner financial writes through an approved
operating procedure before rollback; preserve events/payments written after cutover.
Prefer a reviewed compatible application rollback. Database restore requires a
separate incident plan and reconciliation; do not drop collections/indexes or
overwrite history to make an older build start. Keep unrelated CRM Insurance and
Employee services and their permissions intact.

Actual offsite backup coverage, object restoration, scheduled backup jobs, failover,
production-shaped restore time and alert delivery are BLOCKED pending owner-supplied
infrastructure and authorization. Production recovery acceptance is not approved.
