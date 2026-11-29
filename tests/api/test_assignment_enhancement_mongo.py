# ruff: noqa: F811
"""Real replica-set MongoDB race checks in an owned disposable database."""

import asyncio

import pytest
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.features.leads.bulk_assignment import execute, record_list
from app.features.leads.indexes import ensure_lead_indexes
from bson import ObjectId
from test_leads import _lead_master_data
from test_pin_mongo_integration import pin_mongo  # noqa: F401
from test_unified_operations import make_lead, seed_team


async def test_offboarding_and_intake_cannot_both_claim_employee(pin_mongo, mock_redis):
    from app.core.exceptions import ConflictError
    from app.features.employee.service import EmployeeService

    db = pin_mongo
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    master = await _lead_master_data(db)
    eid = employees[0][0].require_id()
    await AutoAssignment(db).save(
        AssignmentSettings(enabled=True, employee_ids=[eid]), owner
    )
    service = EmployeeService(db, mock_redis)
    lead, outcome = await asyncio.gather(
        make_lead((db, owner, employees, master), 97),
        service.deactivate_employee(eid, owner, review_workload=True),
        return_exceptions=True,
    )
    assert not isinstance(lead, BaseException)
    row = await db.leads.find_one({"_id": ObjectId(lead.require_id())})
    employee = await db.employees.find_one({"_id": ObjectId(eid)})
    if employee["status"] == "inactive":
        assert row.get("assigned_to") is None
    else:
        assert isinstance(outcome, ConflictError)


async def test_manual_assignment_and_reviewed_deactivation_contend(pin_mongo, mock_redis):
    from app.core.exceptions import ConflictError, ValidationError
    from app.features.employee.service import EmployeeService
    from app.features.leads.service import LeadService

    db = pin_mongo
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    master = await _lead_master_data(db)
    target = employees[0][0].require_id()
    lead = await make_lead((db, owner, employees, master), 96)
    service = LeadService(db)
    assigned, deactivated = await asyncio.gather(
        service.assign_lead(lead.require_id(), target, owner),
        EmployeeService(db, mock_redis).deactivate_employee(target, owner, review_workload=True),
        return_exceptions=True,
    )
    current = await service.get_lead(lead.require_id())
    active = await AutoAssignment(db).active(target)
    if active:
        assert current.assigned_to == target and isinstance(deactivated, ConflictError)
    else:
        assert current.assigned_to != target and isinstance(assigned, (ConflictError, ValidationError))
        with pytest.raises(ValidationError, match="inactive"):
            await service.assign_lead(lead.require_id(), target, owner)


async def test_offboarding_workload_conflict_rolls_back(pin_mongo, mock_redis):
    from app.core.exceptions import ConflictError
    from app.features.employee.service import EmployeeService
    from app.features.leads.service import LeadService

    db = pin_mongo
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    master = await _lead_master_data(db)
    eid = employees[0][0].require_id()
    lead = await make_lead((db, owner, employees, master), 98)
    await LeadService(db).assign_lead(lead.require_id(), eid, owner)
    service = EmployeeService(db, mock_redis)
    with pytest.raises(ConflictError, match="Assigned work changed"):
        await service.deactivate_employee(eid, owner, review_workload=True)
    assert await AutoAssignment(db).active(eid)
    await LeadService(db).assign_lead(
        lead.require_id(), employees[1][0].require_id(), owner
    )
    inactive = await service.deactivate_employee(eid, owner, review_workload=True)
    assert inactive.status == "inactive"
    assert not await AutoAssignment(db).active(eid)


async def test_offboarding_and_handover_do_not_commit_to_inactive_receiver(
    pin_mongo, mock_redis
):
    from app.features.daily_operations.handover import (
        Reference,
        TransferRequest,
        transfer,
    )
    from app.features.employee.service import EmployeeService
    from app.features.leads.service import LeadService

    db = pin_mongo
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    master = await _lead_master_data(db)
    source, target = [employee.require_id() for employee, _ in employees[:2]]
    record = await make_lead((db, owner, employees, master), 99)
    await LeadService(db).assign_lead(record.require_id(), source, owner)
    saved = await db.leads.find_one({"_id": ObjectId(record.require_id())})
    request = TransferRequest(
        records=[
            Reference(
                collection="leads",
                id=record.require_id(),
                version=saved.get("version", 1),
            )
        ],
        employee_id=target,
        request_id="offboarding-race-fixture",
    )
    handover, deactivation = await asyncio.gather(
        transfer(db, owner, request),
        EmployeeService(db, mock_redis).deactivate_employee(
            target, owner, review_workload=True
        ),
        return_exceptions=True,
    )
    final = await db.leads.find_one({"_id": saved["_id"]})
    receiving = await db.employees.find_one({"_id": ObjectId(target)})
    if receiving["status"] == "inactive":
        assert final["assigned_to"] == source
        assert isinstance(handover, Exception)
    else:
        assert final["assigned_to"] == target
        assert isinstance(deactivation, Exception)


async def test_real_bulk_preview_concurrent_confirmation_and_rotation_are_independent(
    pin_mongo,
):
    db = pin_mongo
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    master = await _lead_master_data(db)
    pool = [e.require_id() for e, _ in employees]
    await AutoAssignment(db).save(
        AssignmentSettings(enabled=True, employee_ids=pool), owner
    )
    leads = await asyncio.gather(
        *(make_lead((db, owner, employees, master), i) for i in range(8))
    )
    records = record_list("leads", [lead.require_id() for lead in leads])
    selected = pool[1]
    preview = await execute(db, owner, records, selected, True, "bulk", None)
    await asyncio.gather(
        *(
            execute(db, owner, records, selected, True, "bulk", preview["preview_id"])
            for _ in range(5)
        )
    )
    assert await db.leads.count_documents({"assigned_to": selected}) == 8
    expected_events = preview[
        "eligible"
    ]  # Already-owned rows are skipped, never re-audited.
    assert (
        await db.audit_logs.count_documents({"event_type": "crm_bulk_assigned"})
        == expected_events
    )
    assert await db.leads.count_documents({}) == 8
    assert (await AutoAssignment(db).settings())["sequence"] == 8
    assert not await db.leads.count_documents({"stage": {"$ne": "fresh"}})
    assert (
        await db.assignment_previews.count_documents(
            {"_id": ObjectId(preview["preview_id"])}
        )
        == 1
    )
