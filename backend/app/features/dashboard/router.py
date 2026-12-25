from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from app.core.response import ApiResponse
from app.features.dashboard import mappers
from app.features.dashboard.dependencies import CurrentUserDep, get_dashboard_service
from app.features.dashboard.filters import resolve_dashboard_filters
from app.features.dashboard.schemas import (
    NavItemResponse,
    NotificationsResponse,
    SearchResponse,
    SearchResultItem,
    UpdateLayoutRequest,
    WidgetResponse,
)
from app.features.dashboard.service import DashboardService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

ServiceDep = Annotated[DashboardService, Depends(get_dashboard_service)]


@router.get("/overview")
async def simplified_overview(
    service: ServiceDep, current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None, end_date: date | None = None,
    product_category: str | None = None, source_id: str | None = None,
    employee: str | None = None,
) -> ApiResponse[dict[str, Any]]:
    from app.features.dashboard.overview import overview

    filters = resolve_dashboard_filters(date_range=date_range, start_date=start_date,
        end_date=end_date, product_category=product_category, source_id=source_id)
    return ApiResponse[dict[str, Any]].ok(await overview(service._db, current_user, filters, employee))


@router.get("/analytics")
async def get_analytics(
    service: ServiceDep, current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None, end_date: date | None = None,
    product_category: str | None = None, source_id: str | None = None,
    employee: str | None = None,
) -> ApiResponse[dict[str, Any]]:
    from app.features.dashboard.analytics import analytics

    filters = resolve_dashboard_filters(date_range=date_range, start_date=start_date,
        end_date=end_date, product_category=product_category, source_id=source_id)
    return ApiResponse[dict[str, Any]].ok(await analytics(service._db, current_user, filters, employee))


@router.get("/analytics/employees")
async def analytics_employees(
    service: ServiceDep, current_user: CurrentUserDep,
    search: Annotated[str, Query(max_length=80)] = "",
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> ApiResponse[dict[str, Any]]:
    import re

    from app.constants.roles import OWNER
    from app.core.exceptions import ForbiddenError

    if current_user.role != OWNER:
        raise ForbiddenError("Owner access required for the employee directory.")
    query = {"is_deleted": False}
    if search:
        query["display_name"] = {"$regex": re.escape(search), "$options": "i"}
    items = await service._db.employees.find(query, {"display_name": 1, "status": 1}).sort([
        ("display_name", 1), ("_id", 1)
    ]).skip((page - 1) * 50).limit(50).to_list(50)
    return ApiResponse[dict[str, Any]].ok({"items": [
        {"id": str(row["_id"]), "name": row["display_name"], "status": row.get("status")} for row in items
    ], "total": await service._db.employees.count_documents(query), "page": page, "page_size": 50})


@router.get("/analytics/records")
async def analytics_records(
    service: ServiceDep, current_user: CurrentUserDep,
    metric: Annotated[str, Query(min_length=1, max_length=80)],
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None, end_date: date | None = None,
    product_category: str | None = None, source_id: str | None = None,
    employee: str | None = None,
    partner: str | None = None,
    stage: str | None = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
) -> ApiResponse[dict[str, Any]]:
    from app.features.dashboard.analytics import analytics

    filters = resolve_dashboard_filters(date_range=date_range, start_date=start_date,
        end_date=end_date, product_category=product_category, source_id=source_id)
    result = await analytics(service._db, current_user, filters, employee, drilldown=metric, page=page, partner=partner, stage=stage)
    return ApiResponse[dict[str, Any]].ok(result["drilldown"])


@router.get("/analytics/performance")
async def analytics_performance(
    service: ServiceDep, current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None, end_date: date | None = None,
    product_category: str | None = None, source_id: str | None = None,
    employee: str | None = None,
    page: Annotated[int, Query(ge=1, le=10000)] = 1,
    sort: str = "name", descending: bool = False, compact: bool = False,
) -> ApiResponse[dict[str, Any]]:
    from app.features.dashboard.performance import employee_performance

    filters = resolve_dashboard_filters(date_range=date_range, start_date=start_date,
        end_date=end_date, product_category=product_category, source_id=source_id)
    return ApiResponse[dict[str, Any]].ok(await employee_performance(service._db,
        current_user, filters, employee, page=page, sort=sort, descending=descending, compact=compact))


@router.get("/operations")
async def operations(
    service: ServiceDep, current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None, end_date: date | None = None,
    product_category: str | None = None, source_id: str | None = None,
    employee: str | None = None, stage: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> ApiResponse[dict[str, Any]]:
    from app.features.dashboard.operations import operational_summary

    criteria = resolve_dashboard_filters(date_range=date_range, start_date=start_date, end_date=end_date,
        product_category=product_category, source_id=source_id)
    return ApiResponse[dict[str, Any]].ok(await operational_summary(service._db, current_user, criteria, employee, stage, page))


@router.get("/nav")
async def get_nav(service: ServiceDep, current_user: CurrentUserDep) -> ApiResponse[list[NavItemResponse]]:
    items = await service.get_nav(current_user)
    return ApiResponse[list[NavItemResponse]].ok([mappers.nav_item_to_response(i) for i in items])


@router.get("/layout")
async def get_layout(service: ServiceDep, current_user: CurrentUserDep) -> ApiResponse[list[WidgetResponse]]:
    resolved = await service.get_resolved_layout(current_user)
    return ApiResponse[list[WidgetResponse]].ok([mappers.resolved_widget_to_response(r) for r in resolved])


@router.put("/layout")
async def update_layout(payload: UpdateLayoutRequest, service: ServiceDep, current_user: CurrentUserDep) -> ApiResponse[list[WidgetResponse]]:
    resolved = await service.update_layout(current_user, payload.widgets)
    return ApiResponse[list[WidgetResponse]].ok([mappers.resolved_widget_to_response(r) for r in resolved])


@router.get("")
async def get_dashboard(
    service: ServiceDep,
    current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None,
    end_date: date | None = None,
    product_category: str | None = None,
    source_id: str | None = None,
) -> ApiResponse[list[WidgetResponse]]:
    filters = resolve_dashboard_filters(
        date_range=date_range, start_date=start_date, end_date=end_date,
        product_category=product_category, source_id=source_id,
    )
    widgets_with_data = await service.get_dashboard(current_user, filters)
    return ApiResponse[list[WidgetResponse]].ok([mappers.resolved_widget_to_response(r, data) for r, data in widgets_with_data])


@router.get("/notifications")
async def get_notifications(service: ServiceDep, current_user: CurrentUserDep) -> ApiResponse[NotificationsResponse]:
    data = await service.get_notifications(current_user)
    return ApiResponse[NotificationsResponse].ok(NotificationsResponse(**data))


@router.get("/search")
async def search(
    service: ServiceDep, current_user: CurrentUserDep, q: Annotated[str, Query(min_length=2, max_length=120)], page: Annotated[int, Query(ge=1, le=1000)] = 1
) -> ApiResponse[SearchResponse]:
    results = await service.search(current_user, q, page)
    return ApiResponse[SearchResponse].ok(SearchResponse(results=[SearchResultItem(**r) for r in results]))


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    q: str = Field(min_length=2, max_length=120)
    page: int = Field(default=1, ge=1, le=1000)


@router.post("/search")
async def private_search(payload: SearchRequest, service: ServiceDep, current_user: CurrentUserDep) -> ApiResponse[SearchResponse]:
    # POST keeps identity queries out of normal URL/access-log query strings.
    results = await service.search(current_user, payload.q, payload.page)
    return ApiResponse[SearchResponse].ok(SearchResponse(results=[SearchResultItem(**r) for r in results]))
