"""Dashboard-only reporting against owned disposable MongoDB, never configured data."""

from datetime import UTC, date, datetime

import pytest
from app.core.exceptions import ForbiddenError
from app.features.auth.models import User
from app.features.daily_operations.service import DailyOperationsService
from app.features.dashboard.analytics import DailyReportDB, analytics
from app.features.dashboard.filters import resolve_dashboard_filters
from bson import ObjectId
from test_employee_transfers import mock_db as db_fixture
from test_employee_transfers import partner_replica_db as replica_fixture
from test_employee_transfers import seed
from test_unified_transfer_badges import daily

mock_db = db_fixture
partner_replica_db = replica_fixture


def criteria(range="all_time", **kwargs):
    return resolve_dashboard_filters(date_range=range, start_date=kwargs.get("start"),
        end_date=kwargs.get("end"), product_category=None, source_id=None)


def values(result):
    return {card["key"]: card["value"] for section in result["sections"].values() for card in section["cards"]}


async def test_dashboard_reads_existing_daily_predicates_and_does_not_write(mock_db):
    people, _ = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await daily(mock_db, owner, people[0][1])
    before = await mock_db.daily_follow_ups.find_one({})
    result = await analytics(mock_db, owner, criteria())
    assert values(result)["daily_total"] == (await DailyOperationsService(mock_db).list_records(
        "follow-ups", owner, customer_view=True, count_only=True))["total"] == 1
    assert values(result)["leads_total"] == 3
    assert "daily_completed" not in values(result)
    assert await mock_db.daily_follow_ups.find_one({}) == before
    other = await analytics(mock_db, owner, criteria(), people[1][1])
    assert values(other)["daily_total"] == 0
    assert values(other)["leads_total"] == 0


async def test_dashboard_scopes_before_reporting_and_rejects_other_employee(mock_db):
    people, _ = await seed(mock_db)
    employee, eid = people[0]
    with pytest.raises(ForbiddenError):
        await analytics(mock_db, employee, criteria(), people[1][1])
    # The existing fixture policy grants Daily view to employees, but not Leads,
    # customer or Loan Management view. Preserve those actual permission rules.
    result = await analytics(mock_db, employee, criteria(), eid)
    assert set(result["sections"]) == {"daily"}
    assert values(result)["daily_total"] == 0
    for role in ("customer", "referral_partner"):
        with pytest.raises(ForbiddenError):
            await analytics(mock_db, User(id=str(ObjectId()), mobile="9810000077", role=role), criteria())


async def test_dashboard_ist_boundaries_and_submitted_date_are_independent(mock_db):
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await mock_db.applications.insert_many([
        {"is_deleted": False, "status": "submitted", "created_at": datetime(2026, 11, 1, tzinfo=UTC), "submitted_at": datetime(2026, 12, 17, 18, 30, tzinfo=UTC)},
        {"is_deleted": False, "status": "submitted", "created_at": datetime(2026, 11, 1, tzinfo=UTC), "submitted_at": datetime(2026, 12, 18, 18, 30, tzinfo=UTC)},
        {"is_deleted": True, "status": "submitted", "submitted_at": datetime(2026, 12, 18, 10, tzinfo=UTC)},
    ])
    result = values(await analytics(mock_db, owner, criteria("custom", start=date(2026, 12, 18), end=date(2026, 12, 18))))
    assert result["applications_created"] == 0
    assert result["applications_submitted"] == 1


async def test_actual_disbursement_never_uses_offered_amount(mock_db):
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await mock_db.application_workflows.insert_many([
        {"is_deleted": False, "case_type": "loan", "current_status": "disbursed", "loan_details": {"offered_amount": 100000, "disbursed_at": datetime(2026, 12, 18, tzinfo=UTC)}},
        {"is_deleted": False, "case_type": "loan", "current_status": "send_for_disbursement", "loan_details": {"disbursed_amount": 90000, "disbursed_at": datetime(2026, 12, 18, tzinfo=UTC)}},
    ])
    result = values(await analytics(mock_db, owner, criteria()))
    assert result["loan_disbursed"] == 1
    assert result["loan_amount"] is None and result["loan_average"] is None


def test_daily_adapter_fails_closed_on_read_plan_change():
    with pytest.raises(RuntimeError, match="pipeline changed"):
        DailyReportDB(None, {}).aggregate([{"$facet": {"items": []}}])


async def test_drill_down_uses_same_filtered_rows_and_bounded_projection(mock_db):
    people, _ = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await daily(mock_db, owner, people[0][1])
    await mock_db.leads.update_many({}, {"$set": {"private_note": "must not escape"}})
    result = await analytics(mock_db, owner, criteria(), people[0][1], drilldown="leads_total")
    records = result["drilldown"]
    assert records["total"] == values(result)["leads_total"] == 3
    assert all(set(row) <= {"id", "name", "reference", "status", "route"} for row in records["items"])
    assert all(row["route"] == "/leads/" + row["id"] for row in records["items"])
    empty = await analytics(mock_db, owner, criteria(), people[1][1], drilldown="leads_total")
    assert empty["drilldown"]["total"] == 0 and empty["drilldown"]["items"] == []
    followups = await analytics(mock_db, owner, criteria(), people[0][1], drilldown="daily_total")
    assert followups["drilldown"]["total"] == values(followups)["daily_total"] == 1
    assert followups["drilldown"]["items"][0]["route"].startswith("/daily-operations/follow-ups?record=")


async def test_invoice_balances_use_decimal_strings_and_do_not_guess_partial_payments(mock_db):
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await mock_db.invoices.insert_many([
        {"is_deleted": False, "status": "issued", "invoice_date": "2026-12-18", "due_date": "2000-01-01", "grand_total": "100.10"},
        {"is_deleted": False, "status": "paid", "invoice_date": "2026-12-18", "due_date": "2000-01-01", "grand_total": "200.20"},
        {"is_deleted": False, "status": "cancelled", "invoice_date": "2026-12-18", "grand_total": "90000"},
        {"is_deleted": True, "status": "issued", "invoice_date": "2026-12-18", "grand_total": "80000"},
    ])
    result = values(await analytics(mock_db, owner, criteria()))
    assert result["invoices_total"] == 3
    assert result["invoices_value"] == "300.30"
    assert result["invoices_paid_value"] == "200.20"
    assert result["invoices_outstanding"] == "100.10"
    assert result["invoices_overdue"] == 1
    await mock_db.invoices.insert_one({"is_deleted": False, "status": "partially_paid", "invoice_date": "2026-12-18", "grand_total": "10.00"})
    assert values(await analytics(mock_db, owner, criteria()))["invoices_outstanding"] is None


async def test_database_ownership_projection_matches_existing_reader_on_legacy_graphs(mock_db):
    from app.features.customer.ownership_reads import OwnershipReadBatch
    from app.features.dashboard.ownership_projection import ownership_stages

    a, b = str(ObjectId()), str(ObjectId())
    rows = []
    for index, mode in enumerate(("fixed", "legacy", "conflict", "registration", "wrong_user", "transfer", "profile_fallback", "missing_customer", "standalone", "case_conflict")):
        uid, cid = str(ObjectId()), str(ObjectId())
        await mock_db.users.insert_one({"_id": ObjectId(uid), "mobile": f"97900000{index:02}", "role": "customer", "is_deleted": False,
            **({"registration_primary_employee_id": a} if mode == "registration" else {})})
        if mode not in {"registration", "standalone", "missing_customer"}:
            await mock_db.customers.insert_one({"_id": ObjectId(cid), "customer_code": f"ORACLE-C-{index}", "user_id": uid, "is_deleted": False,
                **({"primary_employee_id": a} if mode in {"fixed", "transfer", "wrong_user"} else {})})
        app_id = ObjectId()
        if mode not in {"standalone", "missing_customer"}:
            await mock_db.applications.insert_one({"_id": app_id, "application_code": f"ORACLE-A-{index}", "customer_id": None if mode == "registration" else cid,
                "user_id": str(ObjectId()) if mode == "wrong_user" else uid, "assigned_to": a, "is_deleted": False})
        row = {"_id": ObjectId(), "customer_id": None if mode in {"registration", "standalone", "profile_fallback"} else cid,
            "user_id": None if mode == "standalone" else uid, "assigned_to": b if mode in {"fixed", "transfer", "conflict"} else a,
            "is_deleted": False, "lead_code": f"ORACLE-{index}",
            **({"assignment_origin": "employee_transfer", "active_work_transfer_id": str(ObjectId())} if mode == "transfer" else {})}
        if mode == "case_conflict":
            await mock_db.application_workflows.insert_one({"is_deleted": False, "case_type": "loan", "application_id": str(app_id), "assigned_to": b})
        rows.append(row)
    await mock_db.leads.insert_many(rows)
    resolved = await OwnershipReadBatch(mock_db).load(rows)
    actual = {str(row["_id"]): row.get("assigned_to") for row in await mock_db.leads.aggregate(ownership_stages()).to_list(20)}
    expected = {str(row["_id"]): resolved.project(row).get("assigned_to") for row in rows}
    assert actual == expected


async def test_employee_performance_uses_real_plans_and_grouping_not_employee_count_loops(mock_db):
    from app.features.dashboard.performance import employee_performance

    people, _ = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await daily(mock_db, owner, people[0][1])
    report = await employee_performance(mock_db, owner, criteria())
    assert report["total"] == 4
    by_employee = {row["employee_id"]: row for row in report["items"]}
    assert by_employee[people[0][1]]["leads"] == 3
    assert by_employee[people[0][1]]["followups"] == 1
    assert by_employee[people[1][1]]["leads"] == 0
    assert by_employee[people[1][1]]["followups"] == 0
    filtered = await employee_performance(mock_db, owner, criteria(), people[0][1])
    assert filtered["total"] == 1 and filtered["items"][0]["leads"] == 3
    own = await employee_performance(mock_db, people[1][0], criteria())
    assert own["total"] == 1 and own["items"][0]["employee_id"] == people[1][1]
    assert "leads" not in {column["key"] for column in own["columns"]}


async def test_http_reports_serialize_and_directory_is_owner_only(client, mock_db, owner_headers, employee_headers):
    people, _ = await seed(mock_db)
    for path in ("/dashboard/analytics?range=all_time", "/dashboard/analytics/performance?range=all_time", "/dashboard/analytics/records?range=all_time&metric=leads_total", "/dashboard/analytics/employees"):
        response = await client.get("/api/v1" + path, headers=owner_headers)
        assert response.status_code == 200, response.text
        assert response.json()["success"] is True
    response = await client.get("/api/v1/dashboard/analytics/employees", headers=employee_headers)
    assert response.status_code == 403
    response = await client.get("/api/v1/dashboard/analytics", headers=employee_headers, params={"employee": people[0][1]})
    assert response.status_code == 403
    response = await client.get("/api/v1/dashboard/analytics/records?metric=not_a_metric", headers=owner_headers)
    assert response.status_code == 422


async def test_employee_report_sorts_and_paginates_historical_profiles(mock_db):
    from app.features.dashboard.performance import employee_performance

    people, _ = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    template = await mock_db.employees.find_one({"_id": ObjectId(people[1][1])})
    for index in range(23):
        await mock_db.employees.insert_one({**template, "_id": ObjectId(), "user_id": str(ObjectId()),
            "employee_code": f"DASH-PAGE-{index}", "display_name": f"Historical profile {index:02}",
            "mobile": f"9791000{index:03}", "status": "inactive" if index == 0 else "active"})
    first = await employee_performance(mock_db, owner, criteria(), sort="leads", descending=True)
    second = await employee_performance(mock_db, owner, criteria(), page=2, sort="leads", descending=True)
    assert first["total"] == second["total"] == 27
    assert len(first["items"]) == 20 and len(second["items"]) == 7
    assert first["items"][0]["employee_id"] == people[0][1]
    assert first["items"][0]["leads"] == 3
    assert not ({row["employee_id"] for row in first["items"]} & {row["employee_id"] for row in second["items"]})


async def test_child_stage_denial_is_enforced_in_cards_charts_and_drilldowns(mock_db):
    from app.core.exceptions import ValidationError
    from app.features.access_control.models import (
        EmployeeRole,
        Permission,
        Role,
        RolePermission,
    )

    people, _ = await seed(mock_db)
    actor, eid = people[0]

    async def insert(collection, model):
        return str((await mock_db[collection].insert_one(model.model_dump(by_alias=True, exclude={"id"}))).inserted_id)

    role = await insert("roles", Role(name="Dashboard stage policy test"))
    await insert("employee_roles", EmployeeRole(employee_id=eid, role_id=role))
    root = await insert("permissions", Permission(module="loan_management", resource="applications", actions=["view"]))
    child = await insert("permissions", Permission(module="loan_management", resource="applications.disbursed", parent_resource="applications", node_type="tab", actions=["view"]))
    await insert("role_permissions", RolePermission(role_id=role, permission_id=root, granted_actions=["view"]))
    await insert("role_permissions", RolePermission(role_id=role, permission_id=child, denied_actions=["view"]))
    await mock_db.application_workflows.insert_one({"is_deleted": False, "case_type": "loan", "current_status": "disbursed", "assigned_to": eid, "loan_details": {"disbursed_amount": 500, "disbursed_at": datetime(2026, 12, 18, tzinfo=UTC)}})
    result = await analytics(mock_db, actor, criteria())
    assert "loan_disbursed" not in values(result)
    assert not any(row["_id"] == "disbursed" for row in result["sections"]["loans"]["stages"])
    with pytest.raises(ValidationError):
        await analytics(mock_db, actor, criteria(), drilldown="loan_amount")


async def test_activity_uses_event_date_and_allowlisted_projection(mock_db):
    from app.features.dashboard.performance import employee_performance

    people, refs = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await mock_db.leads.update_many({}, {"$set": {"created_at": datetime(2026, 1, 1, tzinfo=UTC)}})
    await mock_db.lead_activities.insert_one({"lead_id": refs[0].record_id, "is_deleted": False,
        "created_by": people[0][0].require_id(), "created_at": datetime(2026, 12, 18, 10, tzinfo=UTC),
        "event_type": "assigned", "metadata": {"private_note": "must not escape", "password": "test secret"}})
    report = await employee_performance(mock_db, owner, criteria("custom", start=date(2026, 12, 18), end=date(2026, 12, 18)))
    assert sum(row["leads"] for row in report["items"]) == 0
    assert len(report["activities"]) == 1
    event = report["activities"][0]
    assert event["actor"] == "Employee 0" and event["reference"] == "TRANSFER-0"
    assert event["route"] == "/leads/" + refs[0].record_id
    assert set(event) == {"id", "at", "actor_ref", "actor", "event", "module", "reference", "route"}


async def test_dashboard_transfer_stock_and_pending_actions_keep_existing_lifecycle(mock_db):
    from app.features.dashboard.performance import employee_performance
    from app.features.employee_transfers.service import Transfers
    from test_employee_transfers import request

    people, refs = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await Transfers(mock_db).create(request(refs[:1], people[1][1]), owner)
    owner_values = values(await analytics(mock_db, owner, criteria()))
    assert owner_values["daily_transferred"] == 1
    assert owner_values["daily_transfer_pending"] == 1
    assert owner_values["leads_total"] == 2
    sender = values(await analytics(mock_db, people[0][0], criteria()))
    receiver = values(await analytics(mock_db, people[1][0], criteria()))
    # Existing active-only stock is incoming/current-recipient work. Sender history
    # remains in the existing All History view and is not counted as sender workload.
    assert sender["daily_transferred"] == 0 and receiver["daily_transferred"] == 1
    assert sender["daily_transfer_pending"] == 0 and receiver["daily_transfer_pending"] == 1
    performance = await employee_performance(mock_db, owner, criteria())
    by_employee = {row["employee_id"]: row for row in performance["items"]}
    assert by_employee[people[1][1]]["transferred"] == 1
    assert by_employee[people[0][1]]["transferred"] == 0


@pytest.mark.parametrize("range", ["today", "this_week", "this_month", "last_month", "last_3_months", "last_6_months", "this_year", "all_time"])
def test_date_presets_produce_valid_utc_bounds(range):
    result = criteria(range)
    assert result.start.tzinfo == UTC and result.end.tzinfo == UTC
    assert result.start < result.end
