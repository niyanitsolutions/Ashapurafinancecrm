"""Owner-controlled permanent portal closure; conservative retention, no cascades.

All related business records remain under their existing internal access controls.
Physical erasure is intentionally unavailable until a reviewed retention policy exists.
"""

import logging
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from pymongo.errors import OperationFailure

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.response import ApiResponse
from app.features.auth.models import User
from app.features.customer.dependencies import get_customer_service, require_customer, require_owner
from app.features.customer.service import CustomerService
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.features.reminders.models import Notification
from app.shared.audit_log import write_audit_log
from app.utils.datetime import utc_now

router = APIRouter(tags=["customer account deletion"])
Service = Annotated[CustomerService, Depends(get_customer_service)]
Owner = Annotated[User, Depends(require_owner)]
Customer = Annotated[User, Depends(require_customer)]
WARNING = "Closing this account permanently removes portal access. Profile, applications, documents, KYC, messages, financial and audit records are retained under existing internal access controls. No linked records or files are erased. Physical erasure requires a separately approved retention policy."


class Setting(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: StrictBool


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    confirmation: Literal["DELETE"]
    reason: str = Field(default="", max_length=2000)


class Review(Request):
    decision: Literal["approve", "reject"]
    version: int = Field(ge=1)


def oid(value):
    if not ObjectId.is_valid(value):
        raise ValidationError("Invalid account reference.")
    return ObjectId(value)


def public(row):
    return (
        {key: value for key, value in row.items() if key != "_id"} | {"id": str(row["_id"])}
        if row
        else None
    )


async def transaction(db, operation):
    # with_transaction retries write conflicts and uncertain commits. Unsupported
    # standalone deployments fail closed without falling back to partial writes.
    try:
        async with await db.client.start_session() as session:
            return await session.with_transaction(
                lambda current: operation(PartnerSessionDB(db, current))
            )
    except OperationFailure as error:
        if error.code in {20, 303}:
            raise ConflictError(
                "Account deletion actions require MongoDB transaction support. No account closure was applied."
            ) from None
        raise


async def audited_closure(db, operation, actor, user_id):
    try:
        return await transaction(db, operation)
    except Exception:
        # Failed transactions leave the original account/request retryable. Record
        # the failed outcome separately when the audit store remains available.
        try:
            await write_audit_log(
                db,
                event_type="customer_account_deletion_failed",
                user_id=actor.require_id(),
                metadata={
                    "customer_user_id": user_id,
                    "outcome": "failed_or_unconfirmed",
                    "retry_safe": True,
                },
            )
        except Exception:  # noqa: BLE001 - audit failure must preserve the original error
            logging.getLogger(__name__).error("Customer closure failed; audit store unavailable.")
        raise


async def account(db, user_id):
    user = await db.users.find_one(
        {
            "_id": oid(user_id),
            "role": "customer",
            "$or": [{"is_deleted": False}, {"account_deleted_at": {"$type": "date"}}],
        }
    )
    if not user:
        raise NotFoundError("Customer account not found.")
    return user


async def closure_blocker(db, user):
    if (user.get("employee_access") or {}).get("enabled"):
        return "Shared employee identity requires separate Owner review; nothing was changed."
    # Customer closure must never disable another role sharing this identity.
    for collection in ("employees", "referral_partners", "owner_profiles"):
        if await db[collection].find_one(
            {"user_id": str(user["_id"]), "is_deleted": False}, {"_id": 1}
        ):
            return "Shared identity requires separate Owner review; nothing was changed."
    return None


async def summary(db, user_id):
    user = await account(db, user_id)
    profile = await db.customers.find_one({"user_id": user_id})
    refs = [{"user_id": user_id}]
    if profile:
        refs.append({"customer_id": str(profile["_id"])})
    applications = await db.applications.find({"$or": refs}, {"_id": 1}).to_list(None)
    app_ids = [str(row["_id"]) for row in applications]
    refs += [{"application_id": {"$in": app_ids}}]
    workflows = await db.application_workflows.find({"$or": refs}, {"_id": 1}).to_list(None)
    case_ids = [str(row["_id"]) for row in workflows]
    leads = await db.leads.find({"$or": refs}, {"_id": 1}).to_list(None)
    lead_ids = [str(row["_id"]) for row in leads]
    refs += [
        {key: {"$in": case_ids}}
        for key in ("case_id", "loan_case_id", "insurance_case_id", "application_workflow_id")
    ]
    refs += [{"lead_id": {"$in": lead_ids}}, {"recipient_user_id": user_id}]
    linked = {"$or": refs}
    counts = {"applications": len(applications)}
    for name in (
        "application_documents",
        "application_workflows",
        "invoices",
        "payments",
        "loan_disbursements",
        "loan_repayments",
        "commission_entries",
        "insurance_payment_transactions",
        "customer_documents",
        "customer_kyc_documents",
        "notifications",
        "support_requests",
        "application_stage_history",
        "application_decisions",
    ):
        counts[name] = await db[name].count_documents(linked)
    return {
        "user_id": user_id,
        "customer_id": str(profile["_id"]) if profile else None,
        "name": profile.get("full_name", "Profile not yet submitted")
        if profile
        else "Profile not yet submitted",
        "mobile": user["mobile"],
        "account_deleted": bool(user.get("account_deleted_at")),
        "closure_blocked_reason": await closure_blocker(db, user),
        "retained_counts": counts,
        "retention_warning": WARNING,
    }


async def notify(db, user_id, title, message):
    item = Notification(
        recipient_user_id=user_id,
        notification_type="customer_account_deletion",
        category="security",
        title=title,
        message=message,
        entity_type="customer_account",
        entity_id=user_id,
    )
    await db.notifications.insert_one(item.model_dump(exclude={"id"}))


async def close(db, user_id, actor, reason):
    user = await account(db, user_id)
    if user.get("account_deleted_at"):
        return await summary(db, user_id)
    blocked = await closure_blocker(db, user)
    if blocked:
        raise ConflictError(blocked)
    now = utc_now()
    await db.users.update_one(
        {"_id": oid(user_id)},
        {
            "$set": {
                "status": "disabled",
                "is_deleted": True,
                "deleted_at": now,
                "deleted_by": actor.require_id(),
                "account_deleted_at": now,
                "account_deleted_by": actor.require_id(),
                "updated_at": now,
            },
            "$unset": {"pin_hash": "", "password_hash": ""},
            "$inc": {"pin_epoch": 1},
        },
    )
    await db.sessions.update_many(
        {"user_id": user_id, "status": {"$in": ["active", "rotated"]}},
        {
            "$set": {
                "status": "revoked",
                "logout_at": now,
                "end_reason": "customer_account_deleted",
                "updated_at": now,
            }
        },
    )
    await db.customers.update_many(
        {"user_id": user_id},
        {"$set": {"account_deleted_at": now, "status": "permanently_deleted", "updated_at": now}},
    )
    await write_audit_log(
        db,
        event_type="customer_account_deleted",
        user_id=actor.require_id(),
        metadata={
            "customer_user_id": user_id,
            "outcome": "portal_closed_records_retained",
            "reason": reason,
            "retention_policy": "retain_all_no_erasure",
        },
    )
    await notify(
        db,
        user_id,
        "Account deletion approved",
        "Your portal access has been permanently closed. Required records are retained.",
    )
    return await summary(db, user_id)


@router.get("/customer-account-deletion/settings")
async def get_settings(service: Service, actor: Owner):
    row = await service._db.company_settings.find_one(
        {"singleton_key": "default", "is_deleted": False}
    )
    return ApiResponse.ok(
        {"enabled": bool(row and row.get("allow_customer_deletion_requests", False))}
    )


@router.put("/customer-account-deletion/settings")
async def save_settings(body: Setting, service: Service, actor: Owner):
    async def apply(db):
        await db.company_settings.update_one(
            {"singleton_key": "default"},
            {
                "$set": {"allow_customer_deletion_requests": body.enabled, "updated_at": utc_now()},
                "$setOnInsert": {
                    "company_name": "Ashapura Financial Services",
                    "is_deleted": False,
                },
                "$inc": {"customer_deletion_revision": 1},
            },
            upsert=True,
        )
        await write_audit_log(
            db,
            event_type="customer_deletion_setting_changed",
            user_id=actor.require_id(),
            metadata={"enabled": body.enabled},
        )
        return {"enabled": body.enabled}

    return ApiResponse.ok(await transaction(service._db, apply))


@router.get("/me/account-deletion")
async def own_request(service: Service, actor: Customer):
    row = await service._db.company_settings.find_one(
        {"singleton_key": "default", "is_deleted": False}
    )
    request = await service._db.customer_account_deletion_requests.find_one(
        {"_id": actor.require_id()}
    )
    return ApiResponse.ok(
        {
            "enabled": bool(row and row.get("allow_customer_deletion_requests", False)),
            "request": public(request),
        }
    )


@router.post("/me/account-deletion")
async def submit_request(body: Request, service: Service, actor: Customer):
    async def apply(db):
        # Serialize requests with both setting changes and identity closure.
        setting = await db.company_settings.update_one(
            {
                "singleton_key": "default",
                "is_deleted": False,
                "allow_customer_deletion_requests": True,
            },
            {"$inc": {"customer_deletion_revision": 1}},
        )
        if not setting.matched_count:
            raise ForbiddenError("Account deletion requests are disabled.")
        user = await account(db, actor.require_id())
        if user.get("account_deleted_at") or user["status"] != "active":
            raise ForbiddenError("Customer account is not active.")
        await db.users.update_one({"_id": user["_id"]}, {"$inc": {"customer_deletion_revision": 1}})
        previous = await db.customer_account_deletion_requests.find_one({"_id": actor.require_id()})
        if previous and previous["status"] == "Pending":
            return public(previous)
        now = utc_now()
        details = await summary(db, actor.require_id())
        await db.customer_account_deletion_requests.update_one(
            {"_id": actor.require_id()},
            {
                "$set": {
                    "user_id": actor.require_id(),
                    "name": details["name"],
                    "mobile": details["mobile"],
                    "reason": body.reason,
                    "status": "Pending",
                    "requested_at": now,
                    "review_notes": "",
                    "reviewed_at": None,
                },
                "$unset": {"bin_entry_id": ""},
                "$inc": {"version": 1},
                "$push": {
                    "history": {
                        "status": "Pending",
                        "actor": actor.require_id(),
                        "at": now,
                        "reason": body.reason,
                    }
                },
            },
            upsert=True,
        )
        await write_audit_log(
            db,
            event_type="customer_account_deletion_requested",
            user_id=actor.require_id(),
            metadata={"customer_user_id": actor.require_id()},
        )
        return public(
            await db.customer_account_deletion_requests.find_one({"_id": actor.require_id()})
        )

    return ApiResponse.ok(await transaction(service._db, apply))


@router.get("/customer-account-deletion/requests")
async def requests(
    service: Service,
    actor: Owner,
    page: int = Query(1, ge=1),
    status: Literal["Pending", "Rejected", "Completed"] | None = None,
):
    query = {"status": status} if status else {}
    rows = (
        await service._db.customer_account_deletion_requests.find(query)
        .sort("requested_at", -1)
        .skip((page - 1) * 20)
        .limit(20)
        .to_list(20)
    )
    return ApiResponse.ok(
        {
            "items": [public(row) for row in rows],
            "total": await service._db.customer_account_deletion_requests.count_documents(query),
        }
    )


@router.get("/customer-account-deletion/accounts/{user_id}")
async def preview(user_id: str, service: Service, actor: Owner):
    return ApiResponse.ok(await summary(service._db, user_id))


@router.get("/customers/{customer_id}/account-deletion")
async def customer_preview(customer_id: str, service: Service, actor: Owner):
    profile = await service._db.customers.find_one({"_id": oid(customer_id)})
    if not profile:
        raise NotFoundError("Customer not found.")
    return ApiResponse.ok(await summary(service._db, profile["user_id"]))


@router.post("/customer-account-deletion/accounts/{user_id}")
async def permanent_delete(user_id: str, body: Request, service: Service, actor: Owner):
    async def apply(db):
        result = await close(db, user_id, actor, body.reason)
        now = utc_now()
        await db.customer_account_deletion_requests.update_one(
            {"_id": user_id, "status": "Pending"},
            {
                "$set": {
                    "status": "Completed",
                    "review_notes": body.reason,
                    "reviewed_at": now,
                    "reviewed_by": actor.require_id(),
                },
                "$inc": {"version": 1},
                "$push": {
                    "history": {"status": "Completed", "actor": actor.require_id(), "at": now}
                },
            },
        )
        return result

    return ApiResponse.ok(await audited_closure(service._db, apply, actor, user_id))


@router.post("/customer-account-deletion/requests/{user_id}/review")
async def review(user_id: str, body: Review, service: Service, actor: Owner):
    oid(user_id)
    if body.decision == "reject" and not body.reason.strip():
        raise ValidationError("A rejection reason is required.")

    async def apply(db):
        current = await db.customer_account_deletion_requests.find_one({"_id": user_id})
        if not current or current["status"] != "Pending" or current["version"] != body.version:
            raise ConflictError("This request has already changed. Reload before reviewing.")
        if body.decision == "approve":
            from app.features.customer.registered_accounts import move
            entry = await move(db, user_id, actor, complete_request=False)
            await notify(db, user_id, "Account moved to Bin", "Your account and eligible applications are recoverable in Bin for 30 days, subject to existing retention rules.")
            await db.customer_account_deletion_requests.update_one({"_id": user_id}, {"$set": {"bin_entry_id": str(entry["_id"])}})
        else:
            await account(db, user_id)
            await notify(db, user_id, "Account deletion request rejected", body.reason)
        now = utc_now()
        state = "Completed" if body.decision == "approve" else "Rejected"
        await db.customer_account_deletion_requests.update_one(
            {"_id": user_id, "version": body.version},
            {
                "$set": {
                    "status": state,
                    "review_notes": body.reason,
                    "reviewed_at": now,
                    "reviewed_by": actor.require_id(),
                },
                "$inc": {"version": 1},
                "$push": {
                    "history": {
                        "status": state,
                        "actor": actor.require_id(),
                        "at": now,
                        "notes": body.reason,
                    }
                },
            },
        )
        await write_audit_log(
            db,
            event_type="customer_account_deletion_reviewed",
            user_id=actor.require_id(),
            metadata={"customer_user_id": user_id, "outcome": state},
        )
        return public(await db.customer_account_deletion_requests.find_one({"_id": user_id}))

    return ApiResponse.ok(await audited_closure(service._db, apply, actor, user_id))
