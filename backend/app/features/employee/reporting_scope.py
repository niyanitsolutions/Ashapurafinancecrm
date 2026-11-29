"""Explicit Team Operations reporting grants, separate from record editing rights."""

from typing import Any

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ForbiddenError, ValidationError


class ReportingScope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    team_leads: list[str] = Field(default_factory=list, max_length=30)


async def resolve_reporting_scope(
    db: Any,
    actor: Any,
    employee: str | None,
    team_lead: str | None,
) -> tuple[dict[str, Any], str | None]:
    if actor.role != "owner" and actor.role != "employee":
        raise ForbiddenError("Staff access is required.")
    if employee is not None and not ObjectId.is_valid(employee):
        raise ValidationError("Choose a valid employee.")
    profile = None
    if actor.role == "employee":
        profile = await db.employees.find_one({"user_id": actor.require_id(), "is_deleted": False})
        if not profile or profile.get("status") not in {"active", "on_leave"}:
            raise ForbiddenError("An active employee profile is required.")
    own = str(profile["_id"]) if profile else None
    roots = set(profile.get("reporting_team_leads") or []) if profile else set()
    if team_lead and not ObjectId.is_valid(team_lead):
        raise ValidationError("Choose a valid team lead.")
    if team_lead and profile and team_lead not in roots:
        raise ForbiddenError("This team is outside your reporting scope.")
    selected = {team_lead} if team_lead else roots
    if not selected and not own:
        return ({"assigned_to": employee} if employee else {}), own
    valid_roots = [
        str(row["_id"])
        async for row in db.employees.find(
            {
                "_id": {"$in": [ObjectId(r) for r in selected if ObjectId.is_valid(r)]},
                "status": "active",
                "is_deleted": False,
            },
            {"_id": 1},
        )
    ]
    if team_lead and not valid_roots:
        raise ForbiddenError("This team is unavailable.")
    ids = set(valid_roots)
    if own and not team_lead:
        ids.add(own)
    if valid_roots:
        async for row in db.employees.find(
            {"reporting_manager_id": {"$in": valid_roots}, "is_deleted": False}, {"_id": 1}
        ):
            ids.add(str(row["_id"]))
    if employee:
        if employee not in ids:
            raise ForbiddenError("This employee is outside your reporting scope.")
        return {"assigned_to": employee}, own
    return {"assigned_to": {"$in": sorted(ids)}}, own
