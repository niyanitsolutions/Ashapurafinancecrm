"""Refresh rows remain the authority; a family is one human login session."""

from datetime import datetime, timedelta
from typing import Any

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.core.exceptions import UnauthorizedError
from app.utils.datetime import ensure_utc, to_ist, utc_now

IDLE_TIMEOUT = timedelta(minutes=10)


async def ensure_summary(db: AsyncIOMotorDatabase[Any], user_id: str, now: datetime) -> str:
    day = to_ist(now).date().isoformat()
    key = f"{user_id}:{day}"
    try:
        await db.attendance_days.update_one(
            {"_id": key},
            {
                "$setOnInsert": {
                    "user_id": user_id,
                    "date": day,
                    "created_at": utc_now(),
                }
            },
            upsert=True,
        )
    except DuplicateKeyError:
        existing = await db.attendance_days.find_one({"user_id": user_id, "date": day}, {"_id": 1})
        if existing:
            return str(existing["_id"])
        raise
    return key


async def ensure_summary_range(
    db: AsyncIOMotorDatabase[Any], user_id: str, login: datetime, finish: datetime
) -> None:
    from app.features.daily_operations.calendar import day_segments

    if ensure_utc(login) == ensure_utc(finish):
        await ensure_summary(db, user_id, login)
        return
    for _, start, _ in day_segments(login, finish):
        await ensure_summary(db, user_id, start)


async def expire_sessions(db: AsyncIOMotorDatabase[Any], limit: int = 500) -> int:
    now = utc_now()
    count = 0
    async for doc in (
        db.sessions.find(
            {
                "status": "active",
                "is_deleted": False,
                "last_activity_at": {"$lte": now - IDLE_TIMEOUT},
            }
        )
        .sort("last_activity_at", 1)
        .limit(limit)
    ):
        end = ensure_utc(doc["last_activity_at"]) + IDLE_TIMEOUT
        await ensure_summary_range(db, doc["user_id"], doc["last_activity_at"], end)
        result = await db.sessions.update_one(
            {"_id": doc["_id"], "status": "active", "last_activity_at": doc["last_activity_at"]},
            {
                "$set": {
                    "status": "logged_out",
                    "logout_at": end,
                    "end_reason": "inactivity_timeout",
                    "updated_at": now,
                },
                "$inc": {"version": 1},
                "$push": {
                    "lifecycle_history": {
                        "at": now,
                        "from_status": "active",
                        "to_status": "logged_out",
                        "source": "automatic",
                        "end_reason": "inactivity_timeout",
                        "end_at": end,
                    }
                },
            },
        )
        count += result.modified_count
    async for receipt in db.sessions.find(
        {
            "login_at": {"$lt": now - timedelta(minutes=2)},
            "login_response_encrypted": {"$exists": True},
        },
        {"_id": 1},
    ).limit(limit):
        await db.sessions.update_one(
            {"_id": receipt["_id"]}, {"$unset": {"login_response_encrypted": ""}}
        )
    return count


async def validate_family(
    db: AsyncIOMotorDatabase[Any],
    user_id: str,
    family_id: str,
    *,
    activity: bool = False,
) -> dict[str, Any]:
    now = utc_now()
    if await db.sessions.find_one(
        {
            "user_id": user_id,
            "family_id": family_id,
            "status": {"$in": ["revoked", "logged_out"]},
            "is_deleted": False,
        },
        {"_id": 1},
    ):
        raise UnauthorizedError("Session expired or revoked. Please login again.")
    query = {
        "user_id": user_id,
        "family_id": family_id,
        "status": "active",
        "is_deleted": False,
        "last_activity_at": {"$gt": now - IDLE_TIMEOUT},
    }
    if activity:
        doc = await db.sessions.find_one_and_update(
            query,
            {"$max": {"last_activity_at": now}},
            return_document=ReturnDocument.AFTER,
        )
    else:
        doc = await db.sessions.find_one(query)
    if not doc:
        # Finalize only this family. Never let an expired family extend another device.
        async for stale in db.sessions.find(
            {"user_id": user_id, "family_id": family_id, "status": "active", "is_deleted": False}
        ):
            await ensure_summary_range(
                db,
                user_id,
                stale["last_activity_at"],
                ensure_utc(stale["last_activity_at"]) + IDLE_TIMEOUT,
            )
            await db.sessions.update_one(
                {
                    "_id": stale["_id"],
                    "status": "active",
                    "last_activity_at": stale["last_activity_at"],
                },
                {
                    "$set": {
                        "status": "logged_out",
                        "end_reason": "inactivity_timeout",
                        "logout_at": ensure_utc(stale["last_activity_at"]) + IDLE_TIMEOUT,
                        "updated_at": now,
                    },
                    "$inc": {"version": 1},
                    "$push": {
                        "lifecycle_history": {
                            "at": now,
                            "from_status": "active",
                            "to_status": "logged_out",
                            "source": "automatic",
                            "end_reason": "inactivity_timeout",
                        }
                    },
                },
            )
        raise UnauthorizedError("Session expired or revoked. Please login again.")
    from bson import ObjectId
    user = await db.users.find_one({"_id": ObjectId(user_id)}) if ObjectId.is_valid(user_id) else None
    employee_session = doc.get("active_role") == "employee" or (
        doc.get("active_role") is None and user and user.get("role") == "employee"
    )
    separate_employee_credential = bool(user and employee_session and (
        user.get("customer_pin_access") or user.get("employee_access")
    ))
    if user and not separate_employee_credential and doc.get("auth_epoch", 0) != user.get("pin_epoch", 0):
        raise UnauthorizedError("PIN changed. Please log in again.")
    await ensure_summary(db, user_id, now)
    return dict(doc)
