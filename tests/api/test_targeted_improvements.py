# ruff: noqa: F811
"""Synthetic targeted feature checks; no production connections or records."""

import asyncio
from datetime import date, datetime, timezone

import pytest
from app.core.exceptions import ConflictError, ForbiddenError, ValidationError
from app.features.daily_operations.disbursement import (
    add_months,
    prepare,
    workflow_filter,
)
from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
from app.features.daily_operations.schemas import FollowUpInput
from app.features.daily_operations.service import DailyOperationsService, stored_values
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.utils.datetime import ist_date_to_utc_midnight
from bson import ObjectId
from pydantic import ValidationError as SchemaError
from test_unified_operations import make_lead, seed_identity, team  # noqa: F401


def payload(**updates):
    return FollowUpInput(
        date="2026-12-10",
        remarks_date="2026-12-10",
        status="DISBURSE",
        customer_name="Synthetic Customer",
        customer_number="9000000011",
        **updates,
    )


@pytest.mark.parametrize(
    "months,expected",
    [(3, "2027-03-10"), (4, "2027-04-10"), (6, "2027-06-10"), (12, "2027-12-10")],
)
def test_periods(months, expected):
    assert add_months(date(2026, 12, 10), months).isoformat() == expected


@pytest.mark.parametrize(
    "start,months,expected",
    [
        ("2026-01-31", 3, "2026-04-30"),
        ("2024-02-29", 12, "2025-02-28"),
        ("2026-10-31", 4, "2027-02-28"),
    ],
)
def test_month_end(start, months, expected):
    assert add_months(date.fromisoformat(start), months).isoformat() == expected


@pytest.mark.parametrize(
    "field,value",
    [
        ("approved_amount", 0),
        ("disbursed_amount", -1),
        ("approved_amount", 1.001),
        ("disbursed_amount", float("inf")),
        ("approved_amount", float("nan")),
        ("topup_eligibility_date", "2026-02-30"),
    ],
)
def test_invalid_schema(field, value):
    with pytest.raises(SchemaError):
        payload(**{field: value})


def financial(**updates):
    return payload(
        approved_bank_name="Test Bank",
        approved_amount=500000,
        disbursed_amount=450000,
        disbursed_at="2026-12-10",
        **updates,
    )


def prepared(p, old=None):
    data = stored_values(p)
    data["banks"] = [{"name": "Test Bank"}]
    old = old or {"application_id": "a", "working_key": "application:a"}
    prepare(p, data, old)
    return data


@pytest.mark.parametrize("period", ["3", "4", "6", "12"])
def test_saved_period_and_date(period):
    data = prepared(financial(topup_enabled=True, topup_period=period))
    assert data["topup_period"] == period
    assert data["topup_eligibility_date"] == ist_date_to_utc_midnight(
        add_months(date(2026, 12, 10), int(period))
    )


@pytest.mark.parametrize("enabled,period", [(False, "6"), (True, "no")])
def test_disabled(enabled, period):
    assert (
        prepared(financial(topup_enabled=enabled, topup_period=period))[
            "topup_eligibility_date"
        ]
        is None
    )


def test_custom_date_and_remarks():
    data = prepared(
        financial(
            topup_enabled=True,
            topup_period="custom",
            topup_eligibility_date="2027-01-15",
            topup_remarks="Reviewed",
        )
    )
    assert data["topup_eligibility_date"] == ist_date_to_utc_midnight(date(2027, 1, 15))
    assert data["topup_remarks"] == "Reviewed"


@pytest.mark.parametrize(
    "updates",
    [
        {"disbursed_amount": 600000},
        {"approved_bank_name": "Other Bank"},
        {
            "topup_enabled": True,
            "topup_period": "custom",
            "topup_eligibility_date": "2026-12-09",
        },
    ],
)
def test_invalid_business_values(updates):
    p = financial().model_copy(update=updates)
    with pytest.raises(ValidationError):
        prepared(p)


def test_unrelated_edit_preserves_saved_fields():
    old = prepared(financial(topup_enabled=True, topup_period="6"))
    old.update(application_id="a", working_key="application:a")
    assert (
        prepared(payload(remarks="Unrelated edit"), old)["topup_eligibility_date"]
        == old["topup_eligibility_date"]
    )


def test_no_unlinked_disbursement():
    with pytest.raises(ValidationError):
        prepared(financial(), {"customer_id": "c"})


def test_eligibility_boundary_uses_india_day():
    now = datetime(2027, 6, 9, 18, 30, tzinfo=timezone.utc)
    assert workflow_filter("topup", now)["topup_eligibility_date"][
        "$lte"
    ] == ist_date_to_utc_midnight(date(2027, 6, 10))


async def test_independent_concurrent_rotations_and_retry(team):
    db, owner, employees, _ = team
    pool = [e.id for e, _ in employees]
    await AutoAssignment(db).save(
        AssignmentSettings(enabled=True, employee_ids=pool), owner
    )
    fresh = await make_lead(team, 0)
    assert fresh.assigned_to == pool[0]
    rows = []
    for i in range(1, 7):
        lead = await make_lead(team, i)
        await db.leads.update_one(
            {"_id": ObjectId(lead.id)},
            {
                "$set": {
                    "stage": "document_collection",
                    "assigned_to": None,
                    "auto_assignment_eligible": True,
                },
                "$unset": {
                    "assignment_reserved_employee": "",
                    "assignment_sequence": "",
                },
            },
        )
        rows.append(lead)
    fresh_cursor = (await AutoAssignment(db).settings())["sequence"]
    await asyncio.gather(
        *(AutoAssignment(db).assign("leads", r.id, owner) for r in rows)
    )
    assigned = (
        await db.leads.find({"stage": "document_collection"})
        .sort("assignment_sequence", -1)
        .to_list(10)
    )
    assert all("assignment_sequence" in r for r in assigned), [
        {
            k: v
            for k, v in r.items()
            if k.startswith("assignment")
            or k in {"assigned_to", "auto_assignment_eligible"}
        }
        for r in assigned
    ]
    assert [r["assignment_sequence"] for r in assigned] == list(range(-1, -7, -1))
    assert [r["assigned_to"] for r in assigned] == pool * 2
    await asyncio.gather(
        *(AutoAssignment(db).assign("leads", r.id, owner) for r in rows)
    )
    settings = await db.auto_assignment_settings.find_one({"_id": "default"})
    assert settings["sequence"] == fresh_cursor
    assert settings["document_collection_sequence"] == 6


async def workspace(team):
    db, owner, employees, _ = team
    _customer, app = await seed_identity(db, "Synthetic Customer")
    await db.applications.update_one(
        {"_id": ObjectId(app.id)}, {"$set": {"assigned_to": employees[0][0].id}}
    )
    service = DailyOperationsService(db)
    return (
        db,
        owner,
        app,
        service,
        await open_linked(
            service,
            OpenLinkedRequest(
                entity="application", record_id=app.id, require_submitted=True
            ),
            owner,
        ),
    )


async def test_move_idempotent_and_preserves_application(team):
    db, owner, app, service, row = await workspace(team)
    original = await db.applications.find_one({"_id": ObjectId(app.id)})
    again = await open_linked(
        service,
        OpenLinkedRequest(
            entity="application", record_id=app.id, require_submitted=True
        ),
        owner,
    )
    assert again["id"] == row["id"]
    assert await db.daily_follow_ups.count_documents({}) == 1
    assert await db.applications.find_one({"_id": ObjectId(app.id)}) == original
    await db.applications.update_one(
        {"_id": original["_id"]}, {"$set": {"status": "draft"}}
    )
    with pytest.raises(ConflictError):
        await open_linked(
            service,
            OpenLinkedRequest(
                entity="application", record_id=app.id, require_submitted=True
            ),
            owner,
        )


async def test_saved_disbursement_lists_totals_history_and_duplicate_version(team):
    db, owner, app, service, row = await workspace(team)
    p = financial(
        topup_enabled=True,
        topup_period="custom",
        topup_eligibility_date="2026-12-10",
        bank="Test Bank",
        assigned_to=row["assigned_to"],
    )
    p = p.model_copy(
        update={
            "customer_name": row["customer_name"],
            "customer_number": row["customer_number"],
        }
    )
    saved = await service.save("follow-ups", p, owner, row["id"], row["version"])
    assert saved["application_id"] == app.id
    assert saved["history"][-1]["after"]["approved_amount"] == 500000
    disburse = await service.list_records("follow-ups", owner, workflow="disburse")
    assert disburse["total"] == 1
    assert disburse["disbursement_totals"]["disbursed_amount"] == 450000
    with pytest.raises(ConflictError):
        await service.save("follow-ups", p, owner, row["id"], row["version"])
    assert await db.daily_follow_ups.count_documents({}) == 1


async def test_move_unauthorized(team):
    _db, _owner, app, service, _row = await workspace(team)
    other = team[2][1][1]
    with pytest.raises(ForbiddenError):
        await open_linked(
            service,
            OpenLinkedRequest(
                entity="application", record_id=app.id, require_submitted=True
            ),
            other,
        )


@pytest.mark.parametrize(
    "offset,enabled,period,expected",
    [
        (-1, True, "custom", 1),
        (0, True, "custom", 1),
        (1, True, "custom", 0),
        (-1, False, "custom", 0),
        (-1, True, "no", 0),
    ],
)
async def test_server_topup_date_and_disabled_filters(
    team, monkeypatch, offset, enabled, period, expected
):
    from datetime import timedelta

    import app.features.daily_operations.service as module

    db, owner, _app, service, row = await workspace(team)
    now = datetime(2027, 6, 10, 6, tzinfo=timezone.utc)
    p = financial(
        topup_enabled=True,
        topup_period="custom",
        topup_eligibility_date="2027-06-10",
        bank="Test Bank",
        assigned_to=row["assigned_to"],
    )
    p = p.model_copy(
        update={
            "customer_name": row["customer_name"],
            "customer_number": row["customer_number"],
        }
    )
    await service.save("follow-ups", p, owner, row["id"], row["version"])
    await db.daily_follow_ups.update_one(
        {"_id": ObjectId(row["id"])},
        {
            "$set": {
                "topup_enabled": enabled,
                "topup_period": period,
                "topup_eligibility_date": ist_date_to_utc_midnight(
                    date(2027, 6, 10) + timedelta(days=offset)
                ),
            }
        },
    )
    monkeypatch.setattr(module, "utc_now", lambda: now)
    result = await service.list_records(
        "follow-ups", owner, workflow="topup", search="Synthetic", page_size=1
    )
    assert result["total"] == expected
    assert len(result["items"]) == expected
    upcoming = await service.list_records(
        "follow-ups", owner, workflow="topup_upcoming"
    )
    assert upcoming["total"] == int(offset > 0 and enabled and period != "no")


async def test_targeted_api_move_readback_and_unauthenticated_denial(
    team, client, owner_headers
):
    db, _owner, app, _service, row = await workspace(team)
    path = "/api/v1/daily-operations/move-to-daily-update"
    request = {"entity": "application", "record_id": app.id, "require_submitted": True}
    assert (await client.post(path, json=request)).status_code == 401
    moved = await client.post(path, headers=owner_headers, json=request)
    assert moved.status_code == 200, moved.text
    assert moved.json()["data"]["id"] == row["id"]
    details = await client.get(
        f"/api/v1/daily-operations/application-summary/{app.id}", headers=owner_headers
    )
    assert details.status_code == 200, details.text
    assert details.json()["data"]["application_id"] == app.id
    listing = await client.get(
        "/api/v1/daily-operations/follow-ups?workflow=disburse", headers=owner_headers
    )
    assert listing.status_code == 200, listing.text
    assert listing.json()["data"]["total"] == 0
    await db.applications.update_one(
        {"_id": ObjectId(app.id)}, {"$set": {"status": "draft"}}
    )
    rejected = await client.post(
        path, headers=owner_headers, json={**request, "require_submitted": False}
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["data"]["id"] == row["id"]
    assert (await db.applications.find_one({"_id": ObjectId(app.id)}))["status"] == "draft"


async def test_insurance_application_cannot_receive_loan_disbursement(team):
    db, owner, app, service, row = await workspace(team)
    await db.applications.update_one(
        {"_id": ObjectId(app.id)}, {"$set": {"product_category": "insurance"}}
    )
    p = financial(bank="Test Bank", assigned_to=row["assigned_to"]).model_copy(
        update={
            "customer_name": row["customer_name"],
            "customer_number": row["customer_number"],
        }
    )
    with pytest.raises(ValidationError, match="linked loan application"):
        await service.save("follow-ups", p, owner, row["id"], row["version"])
    saved = await db.daily_follow_ups.find_one({"_id": ObjectId(row["id"])})
    assert not saved.get("approved_amount")
