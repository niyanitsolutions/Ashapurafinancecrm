from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response

from app.config.database import get_database
from app.core.response import ApiResponse
from app.features.auth.dependencies import get_current_active_user
from app.features.auth.models import User

from .exports import render
from .schemas import CommentCreate, Filters, StageEdit, StageType, TaskCreate, TaskEdit
from .service import Tracker

router = APIRouter(prefix="/dev-tracker", tags=["dev-tracker"])
Actor = Annotated[User, Depends(get_current_active_user)]
Database = Annotated[object, Depends(get_database)]


@router.get("/people")
async def people(db: Database, actor: Actor):
    return ApiResponse.ok(await Tracker(db).people(actor))


@router.get("/export")
async def export(
    db: Database,
    actor: Actor,
    criteria: Annotated[Filters, Depends()],
    format: Literal["xlsx", "pdf"] = "xlsx",
    include_history: bool = False,
):
    content = await render(Tracker(db), criteria, actor, format, include_history)
    return Response(
        content,
        media_type="application/pdf"
        if format == "pdf"
        else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="dev-tracker.{format}"'},
    )


@router.get("")
async def listing(db: Database, actor: Actor, criteria: Annotated[Filters, Depends()]):
    return ApiResponse.ok(await Tracker(db).listing(criteria, actor))


@router.post("")
async def create(data: TaskCreate, db: Database, actor: Actor):
    return ApiResponse.ok(await Tracker(db).create(data, actor))


@router.get("/{task_id}")
async def details(task_id: str, db: Database, actor: Actor):
    return ApiResponse.ok(await Tracker(db).details(task_id, actor))


@router.patch("/{task_id}")
async def edit(task_id: str, data: TaskEdit, db: Database, actor: Actor):
    return ApiResponse.ok(await Tracker(db).edit(task_id, data, actor))


@router.patch("/{task_id}/stages/{stage_type}")
async def stage(task_id: str, stage_type: StageType, data: StageEdit, db: Database, actor: Actor):
    return ApiResponse.ok(await Tracker(db).stage(task_id, stage_type, data, actor))


@router.get("/{task_id}/stages/{stage_type}/comments")
async def comments(
    task_id: str,
    stage_type: StageType,
    db: Database,
    actor: Actor,
    page: Annotated[int, Query(ge=1, le=100000)] = 1,
):
    return ApiResponse.ok(await Tracker(db).comments(task_id, stage_type, actor, page))


@router.post("/{task_id}/stages/{stage_type}/comments")
async def comment(
    task_id: str, stage_type: StageType, data: CommentCreate, db: Database, actor: Actor
):
    return ApiResponse.ok(await Tracker(db).comment(task_id, stage_type, data, actor))


@router.get("/{task_id}/activity")
async def activity(
    task_id: str, db: Database, actor: Actor, page: Annotated[int, Query(ge=1, le=100000)] = 1
):
    return ApiResponse.ok(await Tracker(db).activity(task_id, actor, page))
