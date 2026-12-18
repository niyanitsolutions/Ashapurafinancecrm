from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from app.config.database import get_database
from app.core.response import ApiResponse
from app.features.auth.dependencies import get_current_active_user
from app.features.auth.models import User
from app.features.daily_operations.bank_options import BankOptions
from app.features.daily_operations.status_options import StatusOptions
from app.features.employee_transfers import views
from app.features.employee_transfers.schemas import Create, Save, Selection
from app.features.employee_transfers.service import TransferDaily, Transfers

router = APIRouter(prefix="/employee-transfers", tags=["employee-work-transfers"])
Actor = Annotated[User, Depends(get_current_active_user)]
Db = Annotated[object, Depends(get_database)]


@router.get("/identity")
async def identity(actor: Actor, db: Db):
    employee = await Transfers(db).employee(actor, owner=True)
    return ApiResponse.ok({"employee_id": str(employee["_id"]) if employee else None, "can_transfer": bool(employee) or actor.role == "owner"})


@router.get("/employees")
async def employees(actor: Actor, db: Db, search: str = Query(default="", max_length=120)):
    import re

    own = await Transfers(db).employee(actor, owner=True)
    query = {"status": "active", "is_deleted": False}
    if own:
        query["_id"] = {"$ne": own["_id"]}
    if search.strip():
        query["$or"] = [
            {key: {"$regex": re.escape(search.strip()), "$options": "i"}}
            for key in ["display_name", "employee_code"]
        ]
    result = []
    async for row in db.employees.find(query).sort([("display_name", 1), ("_id", 1)]):
        from app.core.exceptions import ValidationError

        try:
            await Transfers(db).destination(str(row["_id"]))
            valid = True
        except ValidationError:
            valid = False
        if valid:
            result.append(
                {
                    "id": str(row["_id"]),
                    "name": row["display_name"],
                    "code": row.get("employee_code", ""),
                }
            )
        if len(result) == 50:
            break
    return ApiResponse.ok(result)


@router.post("/eligibility")
async def eligibility(payload: Selection, actor: Actor, db: Db):
    return ApiResponse.ok(await Transfers(db).eligibility(payload.records, actor))


@router.post("")
async def create(payload: Create, actor: Actor, db: Db):
    return ApiResponse.ok(await Transfers(db).create(payload, actor))


@router.get("")
async def transfers(
    actor: Actor,
    db: Db,
    direction: Literal["all", "incoming", "outgoing"] = "all",
    status: Literal["", "pending", "accepted", "transferred_again"] = "",
    search: str = Query(default="", max_length=120),
    daily: bool = False,
    active_only: bool = False,
    employee: str = Query("", max_length=24),
    employee_name: str = Query("", max_length=200),
    bank: str = Query("", max_length=200),
    loan_type: str = Query("", max_length=200),
    date_from: date | None = None,
    date_to: date | None = None,
    overdue: bool = False,
    follow_up_status: str = Query("", max_length=100),
    page: int = Query(default=1, ge=1, le=100000),
    page_size: int = Query(default=25, ge=1, le=100),
):
    return ApiResponse.ok(
        await views.listing(db, actor, direction, status, search, daily, page, page_size, active_only=active_only, filters={"employee": employee, "employee_name": employee_name, "bank": bank, "loan_type": loan_type, "date_from": date_from, "date_to": date_to, "overdue": overdue, "status": follow_up_status})
    )


@router.get("/{transfer_id}/history")
async def history(transfer_id: str, actor: Actor, db: Db, page: int | None = Query(None, ge=1), page_size: int = Query(25, ge=1, le=100)):
    return ApiResponse.ok(await views.history(db, transfer_id, actor, page, page_size))


@router.get("/{transfer_id}/follow-up")
async def follow_up(transfer_id: str, actor: Actor, db: Db):
    return ApiResponse.ok(await Transfers(db).work(transfer_id, actor))


@router.put("/{transfer_id}/follow-up")
async def save_follow_up(transfer_id: str, payload: Save, actor: Actor, db: Db):
    return ApiResponse.ok(await Transfers(db).save(transfer_id, payload, actor))


@router.get("/{transfer_id}/lookups")
async def lookups(transfer_id: str, actor: Actor, db: Db):
    _row, employee, _graph, _state = await Transfers(db).current(transfer_id, actor)
    return ApiResponse.ok(
        {
            "self_id": str(employee["_id"]),
            "self_name": employee["display_name"],
            "employees": [{"id": str(employee["_id"]), "name": employee["display_name"]}],
            "cases": [],
            "leads": [],
        }
    )


@router.get("/{transfer_id}/options/{kind}")
async def options(transfer_id: str, kind: Literal["status", "bank"], actor: Actor, db: Db):
    service = TransferDaily(db, transfer_id)
    await service.authorize(actor, "follow-ups")
    return ApiResponse.ok(
        await (StatusOptions(service) if kind == "status" else BankOptions(service)).list(
            actor, True
        )
    )


@router.get("/{transfer_id}")
async def detail(transfer_id: str, actor: Actor, db: Db):
    return ApiResponse.ok(await views.detail(db, transfer_id, actor))
