from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, Response, UploadFile
from pydantic import BaseModel

from app.config.database import get_database
from app.config.redis import get_redis
from app.core.exceptions import ConflictError, ValidationError
from app.core.response import ApiResponse
from app.features.auth.dependencies import get_current_active_user
from app.features.auth.models import User
from app.features.public_qr.artwork import render
from app.features.public_qr.service import PermanentQR, authorize, public_qr
from app.middleware.rate_limit import enforce_rate_limit, rate_limited

from .schemas import (
    Active,
    Campaign,
    FeedbackCreate,
    FeedbackEdit,
    ReviewFilters,
    ReviewSettings,
    Suggestion,
    SuggestionImport,
)
from .service import Reviews

router = APIRouter(tags=["permanent-public-qr-and-reviews"])
DB = Annotated[object, Depends(get_database)]
Actor = Annotated[User, Depends(get_current_active_user)]
Filters = Annotated[ReviewFilters, Depends()]
Purpose = Literal["registration", "reviews"]


def review_rate(limit):
    async def check(request: Request, redis=Depends(get_redis)):
        host = request.client.host if request.client else "unknown"
        # Existing limiter keys use path + client. GET and POST share this public
        # resource, but page opens must not consume the stricter submission budget.
        await enforce_rate_limit(request, redis, key_suffix=f"{request.method}:{host}", limit=limit)

    return Depends(check)


async def qr_permission(db, actor, purpose, *, owner=False):
    await authorize(
        db,
        actor,
        "leads" if purpose == "registration" else "google_reviews",
        "leads" if purpose == "registration" else "feedback",
        "view",
        owner=owner,
    )


@router.post("/common-qr/{purpose}")
async def generate(purpose: Purpose, db: DB, actor: Actor):
    await qr_permission(db, actor, purpose, owner=purpose == "reviews")
    return ApiResponse.ok(public_qr(await PermanentQR(db).generate(purpose, actor)))


@router.patch("/common-qr/{purpose}")
async def toggle(purpose: Purpose, data: Active, db: DB, actor: Actor):
    await qr_permission(db, actor, purpose, owner=True)
    return ApiResponse.ok(public_qr(await PermanentQR(db).toggle(purpose, data.active, actor)))


@router.get("/common-qr/{purpose}/artwork")
async def artwork(
    purpose: Purpose, db: DB, actor: Actor, format: Literal["png", "svg", "pdf"] = "png"
):
    await qr_permission(db, actor, purpose)
    row = await db.permanent_public_qrs.find_one({"_id": PermanentQR(db).key(purpose)})
    if not row:
        raise ValidationError("Generate the permanent QR first.")
    content, media = render(row["url"], format, review=purpose == "reviews")
    return Response(
        content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="afs-{purpose}-110x40mm.{format}"',
            "Cache-Control": "no-store",
        },
    )


@router.post("/public/registration-qr/{identity}", dependencies=[rate_limited(limit=20)])
async def registration_entry(identity: UUID, db: DB):
    return ApiResponse.ok(
        {"entry_token": await PermanentQR(db).registration_context(str(identity))}
    )


@router.get("/public/reviews/{identity}", dependencies=[review_rate(limit=30)])
async def review_entry(
    identity: UUID, db: DB, campaign: Annotated[str | None, Query(max_length=36)] = None
):
    return ApiResponse.ok(await Reviews(db).public_entry(str(identity), campaign))


@router.post("/public/reviews/{identity}", dependencies=[review_rate(limit=10)])
async def submit(identity: UUID, data: FeedbackCreate, db: DB):
    return ApiResponse.ok(await Reviews(db).submit(str(identity), data))


class Click(BaseModel):
    visit_token: UUID


@router.post("/public/reviews/{identity}/google-click", dependencies=[rate_limited(limit=20)])
async def google_click(identity: UUID, data: Click, db: DB):
    return ApiResponse.ok(await Reviews(db).click(str(identity), data.visit_token))


@router.get("/google-reviews/settings")
async def settings(db: DB, actor: Actor):
    await Reviews(db).allow(actor, owner=True)
    return ApiResponse.ok((await Reviews(db).settings()).model_dump())


@router.put("/google-reviews/settings")
async def save_settings(data: ReviewSettings, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).save_settings(data, actor))


@router.get("/google-reviews/overview")
async def overview(db: DB, actor: Actor, filters: Filters):
    return ApiResponse.ok(await Reviews(db).overview(filters, actor))


@router.get("/google-reviews/feedback")
async def feedback(db: DB, actor: Actor, filters: Filters):
    return ApiResponse.ok(await Reviews(db).listing(filters, actor))


@router.patch("/google-reviews/feedback/{identity}")
async def manage(identity: UUID, data: FeedbackEdit, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).manage(str(identity), data, actor))


@router.get("/google-reviews/export")
async def export(db: DB, actor: Actor, filters: Filters, format: Literal["csv", "xlsx"] = "csv"):
    content, media = await Reviews(db).export(filters, actor, format)
    return Response(
        content,
        media_type=media,
        headers={
            "Content-Disposition": f'attachment; filename="crm-feedback.{format}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/google-reviews/people")
async def people(db: DB, actor: Actor):
    await Reviews(db).allow(actor, "edit")
    rows = (
        await db.employees.find(
            {"status": "active", "is_deleted": False}, {"user_id": 1, "display_name": 1}
        )
        .limit(500)
        .to_list(length=500)
    )
    return ApiResponse.ok(
        [{"id": r["user_id"], "name": r.get("display_name", "Employee")} for r in rows]
    )


@router.get("/google-reviews/campaigns")
async def campaigns(db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).resources("campaigns", actor))


@router.post("/google-reviews/campaigns")
async def create_campaign(data: Campaign, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).save_resource("campaigns", data, actor))


@router.put("/google-reviews/campaigns/{identity}")
async def edit_campaign(identity: UUID, data: Campaign, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).save_resource("campaigns", data, actor, str(identity)))


@router.get("/google-reviews/suggestions")
async def suggestions(db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).resources("suggestions", actor))


@router.post("/google-reviews/suggestions")
async def create_suggestion(data: Suggestion, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).save_resource("suggestions", data, actor))


@router.put("/google-reviews/suggestions/{identity}")
async def edit_suggestion(identity: str, data: Suggestion, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).save_resource("suggestions", data, actor, identity))


@router.delete("/google-reviews/suggestions/{identity}")
async def delete_suggestion(identity: str, db: DB, actor: Actor):
    return ApiResponse.ok(await Reviews(db).delete_suggestion(identity, actor))


@router.post("/google-reviews/suggestions/preview")
async def preview(db: DB, actor: Actor, file: Annotated[UploadFile, File()]):
    await Reviews(db).allow(actor, "edit", owner=True)
    content = await file.read(1024 * 1024 + 1)
    return ApiResponse.ok(await Reviews(db).preview(file.filename or "", content, actor))


@router.post("/google-reviews/suggestions/import")
async def import_suggestions(data: SuggestionImport, db: DB, actor: Actor):
    service = Reviews(db)
    await service.allow(actor, "edit", owner=True)
    created = duplicates = 0
    for row in data.rows:
        try:
            await service.save_resource("suggestions", row, actor)
            created += 1
        except ConflictError:
            duplicates += 1
    return ApiResponse.ok({"created": created, "duplicates": duplicates})
