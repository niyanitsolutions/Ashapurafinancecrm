# ruff: noqa: F811
"""Regression for the exact authorization correction and rejection isolation."""

import pytest
from app.core.exceptions import ForbiddenError
from app.features.leads.service import LeadService
from bson import ObjectId
from test_case_status_control import _seed_workflow_definitions
from test_leads import _login
from test_unified_operations import make_lead, seed_identity, team  # noqa: F401


@pytest.mark.parametrize(
    "grants,allowed",
    [(["view", "edit"], True), (["view"], False), (["edit"], False), ([], False)],
)
async def test_stage_and_direct_application_require_both_grants(team, grants, allowed):
    db, _owner, employees, _ = team
    employee, actor = employees[0]
    role = await db.employee_roles.find_one({"employee_id": employee.id})
    permission = await db.permissions.find_one({"module": "leads", "resource": "leads"})
    await db.role_permissions.update_one(
        {"role_id": role["role_id"], "permission_id": str(permission["_id"])},
        {"$set": {"granted_actions": grants}},
    )
    lead = await make_lead(team, 901)
    await db.leads.update_one(
        {"_id": ObjectId(lead.id)},
        {"$set": {"assigned_to": employee.id, "stage": "document_collection"}},
    )
    _, application = await seed_identity(db)
    await db.applications.update_one(
        {"_id": ObjectId(application.id)}, {"$set": {"assigned_to": employee.id}}
    )
    service = LeadService(db)
    if allowed:
        await _seed_workflow_definitions(db)
        assert (await service.set_stage(lead.id, "assigned", actor)).stage == "assigned"
        await service.move_lead_less_application_to_loan_management(
            application.id, actor
        )
    else:
        with pytest.raises(ForbiddenError, match="View and Edit"):
            await service.set_stage(lead.id, "assigned", actor)
        with pytest.raises(ForbiddenError, match="View and Edit"):
            await service.move_lead_less_application_to_loan_management(
                application.id, actor
            )
        assert (await db.leads.find_one({"_id": ObjectId(lead.id)}))[
            "stage"
        ] == "document_collection"
        assert not await db.application_workflows.count_documents({})


async def test_reject_keeps_original_service_behavior_and_route_hierarchy(team, client):
    db, _, employees, _ = team
    employee, actor = employees[0]
    role = await db.employee_roles.find_one({"employee_id": employee.id})
    permission = await db.permissions.find_one({"module": "leads", "resource": "leads"})
    await db.role_permissions.update_one(
        {"role_id": role["role_id"], "permission_id": str(permission["_id"])},
        {"$set": {"granted_actions": ["edit"]}},
    )
    lead = await make_lead(team, 902)
    await db.leads.update_one(
        {"_id": ObjectId(lead.id)},
        {"$set": {"assigned_to": employee.id, "stage": "assigned"}},
    )
    headers = await _login(client, actor.mobile)
    denied = await client.post(
        f"/api/v1/leads/{lead.id}/stage",
        headers=headers,
        json={"stage": "document_collection"},
    )
    assert denied.status_code == 403
    rejected = await client.post(
        f"/api/v1/leads/{lead.id}/reject",
        headers=headers,
        json={"reason": "Synthetic unchanged rejection behavior"},
    )
    # The existing engine requires View for route Edit/Reject. The rejection service
    # itself retains its original ownership-only boundary, unlike set_stage.
    assert rejected.status_code == 403, rejected.text
    assert (
        await LeadService(db).reject_lead(lead.id, "Synthetic rejection", actor)
    ).stage == "rejected"


async def test_both_update_services_keep_record_ownership(team):
    db, owner, employees, _ = team
    lead = await make_lead(team, 903)
    await db.leads.update_one(
        {"_id": ObjectId(lead.id)},
        {"$set": {"assigned_to": employees[1][0].id, "stage": "document_collection"}},
    )
    _, application = await seed_identity(db)
    await db.applications.update_one(
        {"_id": ObjectId(application.id)}, {"$set": {"assigned_to": employees[1][0].id}}
    )
    service = LeadService(db)
    await _seed_workflow_definitions(db)
    with pytest.raises(ForbiddenError, match="assigned to you"):
        await service.set_stage(lead.id, "assigned", employees[0][1])
    with pytest.raises(ForbiddenError, match="assigned to you"):
        await service.move_lead_less_application_to_loan_management(
            application.id, employees[0][1]
        )
    assert (await service.set_stage(lead.id, "assigned", owner)).stage == "assigned"
    await service.move_lead_less_application_to_loan_management(application.id, owner)
