"""Owner bulk assignment uses canonical Customer IDs, versioned previews and per-item transactions."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pymongo.errors import PyMongoError

from app.core.exceptions import AppError, ForbiddenError
from app.features.customer.ownership import CustomerOwnership
from app.utils.helpers import to_object_id


class AssignmentCustomer(BaseModel):
    kind: Literal["customer", "registered_user"] = "customer"
    customer_id: str = Field(pattern=r"^[a-fA-F0-9]{24}$")
    assignment_version: int = Field(ge=0)


class BulkCustomerAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: str = Field(pattern=r"^[a-fA-F0-9]{24}$")
    customers: list[AssignmentCustomer] = Field(min_length=1, max_length=200)
    confirm: bool = False


async def bulk_assign(db, actor, payload):
    if actor.role != "owner":
        raise ForbiddenError("Only Owners can assign Customers.")
    results = []
    seen = set()
    for item in payload.customers:
        identity = (item.kind, item.customer_id)
        if identity in seen:
            continue
        seen.add(identity)
        try:
            from app.features.customer.registration_ownership import RegistrationOwnership

            service = RegistrationOwnership(db) if item.kind == "registered_user" else CustomerOwnership(db)
            customer, owner = await service.inspect(item.customer_id)
            if customer.get("account_bin_batch") or customer.get("account_deleted_at"):
                results.append({"customer_id": item.customer_id, "kind": item.kind, "status": "blocked", "reason": "Customer is in Bin."})
                continue
            if not await service.employee_eligible(item.customer_id, payload.employee_id):
                results.append({"customer_id": item.customer_id, "kind": item.kind, "status": "blocked", "reason": "Employee is not eligible for all Customer products."})
                continue
            if payload.confirm:
                result = await service.reassign(item.customer_id, payload.employee_id, actor, version=item.assignment_version)
            else:
                employee = await db.employees.find_one({"_id": to_object_id(owner)}) if owner else None
                transferred = await service.operational_differences(item.customer_id, payload.employee_id)
                result = {"customer_id": item.customer_id, "kind": item.kind, "name": customer.get("full_name", "Profile not submitted"), "previous_employee": (employee or {}).get("display_name"), "assignment_version": customer.get("assignment_version", 0), "status": "already_assigned" if owner == payload.employee_id and not transferred else "ready"}
            results.append(result)
        except AppError as exc:
            results.append({"customer_id": item.customer_id, "kind": item.kind, "status": "failed", "reason": exc.message})
        except PyMongoError:
            results.append({"customer_id": item.customer_id, "kind": item.kind, "status": "failed", "reason": "Assignment could not be confirmed. Retry after refreshing the preview."})
    return {"results": results, "confirmed": payload.confirm}
