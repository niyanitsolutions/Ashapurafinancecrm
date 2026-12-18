"""Retryable deletion of expired Partner KYC, preserving review/audit metadata.

Only published Owner-approved retention deadlines are processed. Random object
keys are written once; VersionId is captured at upload, so a versioned bucket's
actual encrypted object is deleted rather than merely adding a delete marker.
"""

import asyncio
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from pymongo.errors import PyMongoError

from app.config.database import get_database
from app.config.storage import get_storage_config
from app.services.storage.client import get_s3_client
from app.shared.audit_log import AuditLog
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id


async def purge_expired_partner_kyc(_ctx: dict[str, Any]) -> dict[str, int]:
    db = get_database()
    now = utc_now()
    removed = 0
    failed = 0
    # Bounded pages resume on the next cron. A failed deletion keeps its key and
    # deadline for retry; the download API independently denies expired content.
    cursor = db.partner_kyc_documents.find({"kind": "kyc", "retention_until": {"$lte": now}, "purged_at": {"$exists": False}, "retention_hold": {"$ne": True}}).sort("retention_until", 1).limit(100)
    async for row in cursor:
        try:
            request = {"Bucket": get_storage_config().bucket_name, "Key": row["s3_key"]}
            if row.get("s3_version_id"):
                request["VersionId"] = row["s3_version_id"]
            await asyncio.to_thread(get_s3_client().delete_object, **request)
            async with await db.client.start_session() as session, session.start_transaction():
                result = await db.partner_kyc_documents.update_one({"_id": row["_id"], "purged_at": {"$exists": False}}, {"$set": {"purged_at": now, "updated_at": now}, "$unset": {"s3_key": "", "s3_version_id": ""}, "$inc": {"version": 1}}, session=session)
                if result.modified_count:
                    event = AuditLog(event_type="partner_kyc_document_retention_purged", metadata={"partner_id": row["partner_id"], "document_id": str(row["_id"]), "retention_until": row["retention_until"], "actor_type": "system"})
                    await db.audit_logs.insert_one(event.model_dump(by_alias=True, exclude={"id"}), session=session)
            removed += 1
        except (BotoCoreError, ClientError, PyMongoError, OSError):
            # Do not log object contents/keys or provider exception bodies.
            failed += 1
    async for row in db.partner_kyc.find({"approved_baseline.retention_until": {"$lte": now}, "approved_baseline.answers_encrypted": {"$exists": True}, "approved_baseline.retention_hold": {"$ne": True}, "retention_hold": {"$ne": True}}).limit(100):
        async with await db.client.start_session() as session, session.start_transaction():
            result = await db.partner_kyc.update_one({"_id": row["_id"], "version": row["version"]}, {"$unset": {"approved_baseline.answers_encrypted": "", "approved_baseline.document_ids": "", "approved_baseline.required_document_ids": ""}, "$set": {"approved_baseline.retention_purged_at": now}, "$inc": {"version": 1}}, session=session)
            if result.modified_count:
                await db.referral_partners.update_one({"_id": to_object_id(row["partner_id"])}, {"$set": {"kyc_status": row["status"] if row["status"] != "approved" else "pending", "updated_at": now}, "$inc": {"version": 1}}, session=session)
                event = AuditLog(event_type="partner_kyc_approved_baseline_retention_expired", metadata={"partner_id": row["partner_id"], "actor_type": "system"})
                await db.audit_logs.insert_one(event.model_dump(by_alias=True, exclude={"id"}), session=session)
    async for row in db.partner_kyc.find({"retention_until": {"$lte": now}, "retention_hold": {"$ne": True}, "retention_purged_at": None}).limit(100):
        async with await db.client.start_session() as session, session.start_transaction():
            result = await db.partner_kyc.update_one({"_id": row["_id"], "version": row["version"]}, {"$set": {"status": "pending", "retention_purged_at": now}, "$unset": {"answers_encrypted": "", "document_ids": "", "required_document_ids": "", "approved_baseline": ""}, "$inc": {"version": 1}}, session=session)
            if result.modified_count:
                await db.referral_partners.update_one({"_id": to_object_id(row["partner_id"])}, {"$set": {"kyc_status": "pending", "updated_at": now}, "$inc": {"version": 1}}, session=session)
                event = AuditLog(event_type="partner_kyc_retention_expired", metadata={"partner_id": row["partner_id"], "actor_type": "system"})
                await db.audit_logs.insert_one(event.model_dump(by_alias=True, exclude={"id"}), session=session)
    # Preserve immutable version/consent/review metadata; redact only the expired
    # encrypted personal answers according to their published retention policy.
    async for row in db.partner_kyc_submissions.find({"retention_until": {"$lte": now}, "retention_hold": {"$ne": True}, "retention_purged_at": None}).limit(100):
        async with await db.client.start_session() as session, session.start_transaction():
            result = await db.partner_kyc_submissions.update_one({"_id": row["_id"], "retention_purged_at": None}, {"$unset": {"answers_encrypted": ""}, "$set": {"retention_purged_at": now}}, session=session)
            if result.modified_count:
                event = AuditLog(event_type="partner_kyc_submission_retention_redacted", metadata={"partner_id": row["partner_id"], "submission_id": str(row["_id"]), "actor_type": "system"})
                await db.audit_logs.insert_one(event.model_dump(by_alias=True, exclude={"id"}), session=session)
    return {"documents_purged": removed, "retry_pending": failed}
