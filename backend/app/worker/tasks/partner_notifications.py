"""Durable, paged Partner notifications using the existing notification contract."""

from typing import Any

from app.config.database import get_database
from app.features.referral_partner_management.kyc import notify
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id


async def deliver_partner_agreement_notifications(_ctx: dict[str, Any]) -> int:
    db = get_database()
    delivered = 0
    # The immutable form and job commit together. The cursor and notification
    # page then commit together, so worker restarts neither lose nor duplicate it.
    async for job in db.partner_agreement_notification_jobs.find({"status": "pending"}).sort("created_at", 1).limit(5):
        async with await db.client.start_session() as session, session.start_transaction():
            current = await db.partner_agreement_notification_jobs.find_one({"_id": job["_id"], "status": "pending"}, session=session)
            if not current:
                continue
            query = {"is_deleted": False}
            if current.get("last_partner_id"):
                query["_id"] = {"$gt": to_object_id(current["last_partner_id"])}
            partners = await db.referral_partners.find(query, {"user_id": 1}, session=session).sort("_id", 1).limit(100).to_list(100)
            for partner in partners:
                await notify(db, session, partner["user_id"], "Partner agreements require review", "The Owner published a new agreement configuration. Review and accept the current agreements before further referral activity.", str(partner["_id"]))
            await db.partner_agreement_notification_jobs.update_one({"_id": current["_id"], "last_partner_id": current.get("last_partner_id")}, {"$set": {"last_partner_id": str(partners[-1]["_id"]) if partners else current.get("last_partner_id"), "status": "completed" if len(partners) < 100 else "pending", "updated_at": utc_now()}}, session=session)
            delivered += len(partners)
    return delivered
