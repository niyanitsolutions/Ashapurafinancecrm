"""Registered login identities and recoverable account batches in the existing Bin."""

import re
from typing import Annotated, Literal

from bson import ObjectId
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pymongo.errors import DuplicateKeyError

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.core.response import ApiResponse
from app.features.auth.models import User
from app.features.auth.repository import UserRepository
from app.features.bin.constants import RETENTION_DAYS
from app.features.bin.models import BinEntry
from app.features.customer.account_deletion import closure_blocker, oid, transaction
from app.features.customer.dependencies import get_customer_service, require_owner
from app.features.customer.schemas import CompleteProfileRequest
from app.features.customer.service import CustomerService
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.shared.audit_log import write_audit_log
from app.utils.datetime import add_days, utc_now
from app.utils.helpers import to_object_id

router = APIRouter(prefix="/registered-customers", tags=["registered customers"])
Service = Annotated[CustomerService, Depends(get_customer_service)]
Owner = Annotated[User, Depends(require_owner)]
KEY = "registered_customers"
FIELDS = ("is_deleted", "status", "deleted_at", "deleted_by", "account_bin_batch")


class Confirm(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: Literal["DELETE"]


class Create(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str = Field(min_length=1, max_length=200)
    mobile: str = Field(pattern=r"^[6-9][0-9]{9}$")
    email: EmailStr | None = None


def owner_only(actor):
    if actor.role != "owner":
        raise ForbiddenError("Owner access is required.")


def has_kyc(value):
    if isinstance(value, dict):
        return any(
            (re.search(r"(^|_)(pan|aadhaar|aadhar|kyc)(_|$)", key, re.IGNORECASE) and bool(item))
            or has_kyc(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(has_kyc(item) for item in value)
    return False


async def install(db):
    from app.features.dashboard.models import NavItem

    item = NavItem(
        key=KEY,
        label="Registered Customers",
        route="/registered-customers",
        icon="user",
        order=21,
        owner_only=True,
    )
    await db.nav_items.update_one(
        {"key": KEY}, {"$setOnInsert": item.model_dump(exclude={"id"})}, upsert=True
    )
    await db.bin_entries.create_index(
        [("resource_key", 1), ("document_id", 1)],
        unique=True,
        partialFilterExpression={"resource_key": KEY, "restored_at": None, "purged_at": None},
        name="one_active_registered_account_bin",
    )


async def identity(db, uid):
    row = await db.users.find_one({"_id": oid(uid), "role": "customer"})
    if not row:
        raise NotFoundError("Registered customer account not found.")
    return row


async def linked(db, user):
    uid = str(user["_id"])
    profile = await db.customers.find_one({"user_id": uid})
    refs = [{"user_id": uid}]
    if profile:
        refs.append({"customer_id": str(profile["_id"])})
    apps = await db.applications.find({"$or": refs}).to_list(None)
    if any(app.get("user_id") not in (None, uid) for app in apps):
        raise ConflictError("Ambiguous application ownership requires review; nothing was changed.")
    return profile, apps


async def impact(db, uid):
    user = await identity(db, uid)
    profile, apps = await linked(db, user)
    movable, retained = [], []
    for app in apps:
        if app.get("is_deleted"):
            continue
        # Processing/financial cases remain readable internally. They are not
        # silently erased or hidden by an account-only lifecycle operation.
        if (
            app.get("status") != "draft"
            or app.get("partner_attribution")
            or app.get("partner_attribution_history")
            or await db.application_workflows.find_one(
                {"application_id": str(app["_id"])}, {"_id": 1}
            )
        ):
            retained.append(str(app["_id"]))
        else:
            movable.append(app)
    return user, profile, apps, movable, retained


async def application_overview(db, user, apps):
    """Deletion state is independent of business status; include historical Bin rows."""
    rows = []
    for app in apps:
        aid = str(app["_id"])
        status = app.get("status")
        if app.get("is_deleted"):
            historical = await db.bin_entries.find_one(
                {
                    "resource_key": "applications",
                    "document_id": aid,
                    "restored_at": None,
                    "purged_at": None,
                }
            )
            if historical:
                status = historical.get("original_status")
            elif app.get("account_bin_batch"):
                parent = await db.bin_entries.find_one({"_id": oid(app["account_bin_batch"])})
                if parent:
                    member = next(
                        (
                            m
                            for m in parent.get("account_members", [])
                            if m["collection"] == "applications" and m["id"] == aid
                        ),
                        {},
                    )
                    status = member.get("prior", {}).get("status", status)
        product = (
            await db.loan_products.find_one({"_id": oid(app["product_id"])})
            if app.get("product_id")
            else None
        )
        workflow = await db.application_workflows.find_one({"application_id": aid})
        business_status = str((workflow or {}).get("current_status") or status).lower()
        reason = None
        if status != "draft":
            reason = f"applications/{aid}: status {status} requires processing/retention review"
        if (
            app.get("partner_attribution")
            or app.get("partner_attribution_history")
            or app.get("pending_profile")
            or has_kyc(app.get("form_data", {}))
        ):
            reason = (
                f"applications/{aid}: profile, KYC or partner evidence requires retention review"
            )
        for collection in (
            "application_workflows",
            "loan_disbursements",
            "loan_repayments",
            "payments",
            "invoices",
            "commission_entries",
            "application_documents",
        ):
            dependency = await db[collection].find_one({"application_id": aid})
            if dependency:
                reason = f"{collection}/{dependency['_id']}: linked to applications/{aid}; financial/document retention review required"
                break
        rows.append(
            {
                "id": aid,
                "code": app.get("application_code", aid),
                "product": (product or {}).get("name")
                or (product or {}).get("product_name")
                or app.get("product_id")
                or "Not specified",
                "status": status,
                "business_status": business_status,
                "deleted": bool(app.get("is_deleted")),
                "protected_reason": reason,
            }
        )
    counts = {
        "total": len(rows),
        "active": sum(not r["deleted"] for r in rows),
        "previously_deleted": sum(r["deleted"] for r in rows),
        "protected": sum(bool(r["protected_reason"]) for r in rows),
    }
    for status in ("draft", "submitted", "rejected", "approved", "disbursed"):
        counts[status] = sum(r["business_status"] == status for r in rows)
    return {"applications": rows, "counts": counts}


async def permanent_preview(db, entry_id):
    entry = await db.bin_entries.find_one({"_id": oid(entry_id), "resource_key": KEY})
    if not entry or entry.get("purged_at") or entry.get("restored_at"):
        raise ConflictError("Account is no longer available for permanent deletion.")
    user = await identity(db, entry["document_id"])
    _, apps = await linked(db, user)
    overview = await application_overview(db, user, apps)
    blockers = []
    try:
        await prepare_erasure(db, entry, utc_now())
    except (ValidationError, ConflictError) as error:
        blockers.extend((error.details or {}).get("protected_records", [error.message]))
    return {
        "name": entry.get("record_summary"),
        "mobile": user["mobile"],
        **overview,
        "eligible_applications": sum(not r["protected_reason"] for r in overview["applications"]),
        "protected_records": blockers,
        "protected_record_count": len(
            {reason.split(":", 1)[0].split(" requires", 1)[0] for reason in blockers}
        ),
        "mobile_release_permitted": not blockers,
        "identity_erasure_permitted": not blockers,
    }


async def move_inside(db, uid, actor, *, complete_request=True):
    user = await identity(db, uid)
    if user.get("account_bin_batch"):
        entry = await db.bin_entries.find_one(
            {"_id": oid(user["account_bin_batch"]), "purged_at": None, "restored_at": None}
        )
        if entry:
            return entry
        raise ConflictError("Account batch requires integrity review.")
    if user.get("is_deleted") or user.get("account_deleted_at"):
        raise ConflictError(
            "A permanently closed or previously deleted identity cannot enter recoverable Bin."
        )
    blocked = await closure_blocker(db, user)
    if blocked:
        raise ConflictError(blocked)
    user, profile, _apps, movable, retained = await impact(db, uid)
    overview = await application_overview(db, user, _apps)
    now = utc_now()
    batch = ObjectId()
    bid = str(batch)
    owner = await db.owner_profiles.find_one({"user_id": actor.require_id()})
    entry = BinEntry(
        resource_key=KEY,
        target_collection="users",
        document_id=uid,
        module_label="Registered Customers",
        record_code=profile.get("customer_code") if profile else None,
        record_summary=profile.get("full_name")
        if profile
        else user.get("full_name", "Profile not submitted"),
        original_status=user.get("status"),
        deleted_by=actor.require_id(),
        deleted_by_name=(owner or {}).get("full_name") or actor.mobile,
        deleted_at=now,
        purge_at=add_days(now, RETENTION_DAYS),
        created_by=actor.require_id(),
    )
    members = []

    async def archive(collection, row, status, soft=True):
        prior = {key: row[key] for key in FIELDS if key in row}
        expected = {"is_deleted": soft, "status": status, "account_bin_batch": bid}
        result = await db[collection].update_one(
            {"_id": row["_id"], "account_bin_batch": None},
            {
                "$set": expected | {"deleted_at": now, "deleted_by": actor.require_id()},
                "$inc": {"version": 1},
            },
        )
        if not result.matched_count:
            raise ConflictError("A linked record changed; reload and retry.")
        members.append(
            {"collection": collection, "id": str(row["_id"]), "prior": prior, "expected": expected}
        )

    await archive("users", user, "disabled")
    # Keep profile IDs readable by retained internal financial/workflow records.
    if profile and not profile.get("is_deleted"):
        await archive("customers", profile, "in_bin", soft=False)
    for app in movable:
        await archive("applications", app, "deleted")
        async for doc in db.application_documents.find(
            {"application_id": str(app["_id"]), "is_deleted": False}
        ):
            await archive("application_documents", doc, "deleted")
    await db.users.update_one({"_id": user["_id"]}, {"$inc": {"pin_epoch": 1}})
    await db.sessions.update_many(
        {"user_id": uid, "status": {"$in": ["active", "rotated"]}},
        {"$set": {"status": "revoked", "end_reason": "registered_customer_bin", "logout_at": now}},
    )
    payload = entry.model_dump(exclude={"id"}) | {
        "_id": batch,
        "account_members": members,
        "registered_mobile": user["mobile"],
        "linked_applications": len(movable),
        "retained_applications": len(retained),
        "retained_application_ids": retained,
        "batch_version": 1,
        "application_overview": overview,
    }
    await db.bin_entries.insert_one(payload)
    if complete_request:
        await db.customer_account_deletion_requests.update_one(
            {"_id": uid, "status": "Pending"},
            {
                "$set": {
                    "status": "Completed",
                    "bin_entry_id": bid,
                    "reviewed_at": now,
                    "reviewed_by": actor.require_id(),
                    "review_notes": "Moved to Bin by Owner.",
                },
                "$inc": {"version": 1},
                "$push": {
                    "history": {
                        "status": "Completed",
                        "actor": actor.require_id(),
                        "at": now,
                        "bin_entry_id": bid,
                    }
                },
            },
        )

    await write_audit_log(
        db,
        event_type="registered_customer_moved_to_bin",
        user_id=actor.require_id(),
        metadata={
            "customer_user_id": uid,
            "bin_entry_id": bid,
            "applications_moved": len(movable),
            "applications_retained": len(retained),
        },
    )
    return payload


async def move(db, uid, actor, *, complete_request=True):
    owner_only(actor)
    if isinstance(db, PartnerSessionDB):
        return await move_inside(db, uid, actor, complete_request=complete_request)
    return await transaction(
        db, lambda bound: move_inside(bound, uid, actor, complete_request=complete_request)
    )


async def restore(db, entry_id, actor):
    owner_only(actor)

    async def apply(bound):
        entry = await bound.bin_entries.find_one({"_id": oid(entry_id), "resource_key": KEY})
        if not entry:
            raise NotFoundError("Account Bin entry not found.")
        if entry.get("purged_at"):
            raise ConflictError("This account was permanently deleted.")
        if entry.get("restored_at"):
            return entry
        if utc_now() >= entry["purge_at"]:
            raise ConflictError(
                "The account retention period has expired; Owner review is required."
            )
        for member in entry["account_members"]:
            row = await bound[member["collection"]].find_one({"_id": oid(member["id"])})
            if not row or any(row.get(k) != v for k, v in member["expected"].items()):
                raise ConflictError("A batch member changed; nothing was restored.")
            if member["collection"] == "users" and (
                row.get("account_deleted_at") or await closure_blocker(bound, row)
            ):
                raise ConflictError("Identity is no longer eligible for login restoration.")
            prior = member["prior"]
            await bound[member["collection"]].update_one(
                {"_id": row["_id"], "account_bin_batch": entry_id},
                {
                    "$set": prior,
                    "$unset": {key: "" for key in FIELDS if key not in prior},
                    "$inc": {"version": 1},
                },
            )
        now = utc_now()
        await bound.bin_entries.update_one(
            {"_id": entry["_id"]},
            {
                "$set": {"restored_at": now, "restored_by": actor.require_id()},
                "$inc": {"batch_version": 1},
            },
        )
        await write_audit_log(
            bound,
            event_type="registered_customer_restored",
            user_id=actor.require_id(),
            metadata={"bin_entry_id": entry_id, "customer_user_id": entry["document_id"]},
        )
        return await bound.bin_entries.find_one({"_id": entry["_id"]})

    return await transaction(db, apply)


async def prepare_erasure(bound, entry, now):
    """One read-only eligibility plan, shared by preview and transactional execution."""
    members = entry["account_members"]
    uid = entry["document_id"]
    user = await identity(bound, uid)
    if reason := await closure_blocker(bound, user):
        raise ValidationError(f"users/{uid}: {reason}")
    for name in ("employees", "referral_partners", "owner_profiles"):
        if shared := await bound[name].find_one({"user_id": uid}, {"_id": 1}):
            raise ValidationError(
                f"{name}/{shared['_id']}: historical shared identity requires retention review."
            )
    profile, apps = await linked(bound, user)
    member_keys = {(item["collection"], item["id"]) for item in members}
    if await bound.customers.count_documents({"user_id": uid}) > 1:
        raise ValidationError("Conflicting customer profiles require retention review.")
    if profile and ("customers", str(profile["_id"])) not in member_keys:
        raise ValidationError(
            "Profile outside this deletion batch requires separate retention review."
        )
    external_entries = []
    members = list(members)
    for app in apps:
        if ("applications", str(app["_id"])) in member_keys:
            continue
        aid = str(app["_id"])
        if not app.get("is_deleted"):
            raise ValidationError(
                f"applications/{aid}: active application outside this batch requires review; mobile remains reserved."
            )
        previous = await bound.bin_entries.find(
            {
                "resource_key": "applications",
                "document_id": aid,
                "target_collection": "applications",
                "restored_at": None,
                "purged_at": None,
            }
        ).to_list(2)
        if len(previous) != 1 or app.get("account_bin_batch"):
            raise ValidationError(
                f"applications/{aid}: missing, ambiguous or conflicting historical Bin ownership; mobile remains reserved."
            )
        previous = previous[0]
        members.append(
            {
                "collection": "applications",
                "id": aid,
                "prior": {"status": previous.get("original_status")},
                "expected": {
                    "is_deleted": True,
                    "status": app.get("status"),
                    "account_bin_batch": None,
                },
                "external_bin_id": previous["_id"],
            }
        )
        external_entries.append(previous)

    blockers = []
    refs = [{"user_id": uid}, {"application_id": {"$in": [str(app["_id"]) for app in apps]}}]
    if profile:
        refs.append({"customer_id": str(profile["_id"])})
    # Reuse the existing Bin's conservative dependency boundary. Unknown
    # account-level document/KYC erasure has no approved policy in this project.
    for name in (
        "application_workflows",
        "leads",
        "invoices",
        "payments",
        "loan_disbursements",
        "loan_repayments",
        "commission_entries",
        "insurance_payment_transactions",
        "daily_follow_ups",
        "daily_progress_entries",
        "partner_kyc_documents",
        "partner_kyc_submissions",
        "customer_documents",
        "customer_kyc_documents",
        "application_documents",
    ):
        for dependency in await bound[name].find({"$or": refs}, {"_id": 1}).to_list(None):
            blockers.append(
                f"{name}/{dependency['_id']} requires financial/document retention review; no records erased and mobile remains reserved."
            )
    if profile and any(
        profile.get(key) for key in ("pan_number_encrypted", "aadhaar_number_encrypted")
    ):
        blockers.append(
            f"customers/{profile['_id']}: KYC profile evidence has no approved erasure policy; account retained."
        )
    from app.shared.customer_identity import mobile_match_pattern

    phone = {"$regex": mobile_match_pattern(user["mobile"])}
    for other in await bound.users.find(
        {"mobile": phone, "_id": {"$ne": user["_id"]}}, {"_id": 1}
    ).to_list(None):
        blockers.append(
            f"users/{other['_id']}: separate same-mobile identity still reserves this number."
        )
    for other in await bound.customers.find(
        {"mobile": phone, "user_id": {"$ne": uid}}, {"_id": 1}
    ).to_list(None):
        blockers.append(
            f"customers/{other['_id']}: separate same-mobile profile still reserves this number."
        )
    for lead in await bound.leads.find({"mobile": phone}, {"_id": 1}).to_list(None):
        blockers.append(
            f"leads/{lead['_id']}: historical same-mobile lead requires identity/retention review before reuse."
        )
    for name in ("communication_history", "communication_queue", "messages", "customer_notes"):
        query = {
            "$or": refs
            + [
                {
                    "recipient": {
                        "$in": [
                            uid,
                            user["mobile"],
                            "91" + user["mobile"],
                            "+91" + user["mobile"],
                        ]
                    }
                }
            ]
        }
        for other in await bound[name].find(query, {"_id": 1}).to_list(None):
            blockers.append(
                f"{name}/{other['_id']}: retention review required before mobile reuse."
            )
    for member in members:
        row = await bound[member["collection"]].find_one({"_id": oid(member["id"])})
        if not row or any(row.get(k) != v for k, v in member["expected"].items()):
            raise ConflictError(
                f"{member['collection']}/{member['id']}: batch integrity changed; no records erased."
            )
        if (
            any(
                row.get(key)
                for key in (
                    "s3_key",
                    "file_s3_key",
                    "photo_s3_key",
                    "converted_from_lead_id",
                    "lead_id",
                    "exam_fee_paid",
                )
            )
            or (row.get("loan_details") or {}).get("disbursed_amount")
            or (row.get("insurance_details") or {}).get("amount_paid")
        ):
            blockers.append(
                f"{member['collection']}/{member['id']}: embedded document/financial/source evidence requires retention review."
            )
        if row.get("retention_hold") or (
            row.get("retention_until") and row["retention_until"] > now
        ):
            blockers.append(
                f"{member['collection']}/{member['id']}: retention hold; mobile remains reserved."
            )
        if member["collection"] == "applications" and (
            row.get("pending_profile")
            or member["prior"].get("status") != "draft"
            or row.get("partner_attribution")
            or row.get("partner_attribution_history")
            or has_kyc(row.get("form_data", {}))
        ):
            blockers.append(
                f"applications/{member['id']}: original status {member['prior'].get('status')} or profile/attribution evidence requires retention review; mobile remains reserved."
            )
    if blockers:
        raise ValidationError(
            "Permanent identity erasure blocked: " + "; ".join(blockers),
            details={"protected_records": blockers},
        )
    return members, external_entries, apps


async def purge(db, entry_id, actor=None, now=None):
    if actor is not None:
        owner_only(actor)
    now = now or utc_now()

    async def apply(bound):
        entry = await bound.bin_entries.find_one({"_id": oid(entry_id), "resource_key": KEY})
        if not entry:
            raise NotFoundError("Account Bin entry not found.")
        if entry.get("purged_at"):
            return
        if entry.get("restored_at"):
            raise ConflictError("Restored accounts cannot be purged.")
        if actor is None and now < entry["purge_at"]:
            raise ConflictError("Retention has not expired.")
        members, external_entries, apps = await prepare_erasure(bound, entry, now)
        if actor is None and any(previous["purge_at"] > now for previous in external_entries):
            raise ConflictError("A linked application Bin retention period has not expired.")
        for member in reversed(members):
            removed = await bound[member["collection"]].delete_one(
                {"_id": oid(member["id"]), **member["expected"]}
            )
            if removed.deleted_count != 1:
                raise ConflictError("A linked record changed; nothing was erased.")
        for previous in external_entries:
            updated = await bound.bin_entries.update_one(
                {"_id": previous["_id"], "restored_at": None, "purged_at": None},
                {"$set": {"purged_at": now, "purged_by_account_batch": entry_id}},
            )
            if not updated.matched_count:
                raise ConflictError("Historical application Bin entry changed; retry.")
        await bound.bin_entries.update_one(
            {"_id": entry["_id"]},
            {
                "$set": {
                    "purged_at": now,
                    "purge_outcome": "eligible_batch_erased_mobile_released",
                    "erased_applications": len(apps),
                    "erased_external_bin_entries": [str(row["_id"]) for row in external_entries],
                },
                "$inc": {"batch_version": 1},
            },
        )
        await write_audit_log(
            bound,
            event_type="registered_customer_purged",
            user_id=actor.require_id() if actor else None,
            metadata={
                "bin_entry_id": entry_id,
                "customer_user_id": entry["document_id"],
                "outcome": "eligible_batch_erased_mobile_released",
                "erased_applications": len(apps),
                "external_bin_entries": [str(row["_id"]) for row in external_entries],
            },
        )

    try:
        await transaction(db, apply)
    except Exception:
        try:
            await write_audit_log(
                db,
                event_type="registered_customer_purge_deferred",
                user_id=actor.require_id() if actor else None,
                metadata={
                    "bin_entry_id": entry_id,
                    "outcome": "retained_or_unconfirmed",
                    "mobile_release_confirmed": False,
                },
            )
        except Exception:  # noqa: BLE001 - preserve the original failure if auditing is unavailable
            import logging

            logging.getLogger(__name__).error(
                "Registered account purge failed; audit storage unavailable."
            )
        raise
    completed = await db.bin_entries.find_one({"_id": oid(entry_id)})
    return {
        "purged": True,
        "files_pending": 0,
        "mobile_released": True,
        "identity_erased": True,
        "erased_applications": completed.get("erased_applications", 0),
        "protected_records_retained": 0,
    }


@router.get("")
async def listing(
    service: Service,
    actor: Owner,
    search: str = "",
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
):
    pipeline = [
        {
            "$match": {
                "role": "customer",
                "is_deleted": False,
                "account_deleted_at": None,
                "account_bin_batch": None,
            }
        },
        {"$set": {"uid": {"$toString": "$_id"}}},
        {
            "$lookup": {
                "from": "customers",
                "localField": "uid",
                "foreignField": "user_id",
                "as": "profiles",
            }
        },
        {"$set": {"profile": {"$arrayElemAt": ["$profiles", 0]}}},
    ]
    if search:
        regex = {"$regex": re.escape(search), "$options": "i"}
        pipeline.append(
            {
                "$match": {
                    "$or": [
                        {key: regex}
                        for key in ("profile.full_name", "profile.customer_code", "mobile", "uid")
                    ]
                }
            }
        )
    counts = await service._db.users.aggregate(pipeline + [{"$count": "total"}]).to_list(1)
    rows = await service._db.users.aggregate(
        pipeline
        + [
            {"$sort": {"created_at": -1, "_id": -1}},
            {"$skip": (page - 1) * page_size},
            {"$limit": page_size},
        ]
    ).to_list(page_size)
    result = []
    for user in rows:
        profile = user.get("profile") or {}
        primary_employee_id = None
        assignment_review_required = False
        if profile:
            from app.features.customer.ownership import CustomerOwnership

            try:
                _, primary_employee_id = await CustomerOwnership(service._db).inspect(str(profile["_id"]))
            except ConflictError:
                assignment_review_required = True
        else:
            from app.features.customer.registration_ownership import RegistrationOwnership

            try:
                _, primary_employee_id = await RegistrationOwnership(service._db).inspect(user["uid"])
            except ConflictError:
                assignment_review_required = True
        employee = await service._db.employees.find_one({"_id": to_object_id(primary_employee_id)}, {"display_name": 1}) if primary_employee_id else None
        refs = [{"user_id": user["uid"]}]
        if profile:
            refs.append({"customer_id": str(profile["_id"])})
        scope = {"$or": refs}
        result.append(
            {
                "user_id": user["uid"],
                "customer_id": str(profile["_id"]) if profile else None,
                "customer_code": profile.get("customer_code"),
                "primary_employee_id": primary_employee_id,
                "primary_employee_name": (employee or {}).get("display_name"),
                "assignment_version": profile.get("assignment_version", 0),
                "assignment_review_required": assignment_review_required,
                "name": profile.get("full_name")
                or user.get("full_name")
                or "Profile not submitted",
                "mobile": user["mobile"],
                "email": profile.get("email") or user.get("email"),
                "created_at": user.get("created_at"),
                "status": user["status"],
                "application_count": await service._db.applications.count_documents(scope),
                "active_applications": await service._db.applications.count_documents(
                    scope | {"is_deleted": False}
                ),
            }
        )
    return ApiResponse.ok({"items": result, "total": counts[0]["total"] if counts else 0})


@router.post("")
async def create(body: Create, service: Service, actor: Owner):
    async def apply(db):
        import secrets

        from app.features.customer.service import CustomerService
        from app.security.password import hash_password

        existing = await db.users.find_one({"mobile": body.mobile})
        if existing:
            if existing.get("account_bin_batch"):
                raise ConflictError(
                    "This mobile is reserved by an account in Bin. Restore that account or permanently delete it if eligible."
                )
            raise ConflictError(
                "An account already exists for this mobile. Open the existing registered account; no duplicate was created."
            )
        from app.shared.customer_identity import mobile_match_pattern

        if await db.customers.find_one(
            {"mobile": {"$regex": mobile_match_pattern(body.mobile)}}, {"_id": 1}
        ):
            raise ConflictError(
                "An existing customer profile requires identity review; no duplicate was created."
            )
        user = User(
            mobile=body.mobile,
            role="customer",
            status="pending_password",
            password_hash=hash_password(secrets.token_urlsafe(32)),
            created_by=actor.require_id(),
        )
        repo = UserRepository(db)
        await repo.require_available_mobile(body.mobile)
        uid = await repo.insert(user)
        user = await repo.find_by_id(uid)
        profile = await CustomerService(db, service._redis)._create_customer_from_profile(
            CompleteProfileRequest(full_name=body.full_name, email=body.email),
            user,
            converted_from_lead_id=None,
            _link_mobile_leads=False,
        )
        await write_audit_log(
            db,
            event_type="registered_customer_created_by_owner",
            user_id=actor.require_id(),
            metadata={"customer_user_id": uid, "customer_id": profile.require_id()},
        )
        return {
            "user_id": uid,
            "customer_id": profile.require_id(),
            "customer_code": profile.customer_code,
            "activation": "Use the existing Create PIN / first-time OTP flow; no application was created.",
        }

    try:
        return ApiResponse.ok(await transaction(service._db, apply))
    except DuplicateKeyError:
        raise ConflictError(
            "This mobile was registered concurrently. Refresh before retrying."
        ) from None


@router.get("/{user_id}")
async def preview(user_id: str, service: Service, actor: Owner):
    user, profile, apps, movable, retained = await impact(service._db, user_id)
    return ApiResponse.ok(
        {
            "user_id": user_id,
            "name": profile.get("full_name") if profile else "Profile not submitted",
            "mobile": user["mobile"],
            "customer_code": profile.get("customer_code") if profile else None,
            **await application_overview(service._db, user, apps),
            "application_count": len(apps),
            "eligible_applications": len(movable),
            "retained_applications": len(retained),
            "blocked_reason": await closure_blocker(service._db, user),
            "warning": (
                "Move this registered account to Bin for 30 days. Login will be disabled."
                if not apps
                else "Move only the customer account to Bin for 30 days. Previously deleted records remain in their existing Bin entries; mobile remains reserved."
                if all(app.get("is_deleted") for app in apps)
                else "Move the account and eligible active applications to Bin for 30 days. Previously deleted applications stay in their existing Bin entries. Protected records are retained; permanent erasure requires retention checks."
            ),
        }
    )


@router.post("/{user_id}/delete")
async def delete(user_id: str, body: Confirm, service: Service, actor: Owner):
    entry = await move(service._db, user_id, actor)
    return ApiResponse.ok(
        {
            "bin_entry_id": str(entry["_id"]),
            "linked_applications": entry["linked_applications"],
            "retained_applications": entry["retained_applications"],
            "overview": entry.get("application_overview"),
        }
    )
