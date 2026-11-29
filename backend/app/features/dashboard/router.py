import csv
import io
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.core.exceptions import ForbiddenError, ValidationError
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


@router.get("/followup-metrics")
async def followup_metrics(
    service: ServiceDep,
    current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None,
    end_date: date | None = None,
    product_category: str | None = None,
    source_id: str | None = None,
) -> ApiResponse[Any]:
    from app.features.dashboard.followup_metrics import summary

    criteria = resolve_dashboard_filters(
        date_range=date_range,
        start_date=start_date,
        end_date=end_date,
        product_category=product_category,
        source_id=source_id,
    )
    return ApiResponse.ok(await summary(service._db, current_user, criteria))


@router.get("/operations", response_model=ApiResponse[dict[str, Any]])
async def operations(
    service: ServiceDep, current_user: CurrentUserDep,
    date_range: Annotated[str, Query(alias="range")] = "this_month",
    start_date: date | None = None, end_date: date | None = None,
    product_category: str | None = None, source_id: str | None = None,
    employee: str | None = None, stage: str | None = None,
    team_lead: str | None = None,
    lead_bucket: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    export_page: bool = False,
) -> ApiResponse[dict[str, Any]] | Response:
    from app.features.dashboard.operations import operational_summary

    criteria = resolve_dashboard_filters(date_range=date_range, start_date=start_date, end_date=end_date,
        product_category=product_category, source_id=source_id)
    if export_page:
        from app.features.access_control.permission_engine import PermissionEngine

        if not lead_bucket:
            raise ValidationError("Choose a record list before exporting.")
        resource = ("leads", "leads")
        if lead_bucket in {"applications_all", "applications_submitted", "applications_draft"}:
            resource = ("customer", "customers")
        elif lead_bucket == "disbursements":
            resource = ("loan_management", "applications")
        if not await PermissionEngine(service._db).has_permission(
            current_user, module=resource[0], resource=resource[1], action="export"
        ):
            raise ForbiddenError("Export permission is required for this report.")
    result = await operational_summary(service._db, current_user, criteria, employee, stage, page, team_lead, lead_bucket)
    if not export_page:
        return ApiResponse.ok(result)

    from app.features.employee.hr_reports import safe_csv_cell
    from app.shared.audit_log import write_audit_log

    records = next(iter(result.values()))["items"]
    columns = ("code", "stage", "status", "transactions", "amount")
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(columns)
    for row in records:
        writer.writerow([safe_csv_cell(row.get(key)) for key in columns])
    await write_audit_log(
        service._db, event_type="team_operations_page_exported", user_id=current_user.require_id(),
        metadata={"bucket": lead_bucket, "page": page, "count": len(records)},
    )
    return Response(content=output.getvalue(), media_type="text/csv", headers={
        "Content-Disposition": "attachment; filename=team-operations-page.csv", "Cache-Control": "no-store",
    })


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
