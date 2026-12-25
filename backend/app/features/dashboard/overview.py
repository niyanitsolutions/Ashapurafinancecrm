"""Dashboard presentation cohorts; reuse existing read definitions, never write."""
from datetime import timedelta

from app.features.dashboard.analytics import analytics
from app.features.dashboard.filters import resolve_dashboard_filters
from app.utils.datetime import to_ist

SECTIONS = {"leads", "daily", "partners", "invoices", "commission", "employee_approvals"}


async def overview(db, actor, filters, employee=None):
    scopes = {"selected": filters}
    for name, date_range in (("total", "all_time"), ("today", "today")):
        scopes[name] = resolve_dashboard_filters(date_range=date_range, start_date=None,
            end_date=None, product_category=filters.product_category, source_id=filters.source_id)
    # At most three cohort reads, never one request per card/employee. Identical
    # scopes (e.g. global Today) reuse the exact result. Sequential bounded reads
    # avoid a three-way burst of the existing full aggregation on MongoDB.
    reports, completed = {}, {}
    for name, scope in scopes.items():
        key = (scope.start, scope.end)
        if key not in completed:
            completed[key] = await analytics(db, actor, scope, employee, only_sections=SECTIONS)
        reports[name] = completed[key]
    selected = reports["selected"]
    labels = {}
    if "daily" in selected["sections"]:
        from app.features.daily_operations.service import DailyOperationsService
        from app.features.daily_operations.status_options import StatusOptions

        options = await StatusOptions(DailyOperationsService(db)).list(actor, archived=True)
        labels = {item["value"]: item["name"] for item in options}
    selected = {**selected, "periods": {name: value["sections"] for name, value in reports.items() if name != "selected"},
        "period_bounds": {} if filters.date_range == "all_time" else {
            "start_date": to_ist(filters.start).date().isoformat(),
            "end_date": to_ist(filters.end - timedelta(microseconds=1)).date().isoformat()},
        "status_labels": labels}
    return selected
