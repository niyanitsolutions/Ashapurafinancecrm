"""Owner preferences and customer-only serialization boundaries."""

from bson import ObjectId
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool, field_validator
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError, OperationFailure

from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.shared.audit_log import AuditLog
from app.utils.datetime import utc_now


class PortalPolicy(BaseModel):
    model_config = {"extra": "forbid"}
    show_approved_amount: StrictBool = False
    show_disbursed_amount: StrictBool = True
    selected_enabled: StrictBool = False
    selected_ids: list[str] = Field(default_factory=list, max_length=1000)

    @field_validator("selected_ids")
    @classmethod
    def validate_ids(cls, values):
        if any(not ObjectId.is_valid(value) for value in values):
            raise ValueError("Select valid existing records.")
        return list(dict.fromkeys(str(ObjectId(value)) for value in values))


class GlobalVisibilityUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    version: int = Field(ge=0)
    customer: PortalPolicy
    partner: PortalPolicy


class VisibilityUpdate(BaseModel):
    version: int = Field(ge=1)
    show_approved_amount: StrictBool
    show_disbursed_amount: StrictBool


def normalized_policy(value):
    value = value if isinstance(value, dict) else {}
    return {
        "show_approved_amount": value.get("show_approved_amount") is True,
        "show_disbursed_amount": value.get("show_disbursed_amount", True) is True,
        "selected_enabled": value.get("selected_enabled") is True,
        "selected_ids": list(
            dict.fromkeys(
                str(ObjectId(item))
                for item in value.get("selected_ids", [])
                if isinstance(item, str) and ObjectId.is_valid(item)
            )
        )
        if isinstance(value.get("selected_ids", []), list)
        else [],
    }


async def configuration(db):
    row = (
        await db.company_settings.find_one({"singleton_key": "default", "is_deleted": False}) or {}
    )
    policy = row.get("financial_visibility")
    policy = policy if isinstance(policy, dict) else {}
    version = row.get("financial_visibility_version", 0)
    version = version if type(version) is int and version >= 0 else 0
    return {
        "version": version,
        "customer": normalized_policy(policy.get("customer")),
        "partner": normalized_policy(policy.get("partner")),
    }


async def effective_visibility(db, kind, identity_id):
    policy = (await configuration(db))[kind]
    selected = bool(
        identity_id and policy["selected_enabled"] and identity_id in policy["selected_ids"]
    )
    if selected:
        collection = db.customers if kind == "customer" else db.referral_partners
        selected = bool(
            await collection.find_one(
                {"_id": ObjectId(identity_id), "is_deleted": False}, {"_id": 1}
            )
        )
    return policy["show_approved_amount"] or selected, policy["show_disbursed_amount"] or selected


async def own_visibility(db, actor):
    if actor.role not in {"customer", "referral_partner"}:
        raise ForbiddenError("Portal access is required.")
    kind = "customer" if actor.role == "customer" else "partner"
    collection = db.customers if kind == "customer" else db.referral_partners
    identity = await collection.find_one(
        {"user_id": actor.require_id(), "is_deleted": False}, {"_id": 1}
    )
    approved, disbursed = await effective_visibility(
        db, kind, str(identity["_id"]) if identity else None
    )
    return {"show_approved_amount": approved, "show_disbursed_amount": disbursed}


async def global_settings(db, actor, payload=None):
    if actor.role != "owner":
        raise ForbiddenError("Only the Owner can manage financial visibility.")
    if payload is None:
        return await configuration(db)
    from app.features.system_settings.repository import CompanySettingsRepository

    try:
        async with await db.client.start_session() as session, session.start_transaction():
            transactional = PartnerSessionDB(db, session)
            before = await configuration(transactional)
            if before["version"] != payload.version:
                raise ConflictError("Financial visibility settings changed. Reload before saving.")
            for kind, collection in [("customer", "customers"), ("partner", "referral_partners")]:
                # Preserve saved IDs across disable/restore, including a person now
                # in Bin. New selections must exist; every read independently
                # verifies existence so a stale ID can never grant an exception.
                ids = [
                    value
                    for value in getattr(payload, kind).selected_ids
                    if value not in before[kind]["selected_ids"]
                ]
                found = await transactional[collection].count_documents(
                    {"_id": {"$in": [ObjectId(value) for value in ids]}, "is_deleted": False}
                )
                if found != len(ids):
                    raise ValidationError(
                        f"One or more selected {kind} records are unavailable. Remove them before saving."
                    )
            current = await CompanySettingsRepository(transactional).get_or_create()
            query = {"_id": ObjectId(current.require_id()), "is_deleted": False}
            original = await transactional.company_settings.find_one(
                query, {"financial_visibility_version": 1}
            )
            query["financial_visibility_version"] = original.get(
                "financial_visibility_version", {"$exists": False}
            )
            row = await transactional.company_settings.find_one_and_update(
                query,
                {
                    "$set": {
                        "financial_visibility": payload.model_dump(exclude={"version"}),
                        "financial_visibility_version": payload.version + 1,
                        "updated_at": utc_now(),
                        "updated_by": actor.require_id(),
                    },
                    "$inc": {"version": 1},
                },
                return_document=ReturnDocument.AFTER,
            )
            if row is None:
                raise ConflictError("Financial visibility settings changed. Reload before saving.")
            audit = AuditLog(
                event_type="global_financial_visibility_updated",
                user_id=actor.require_id(),
                metadata={
                    "before": before,
                    "after": {**payload.model_dump(), "version": payload.version + 1},
                },
            )
            await transactional.audit_logs.insert_one(
                audit.model_dump(by_alias=True, exclude={"id"})
            )
    except (DuplicateKeyError, OperationFailure) as exc:
        if isinstance(exc, DuplicateKeyError) or exc.has_error_label("TransientTransactionError"):
            raise ConflictError(
                "Financial visibility settings changed concurrently. Reload before saving."
            ) from exc
        raise
    return await configuration(db)


async def identity_options(db, actor, kind, search="", ids=""):
    if actor.role != "owner":
        raise ForbiddenError("Only the Owner can manage financial visibility.")
    if kind not in {"customer", "partner"}:
        raise ValidationError("Select customers or partners.")
    import re

    collection = db.customers if kind == "customer" else db.referral_partners
    query = {"is_deleted": False}
    if ids:
        values = ids.split(",")
        if len(values) > 1000 or any(not ObjectId.is_valid(value) for value in values):
            raise ValidationError("Invalid selected records.")
        query["_id"] = {"$in": [ObjectId(value) for value in values]}
    elif search.strip():
        expression = {"$regex": re.escape(search.strip()[:100]), "$options": "i"}
        fields = [
            "full_name",
            "mobile",
            "customer_code" if kind == "customer" else "partner_code",
            "email",
        ]
        query["$or"] = [{field: expression} for field in fields]
        if kind == "customer":
            applications = (
                await db.applications.find(
                    {"application_code": expression, "is_deleted": False}, {"customer_id": 1}
                )
                .limit(100)
                .to_list(100)
            )
            query["$or"].append(
                {
                    "_id": {
                        "$in": [
                            ObjectId(item["customer_id"])
                            for item in applications
                            if ObjectId.is_valid(item.get("customer_id"))
                        ]
                    }
                }
            )
    rows = (
        await collection.find(
            query, {"full_name": 1, "mobile": 1, "customer_code": 1, "partner_code": 1}
        )
        .sort("full_name", 1)
        .limit(1000 if ids else 30)
        .to_list(1000 if ids else 30)
    )
    return [
        {
            "id": str(row["_id"]),
            "label": row.get("full_name") or "Profile not submitted",
            "reference": row.get("customer_code") or row.get("partner_code") or "",
            "mobile": row.get("mobile") or "",
        }
        for row in rows
    ]


async def settings(service, application_id, actor, payload=None):
    if actor.role != "owner":
        raise ForbiddenError("Only the Owner can manage financial visibility.")
    application = await service.get_application_for_staff(application_id, actor)
    if payload is not None:
        raise ConflictError(
            "Per-application controls have been replaced. Use Company Settings financial visibility."
        )
    approved, disbursed = await effective_visibility(
        service._db, "customer", application.customer_id
    )
    from app.features.customer.portal_projection import application_state

    projection, _ = await application_state(service._db, application, customer=False)
    return {
        "version": application.version,
        "show_approved_amount": approved,
        "show_disbursed_amount": disbursed,
        "approved_amount": projection.get("approved_amount"),
        "disbursed_amount": projection.get("disbursed_amount"),
    }


def filter_amounts(data, approved, disbursed):
    if isinstance(data, list):
        return [filter_amounts(item, approved, disbursed) for item in data]
    if not isinstance(data, dict):
        return data
    return {
        key: filter_amounts(value, approved, disbursed)
        for key, value in data.items()
        if not (
            (not approved and key in {"approved_amount", "offered_amount", "approved_amount_minor"})
            or (not disbursed and key in {"disbursed_amount", "disbursed_amount_minor"})
        )
    }


async def customer_loan_data(db, application_id, data):
    row = (
        await db.applications.find_one({"_id": ObjectId(application_id), "is_deleted": False})
        if ObjectId.is_valid(application_id)
        else None
    )
    row = row or {}
    if row and isinstance(data, dict) and data.get("application_id") == application_id:
        from fastapi.encoders import jsonable_encoder

        from app.features.customer.models import Application
        from app.features.customer.portal_projection import application_state

        projection, _ = await application_state(db, Application.model_validate(row), customer=False)
        data.update(
            approved_amount=projection.get("approved_amount"),
            disbursed_amount=projection.get("disbursed_amount"),
            disbursed_at=jsonable_encoder(projection.get("disbursed_at")),
        )
        if data.get("loan_details"):
            data["loan_details"].update(
                offered_amount=projection.get("approved_amount"),
                disbursed_amount=projection.get("disbursed_amount"),
                disbursed_at=jsonable_encoder(projection.get("disbursed_at")),
            )
    approved, disbursed = await effective_visibility(db, "customer", row.get("customer_id"))
    return filter_amounts(data, approved, disbursed)


async def customer_loan_response(db, application_id, response):
    data = response.model_dump(mode="json")
    data["data"] = await customer_loan_data(db, application_id, data["data"])
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


async def partner_financial_data(db, partner_id, data):
    approved, disbursed = await effective_visibility(db, "partner", partner_id)

    def clean(value):
        if isinstance(value, list):
            return [clean(item) for item in value]
        if not isinstance(value, dict):
            return value
        result = filter_amounts(value, approved, disbursed)
        if not disbursed:
            for key in (
                "eligible_amount_minor",
                "total_disbursed_minor",
                "disbursed_total",
                "disbursement_amount",
                "disbursement_amount_minor",
            ):
                result.pop(key, None)
        basis_visible = (
            approved
            if value.get("amount_basis") == "approved_amount"
            else disbursed
            if value.get("amount_basis") == "disbursed_amount"
            else approved and disbursed
        )
        if not basis_visible:
            for key in (
                "base_amount",
                "calculation_amount_minor",
                "calculation_amount",
                "calculation_base_amount",
            ):
                result.pop(key, None)
        return {key: clean(item) for key, item in result.items()}

    return clean(data)
