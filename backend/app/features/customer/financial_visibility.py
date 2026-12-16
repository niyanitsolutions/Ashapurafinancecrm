"""Owner preferences and customer-only serialization boundaries."""

from bson import ObjectId
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictBool
from pymongo import ReturnDocument

from app.core.exceptions import ConflictError, ForbiddenError
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.shared.audit_log import AuditLog
from app.utils.datetime import utc_now


class VisibilityUpdate(BaseModel):
    version: int = Field(ge=1)
    show_approved_amount: StrictBool
    show_disbursed_amount: StrictBool


async def settings(service, application_id, actor, payload=None):
    if actor.role != "owner":
        raise ForbiddenError("Only the Owner can manage customer financial visibility.")
    application = await service.get_application_for_staff(application_id, actor)
    if payload:
        async with await service._db.client.start_session() as session, session.start_transaction():
            db = PartnerSessionDB(service._db, session)
            changes = {
                "show_approved_amount_to_customer": payload.show_approved_amount,
                "show_disbursed_amount_to_customer": payload.show_disbursed_amount,
                "updated_at": utc_now(),
                "updated_by": actor.require_id(),
            }
            row = await db.applications.find_one_and_update(
                {"_id": ObjectId(application_id), "version": payload.version, "is_deleted": False},
                {"$set": changes, "$inc": {"version": 1}},
                return_document=ReturnDocument.BEFORE,
            )
            if not row:
                raise ConflictError("Application changed. Reload before saving visibility.")
            log = AuditLog(
                event_type="customer_financial_visibility_updated",
                user_id=actor.require_id(),
                metadata={
                    "application_id": application_id,
                    "before": {
                        "show_approved_amount": row.get("show_approved_amount_to_customer") is True,
                        "show_disbursed_amount": row.get("show_disbursed_amount_to_customer")
                        is True,
                    },
                    "after": payload.model_dump(exclude={"version"}),
                },
            )
            await db.audit_logs.insert_one(log.model_dump(by_alias=True, exclude={"id"}))
        application = type(application).model_validate(
            {**row, **changes, "version": payload.version + 1}
        )
    from app.features.customer.portal_projection import application_state

    projection, _ = await application_state(service._db, application, customer=False)
    return {
        "version": application.version,
        "show_approved_amount": application.show_approved_amount_to_customer,
        "show_disbursed_amount": application.show_disbursed_amount_to_customer,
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
    return filter_amounts(
        data,
        row.get("show_approved_amount_to_customer") is True,
        row.get("show_disbursed_amount_to_customer") is True,
    )


async def customer_loan_response(db, application_id, response):
    data = response.model_dump(mode="json")
    data["data"] = await customer_loan_data(db, application_id, data["data"])
    return JSONResponse(data, headers={"Cache-Control": "no-store"})
