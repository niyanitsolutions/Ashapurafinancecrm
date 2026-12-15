"""Initialize assisted-customer credentials without replacing an existing PIN.

Call only after recording the exact assisted application/account relationship,
inside the same transaction. Missing DOB never produces a guessed credential.
"""

from datetime import date, datetime

from bson import ObjectId

from app.core.exceptions import ValidationError
from app.security.pin import hash_pin
from app.shared.audit_log import AuditLog
from app.utils.datetime import to_ist, utc_now


def birth_date(value):
    if value in (None, ""):
        return None
    try:
        if isinstance(value, datetime):
            result = to_ist(value).date()
        elif isinstance(value, date):
            result = value
        else:
            result = date.fromisoformat(value)
        if result > to_ist(utc_now()).date() or result.year < 1900:
            raise ValueError()
        return result
    except (TypeError, ValueError):
        raise ValidationError("Enter a valid customer date of birth, not in the future.") from None


async def initialize(db, user_id, customer_id, value, actor, application_id, *, dry_run=False):
    user = await db.users.find_one(
        {"_id": ObjectId(user_id), "role": "customer", "is_deleted": False, "status": "active"}
    )
    if not user:
        return "missing_account_linkage"
    if user.get("pin_hash"):
        return "existing_pin_preserved"
    application = await db.applications.find_one(
        {
            "_id": ObjectId(application_id),
            "user_id": user_id,
            "customer_id": customer_id,
            "is_deleted": False,
        }
    )
    customer = await db.customers.find_one(
        {"_id": ObjectId(customer_id), "user_id": user_id, "is_deleted": False}
    )
    if not application or not customer:
        return "missing_account_linkage"
    creator = (
        await db.users.find_one({"_id": ObjectId(user.get("created_by"))})
        if ObjectId.is_valid(user.get("created_by"))
        else None
    )
    attribution = application.get("partner_attribution") or {}
    staff = (
        application.get("submission_source") == "staff_assisted"
        and creator
        and creator.get("role") in {"owner", "employee"}
        and application.get("created_by") == user.get("created_by")
    )
    from app.features.referral_partner_management.finance import PartnerFinance

    partner = (
        attribution.get("origin") == "manual"
        and creator
        and creator.get("role") == "referral_partner"
        and application.get("created_by") == user.get("created_by")
        and await PartnerFinance(db).referral_attribution(application)
    )
    if not (staff or partner):
        return "uncertain_origin"
    dob = birth_date(value)
    if not dob:
        return "missing_dob"
    if dry_run:
        return "eligible"
    now = utc_now()
    changed = await db.users.update_one(
        {
            "_id": user["_id"],
            "role": "customer",
            "status": "active",
            "is_deleted": False,
            "pin_hash": None,
            "pin_epoch": user.get("pin_epoch"),
        },
        {
            "$set": {
                "pin_hash": hash_pin(str(dob.year)),
                "pin_updated_at": now,
                "must_change_password": False,
            },
            "$inc": {"pin_epoch": 1},
        },
    )
    if not changed.modified_count:
        return "concurrent_change"
    log = AuditLog(
        event_type="assisted_customer_pin_initialized",
        user_id=actor.require_id(),
        metadata={
            "customer_id": customer_id,
            "application_id": application_id,
            "origin": "employee" if staff else "partner",
        },
    )
    await db.audit_logs.insert_one(log.model_dump(by_alias=True, exclude={"id"}))
    return "initialized"
