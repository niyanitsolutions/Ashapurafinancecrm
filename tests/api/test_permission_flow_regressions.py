"""Permission-flow checks use synthetic data and the existing catalogue/evaluator."""

from unittest.mock import AsyncMock

import pytest
from app.features.access_control.models import (
    EmployeeRole,
    Permission,
    Role,
    RolePermission,
)
from app.features.access_control.permission_engine import PermissionEngine
from app.features.auth.models import User
from app.features.dashboard.models import NavItem
from app.utils.helpers import to_object_id
from test_leads import _create_employee
from test_workflow import _login


async def add(db, collection, model):
    return str(
        (await db[collection].insert_one(model.model_dump(exclude={"id"}))).inserted_id
    )


@pytest.fixture
async def flow_actor(client, mock_db, owner_headers, master_data):
    employee = await _create_employee(client, owner_headers, master_data)
    headers = await _login(client, "9511111111", "InitialPass1!")
    user = User.model_validate(
        await mock_db.users.find_one({"_id": to_object_id(employee["user_id"])})
    )
    role_id = await add(mock_db, "roles", Role(name="Synthetic flow role"))
    await add(
        mock_db,
        "employee_roles",
        EmployeeRole(employee_id=employee["id"], role_id=role_id),
    )
    return employee, user, headers, role_id


@pytest.mark.parametrize("module", ["loan_management", "insurance_management"])
async def test_catalogue_distinguishes_missing_stage_from_explicit_denial(
    client, mock_db, flow_actor, module
):
    _, _, headers, role_id = flow_actor
    parent = await add(
        mock_db,
        "permissions",
        Permission(module=module, resource="applications", actions=["view", "edit"]),
    )
    await add(
        mock_db,
        "permissions",
        Permission(
            module=module,
            resource="applications.credit_evaluation",
            parent_resource="applications",
            actions=["view", "edit"],
        ),
    )
    child = await add(
        mock_db,
        "permissions",
        Permission(
            module=module,
            resource="applications.rejected",
            parent_resource="applications",
            actions=["view", "edit"],
        ),
    )
    await add(
        mock_db,
        "role_permissions",
        RolePermission(
            role_id=role_id, permission_id=parent, granted_actions=["view", "edit"]
        ),
    )
    await add(
        mock_db,
        "role_permissions",
        RolePermission(
            role_id=role_id, permission_id=child, denied_actions=["view", "edit"]
        ),
    )
    response = await client.get("/api/v1/my-permissions", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert f"{module}:applications.new_customer" not in data["catalog"]
    assert data["grants"][f"{module}:applications.credit_evaluation"] == [
        "view",
        "edit",
    ]
    assert f"{module}:applications.rejected" in data["catalog"]
    assert f"{module}:applications.rejected" not in data["grants"]


async def test_tab_only_grant_exposes_module_navigation_without_granting_siblings(
    client, mock_db, flow_actor
):
    _, _, headers, role_id = flow_actor
    await add(
        mock_db,
        "permissions",
        Permission(module="loan_management", resource="applications", actions=["view"]),
    )
    child = await add(
        mock_db,
        "permissions",
        Permission(
            module="loan_management",
            resource="applications.credit_evaluation",
            parent_resource="applications",
            actions=["view"],
        ),
    )
    await add(
        mock_db,
        "role_permissions",
        RolePermission(role_id=role_id, permission_id=child, granted_actions=["view"]),
    )
    await add(
        mock_db,
        "nav_items",
        NavItem(
            key="loan_cases",
            label="Loan Management",
            route="/loan-management",
            required_module="loan_management",
            required_resource="applications",
            required_action="view",
        ),
    )
    response = await client.get("/api/v1/dashboard/nav", headers=headers)
    assert response.status_code == 200, response.text
    assert "loan_cases" in {row["key"] for row in response.json()["data"]}
    assert (
        await client.get("/api/v1/loan-cases?status=credit_evaluation", headers=headers)
    ).status_code == 200
    assert (
        await client.get("/api/v1/loan-cases?status=new_customer", headers=headers)
    ).status_code == 403


async def test_snapshot_reuses_reads_but_matches_live_evaluation_and_does_not_survive_request(
    mock_db, flow_actor
):
    _, user, _, role_id = flow_actor
    parent = await add(
        mock_db,
        "permissions",
        Permission(
            module="leads",
            resource="leads",
            actions=["view", "create", "edit", "assign"],
        ),
    )
    await add(
        mock_db,
        "role_permissions",
        RolePermission(
            role_id=role_id, permission_id=parent, granted_actions=["view", "edit"]
        ),
    )
    engine = PermissionEngine(mock_db)
    engine._employees.find_by_user_id = AsyncMock(
        wraps=engine._employees.find_by_user_id
    )
    engine._employee_roles.find_for_employee = AsyncMock(
        wraps=engine._employee_roles.find_for_employee
    )
    engine._role_permissions.find_for_roles = AsyncMock(
        wraps=engine._role_permissions.find_for_roles
    )
    catalog = await engine._permissions.find_many({}, limit=1000)
    await engine.prepare_snapshot(user, catalog)
    for action in ["view", "edit", "create", "assign"]:
        assert await engine.has_permission(
            user, module="leads", resource="leads", action=action
        ) == await PermissionEngine(mock_db).has_permission(
            user, module="leads", resource="leads", action=action
        )
    assert engine._employees.find_by_user_id.await_count == 1
    assert engine._employee_roles.find_for_employee.await_count == 1
    assert engine._role_permissions.find_for_roles.await_count == 1
    await mock_db.role_permissions.update_many({}, {"$set": {"granted_actions": []}})
    assert not await PermissionEngine(mock_db).has_permission(
        user, module="leads", resource="leads", action="view"
    )


@pytest.mark.parametrize("authorization", [None, "Bearer invalid-token"])
async def test_permission_snapshot_requires_a_valid_session(client, authorization):
    response = await client.get(
        "/api/v1/my-permissions",
        headers={"Authorization": authorization} if authorization else {},
    )
    assert response.status_code == 401


@pytest.mark.parametrize("actions", [[], ["view"]])
async def test_employee_document_upload_requires_edit(
    client, mock_db, flow_actor, actions
):
    _, _, headers, role_id = flow_actor
    permission = await add(
        mock_db,
        "permissions",
        Permission(module="customer", resource="customers", actions=["view", "edit"]),
    )
    await add(
        mock_db,
        "role_permissions",
        RolePermission(
            role_id=role_id, permission_id=permission, granted_actions=actions
        ),
    )
    application_id = "a" * 24
    document_type = "b" * 24
    for suffix, payload in [
        (
            "/upload-url",
            {
                "document_type_id": document_type,
                "file_name": "audit.pdf",
                "content_type": "application/pdf",
            },
        ),
        (
            "",
            {
                "document_type_id": document_type,
                "file_name": "audit.pdf",
                "s3_key": "untrusted",
                "content_type": "application/pdf",
            },
        ),
    ]:
        response = await client.post(
            f"/api/v1/applications/{application_id}/documents{suffix}",
            headers=headers,
            json=payload,
        )
        assert response.status_code == 403, response.text


async def test_deactivated_role_stops_authorizing_without_deleting_saved_grants(
    client, mock_db, flow_actor, owner_headers
):
    _, _, headers, role_id = flow_actor
    permission = await add(
        mock_db,
        "permissions",
        Permission(module="leads", resource="leads", actions=["view"]),
    )
    await add(
        mock_db,
        "role_permissions",
        RolePermission(
            role_id=role_id, permission_id=permission, granted_actions=["view"]
        ),
    )
    assert (await client.get("/api/v1/leads", headers=headers)).status_code == 200
    await mock_db.roles.update_one(
        {"_id": to_object_id(role_id)}, {"$set": {"status": "inactive"}}
    )
    assert (await client.get("/api/v1/leads", headers=headers)).status_code == 403
    snapshot = (await client.get("/api/v1/my-permissions", headers=headers)).json()[
        "data"
    ]
    assert "leads:leads" not in snapshot["grants"]
    assert (
        await mock_db.role_permissions.count_documents(
            {"role_id": role_id, "is_deleted": False}
        )
        == 1
    )
    assert (await client.get("/api/v1/leads", headers=owner_headers)).status_code == 200
