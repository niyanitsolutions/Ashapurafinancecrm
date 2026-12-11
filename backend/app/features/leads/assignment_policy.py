"""Shared record and employee eligibility; uses the existing effective RBAC engine."""

from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.features.access_control.permission_engine import PermissionEngine
from app.features.auth.models import User
from app.features.leads.constants import PRODUCT_CATEGORY_MODULE


def intake_filter(collection: str) -> dict[str, Any]:
    return {
        "is_deleted": False,
        **(
            {"stage": {"$in": ["fresh", "document_collection"]}}
            if collection == "leads"
            else {"status": {"$in": ["draft", "submitted"]}}
        ),
    }


async def eligible_record(
    db: AsyncIOMotorDatabase[Any], collection: str, row: dict[str, Any]
) -> bool:
    if row.get("is_deleted") or row.get("status") in {"rejected", "cancelled", "disbursed"}:
        return False
    if collection == "leads":
        return row.get("stage") in {"fresh", "document_collection"}
    if row.get("status") not in {"draft", "submitted"}:
        return False
    case = await db.application_workflows.find_one(
        {"application_id": str(row["_id"])},
        {"current_status": 1, "moved_to_loan_management_at": 1, "is_deleted": 1},
    )
    if case and (
        case.get("is_deleted")
        or case.get("moved_to_loan_management_at")
        or case.get("current_status") in {"rejected", "cancelled", "disbursed", "policy_issued"}
    ):
        return False
    if row.get("lead_id"):
        if not ObjectId.is_valid(row["lead_id"]):
            return False
        lead = await db.leads.find_one(
            {"_id": ObjectId(row["lead_id"]), "is_deleted": False}, {"stage": 1}
        )
        if not lead or lead.get("stage") in {"rejected", "loan_management"}:
            return False
    return True


async def employee_eligibility(
    db: AsyncIOMotorDatabase[Any], ids: list[str], row: dict[str, Any], collection: str
) -> list[dict[str, Any]]:
    """Explain the existing policy; never grant access or substitute login IDs."""
    employees = {
        str(e["_id"]): e
        async for e in db.employees.find(
            {"_id": {"$in": [ObjectId(e) for e in ids if ObjectId.is_valid(e)]}},
            {"user_id": 1, "status": 1, "is_deleted": 1},
        )
    }
    users = {
        str(u["_id"]): u
        async for u in db.users.find(
            {
                "_id": {
                    "$in": [
                        ObjectId(e["user_id"])
                        for e in employees.values()
                        if ObjectId.is_valid(e.get("user_id"))
                    ]
                }
            }
        )
    }
    engine = PermissionEngine(db)
    stage = row.get("stage", "fresh") if collection == "leads" else "document_collection"
    resource = "leads"
    child = await db.permissions.find_one(
        {"module": "leads", "resource": f"leads.{stage}", "is_deleted": False},
        {"actions": 1},
    )
    if child and "view" in child.get("actions", []):
        resource = f"leads.{stage}"
    module = PRODUCT_CATEGORY_MODULE.get(row.get("product_category", ""))
    decisions = []
    for eid in ids:
        employee = employees.get(eid)
        login = users.get(employee.get("user_id")) if employee else None
        reasons = []
        if not employee or employee.get("is_deleted"):
            reasons.append("employee_unavailable")
        elif employee.get("status") != "active":
            reasons.append("employee_inactive")
        if not login or login.get("is_deleted") or login.get("status") != "active":
            reasons.append("login_unavailable")
        elif login.get("role") != "employee":
            reasons.append("employee_login_required")
        if not module:
            reasons.append("unsupported_product_category")
        if not reasons:
            user = User.model_validate(login)
            scope = {"branch_id": row.get("branch_id"), "department_id": row.get("department_id")}
            checks = [
                (module, "applications", "product_module_view_required"),
                ("leads", resource, f"{stage}_view_required"),
            ]
            if collection == "applications":
                checks.append(("customer", "customers", "customer_view_required"))
            for check_module, check_resource, reason in checks:
                if not await engine.has_permission(
                    user, module=check_module, resource=check_resource, action="view", **scope
                ):
                    reasons.append(reason)
        decisions.append({"id": eid, "eligible": not reasons, "reasons": reasons})
    return decisions


async def eligible_employees(
    db: AsyncIOMotorDatabase[Any], ids: list[str], row: dict[str, Any], collection: str
) -> list[str]:
    return [
        decision["id"]
        for decision in await employee_eligibility(db, ids, row, collection)
        if decision["eligible"]
    ]
