"""Owner writes must change the same ownership used by employee reads.

Disposable replica-set data only; no production identity or connection is used.
"""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from app.core.exceptions import ConflictError
from app.features.access_control.models import RolePermission
from app.features.auth.models import User
from app.features.customer.registration_ownership import RegistrationOwnership
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.features.leads.bulk_assignment import execute, record_list
from app.features.leads.models import Lead
from app.features.workflow_engine.models import ApplicationWorkflow, LoanCaseDetails
from app.security.pin import hash_pin
from app.utils.datetime import utc_now
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_unified_operations import insert, seed_team
from test_workflow import _login

mock_db = mongo_fixture
partner_replica_db = replica_fixture


@pytest.fixture
async def reassignment_world(client, mock_db, owner_headers):
    owner, team = await seed_team(mock_db)
    ids = [e.require_id() for e, _ in team]
    await AutoAssignment(mock_db).save(AssignmentSettings(enabled=True, employee_ids=ids), owner)
    product = await _seed_product_and_form(mock_db)
    user = User(mobile="9700050111", role="customer", is_mobile_verified=True,
                pin_hash=hash_pin("0472"))
    uid = await insert(mock_db, "users", user)
    await mock_db.users.update_one({"_id": ObjectId(uid)}, {"$set": {"registration_method": "mobile_pin"}})
    login = await client.post("/api/v1/auth/pin/login", json={"mobile": user.mobile, "pin": "0472"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    apps = []
    for _ in range(2):
        result = await client.post("/api/v1/applications", headers=headers, json={
            "product_category": "loan", "product_id": product["product_id"],
            "request_key": str(uuid4()), "resume_draft": False,
        })
        assert result.status_code == 200, result.text
        apps.append(result.json()["data"])
    employees = [await _login(client, u.mobile, "InitialPass1!") for _, u in team]
    assert all(a["assigned_to"] == ids[0] for a in apps)
    return owner, ids, uid, headers, apps, employees


async def assert_visibility(client, db, apps, employees, target):
    for index, headers in enumerate(employees):
        listing = await client.get("/api/v1/applications", headers=headers)
        assert listing.status_code == 200, listing.text
        listed = {row["id"] for row in listing.json()["data"]}
        for app in apps:
            detail = await client.get(f"/api/v1/applications/{app['id']}", headers=headers)
            assert detail.status_code == (200 if index == target else 403), detail.text
            assert (app["id"] in listed) == (index == target)
        collection = await client.get("/api/v1/leads/document-collection/grouped", headers=headers)
        assert collection.status_code == 200, collection.text
        assert collection.json()["data"]["total"] == (1 if index == target else 0)
        assert sum(row["application_count"] for row in collection.json()["data"]["items"]) == (len(apps) if index == target else 0)
    for app in apps:
        row = await db.applications.find_one({"_id": ObjectId(app["id"])})
        assert row["assigned_to"] == apps[0]["expected_employee"]


@pytest.mark.parametrize("profile", [False, True])
@pytest.mark.parametrize("path", ["individual", "bulk"])
async def test_owner_reassignment_changes_authoritative_owner_and_visibility(
    client, mock_db, owner_headers, reassignment_world, profile, path,
):
    owner, ids, uid, headers, apps, employees = reassignment_world
    cid = None
    if profile:
        response = await client.post("/api/v1/customers/me", headers=headers, json={"full_name": "Synthetic reassignment customer"})
        assert response.status_code == 200, response.text
        cid = response.json()["data"]["id"]
    for target in [1, 2]:
        if path == "individual":
            response = await client.post(f"/api/v1/applications/{apps[0]['id']}/assign", headers=owner_headers, json={"employee_id": ids[target]})
            assert response.status_code == 200, response.text
            assert response.json()["data"]["assigned_to"] == ids[target]
        else:
            records = record_list("applications", [apps[0]["id"]])
            preview = await execute(mock_db, owner, records, ids[target], True, "bulk", None)
            assert preview["eligible"] == 1, preview
            result = await execute(mock_db, owner, records, ids[target], True, "bulk", preview["preview_id"])
            assert result["assigned"] == 1, result
            retry = await execute(mock_db, owner, records, ids[target], True, "bulk", preview["preview_id"])
            assert retry["assigned"] == 1, retry
        canonical = await mock_db["customers" if cid else "users"].find_one({"_id": ObjectId(cid or uid)})
        assert canonical["primary_employee_id" if cid else "registration_primary_employee_id"] == ids[target]
        apps[0]["expected_employee"] = ids[target]
        await assert_visibility(client, mock_db, apps, employees, target)
    assert await mock_db.applications.count_documents({"user_id": uid}) == 2
    assert (await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"}))["sequence"] == 1
    history = await mock_db.audit_logs.find({"event_type": "customer_primary_reassigned"}).to_list(None)
    assert [(h["metadata"]["previous_employee_id"], h["metadata"]["employee_id"]) for h in history] == [(ids[0], ids[1]), (ids[1], ids[2])]


async def test_bulk_repairs_previous_partial_write_without_skipping(client, mock_db, reassignment_world):
    owner, ids, uid, _, apps, employees = reassignment_world
    # Reproduce the old writer: only the raw application gets the new employee.
    await mock_db.applications.update_one({"_id": ObjectId(apps[0]["id"])}, {"$set": {"assigned_to": ids[1]}})
    assert (await mock_db.users.find_one({"_id": ObjectId(uid)}))["registration_primary_employee_id"] == ids[0]
    assert (await client.get(f"/api/v1/applications/{apps[0]['id']}", headers=employees[1])).status_code == 403
    records = record_list("applications", [apps[0]["id"]])
    preview = await execute(mock_db, owner, records, ids[1], True, "bulk", None)
    assert preview["eligible"] == 1, preview
    # Preview documents issued before this fix carry no canonical revision fence.
    await mock_db.assignment_previews.update_one({"_id": ObjectId(preview["preview_id"])}, {"$unset": {"records.0.assignment_subject": ""}})
    obsolete = await execute(mock_db, owner, records, ids[1], True, "bulk", preview["preview_id"])
    assert obsolete["skipped"] == 1 and obsolete["assigned"] == 0, obsolete
    assert (await mock_db.users.find_one({"_id": ObjectId(uid)}))["registration_primary_employee_id"] == ids[0]
    preview = await execute(mock_db, owner, records, ids[1], True, "bulk", None)
    result = await execute(mock_db, owner, records, ids[1], True, "bulk", preview["preview_id"])
    assert result["assigned"] == 1, result
    apps[0]["expected_employee"] = ids[1]
    await assert_visibility(client, mock_db, apps, employees, 1)


@pytest.mark.parametrize("state", ["invalid", "missing", "inactive", "disabled_login"])
async def test_invalid_target_preserves_canonical_and_mirrors(client, mock_db, owner_headers, reassignment_world, state):
    _, ids, uid, _, apps, _ = reassignment_world
    if state == "inactive":
        await mock_db.employees.update_one({"_id": ObjectId(ids[1])}, {"$set": {"status": "inactive"}})
    if state == "disabled_login":
        employee = await mock_db.employees.find_one({"_id": ObjectId(ids[1])})
        await mock_db.users.update_one({"_id": ObjectId(employee["user_id"])}, {"$set": {"status": "disabled"}})
    target = "bad-id" if state == "invalid" else str(ObjectId()) if state == "missing" else ids[1]
    before = await mock_db.applications.find({"user_id": uid}).to_list(None)
    response = await client.post(f"/api/v1/applications/{apps[0]['id']}/assign", headers=owner_headers, json={"employee_id": target})
    assert response.status_code in {400, 422}, response.text
    assert await mock_db.applications.find({"user_id": uid}).to_list(None) == before
    assert (await mock_db.users.find_one({"_id": ObjectId(uid)}))["registration_primary_employee_id"] == ids[0]


@pytest.mark.parametrize("path", ["individual", "bulk"])
async def test_mirror_failure_rolls_back_all_writes(client, mock_db, owner_headers, reassignment_world, monkeypatch, path):
    owner, ids, uid, _, apps, _ = reassignment_world
    before = await mock_db.applications.find({"user_id": uid}).to_list(None)
    original = RegistrationOwnership.mirror

    async def fail_after_mirror(self, *args, **kwargs):
        await original(self, *args, **kwargs)
        raise ConflictError("Synthetic mirror failure")

    monkeypatch.setattr(RegistrationOwnership, "mirror", fail_after_mirror)
    if path == "individual":
        response = await client.post(f"/api/v1/applications/{apps[0]['id']}/assign", headers=owner_headers, json={"employee_id": ids[1]})
        assert response.status_code == 409, response.text
    else:
        records = record_list("applications", [apps[0]["id"]])
        preview = await execute(mock_db, owner, records, ids[1], True, "bulk", None)
        result = await execute(mock_db, owner, records, ids[1], True, "bulk", preview["preview_id"])
        assert result["failed"] == 1 and result["assigned"] == 0
        assert await mock_db.audit_logs.count_documents({"event_type": "crm_bulk_assigned"}) == 0
    assert await mock_db.applications.find({"user_id": uid}).to_list(None) == before
    assert (await mock_db.users.find_one({"_id": ObjectId(uid)}))["registration_primary_employee_id"] == ids[0]
    assert await mock_db.audit_logs.count_documents({"event_type": "customer_primary_reassigned"}) == 0


async def test_concurrent_previews_commit_one_owner_and_new_intake_inherits_it(client, mock_db, reassignment_world):
    owner, ids, uid, headers, apps, employees = reassignment_world
    records = record_list("applications", [apps[0]["id"]])
    previews = [await execute(mock_db, owner, records, target, True, "bulk", None) for target in ids[1:]]
    results = await asyncio.gather(*[
        execute(mock_db, owner, records, target, True, "bulk", preview["preview_id"])
        for target, preview in zip(ids[1:], previews, strict=True)
    ])
    assert sum(result["assigned"] for result in results) == 1, results
    current = await mock_db.users.find_one({"_id": ObjectId(uid)})
    target = current["registration_primary_employee_id"]
    apps[0]["expected_employee"] = target
    await assert_visibility(client, mock_db, apps, employees, ids.index(target))
    new = await client.post("/api/v1/applications", headers=headers, json={
        "product_category": "loan", "product_id": apps[0]["product_id"],
        "request_key": str(uuid4()), "resume_draft": False,
    })
    assert new.status_code == 200 and new.json()["data"]["assigned_to"] == target, new.text
    assert await mock_db.audit_logs.count_documents({"event_type": "crm_bulk_assigned"}) == 1
    assert (await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"}))["sequence"] == 1


async def test_employee_and_foreign_customer_cannot_change_owner(client, mock_db, reassignment_world):
    _, ids, uid, customer_headers, apps, employees = reassignment_world
    for headers in [employees[0], employees[1], customer_headers]:
        response = await client.post(f"/api/v1/applications/{apps[0]['id']}/assign", headers=headers, json={"employee_id": ids[1]})
        assert response.status_code == 403, response.text
    assert (await mock_db.users.find_one({"_id": ObjectId(uid)}))["registration_primary_employee_id"] == ids[0]


@pytest.mark.parametrize("module,profile", [("lead", False), ("lead", True), ("loan", True)])
async def test_linked_lead_and_loan_assignment_use_same_customer_owner(
    client, mock_db, owner_headers, reassignment_world, module, profile,
):
    _, ids, uid, headers, apps, employees = reassignment_world
    cid = None
    if profile:
        response = await client.post("/api/v1/customers/me", headers=headers, json={"full_name": "Synthetic linked customer"})
        assert response.status_code == 200, response.text
        cid = response.json()["data"]["id"]
    lead = Lead(lead_code="SYNTHETIC-LINKED-LEAD", full_name="Synthetic linked lead",
                mobile="9700050111", source_id=str(ObjectId()), product_category="loan",
                product_id=apps[0]["product_id"], customer_id=cid, user_id=uid,
                assigned_to=ids[0], stage="document_collection")
    lid = await insert(mock_db, "leads", lead)
    await mock_db.applications.update_one({"_id": ObjectId(apps[0]["id"])}, {"$set": {"lead_id": lid}})
    if module == "loan":
        case = ApplicationWorkflow(case_code="SYNTHETIC-LOAN", case_type="loan",
                                   application_id=apps[0]["id"], customer_id=cid,
                                   product_id=apps[0]["product_id"], product_category="loan",
                                   assigned_to=ids[0], current_status="new_customer", loan_details=LoanCaseDetails(),
                                   moved_to_loan_management_at=utc_now())
        case_id = await insert(mock_db, "application_workflows", case)
        path = f"/api/v1/loan-cases/{case_id}/assign"
    else:
        path = f"/api/v1/leads/{lid}/assign"
    response = await client.post(path, headers=owner_headers, json={"employee_id": ids[1]})
    assert response.status_code == 200, response.text
    apps[0]["expected_employee"] = ids[1]
    # Lead assignment intentionally retains its existing stage transition, so
    # inspect application APIs rather than asserting an unchanged intake count.
    for index, employee_headers in enumerate(employees):
        for app in apps:
            detail = await client.get(f"/api/v1/applications/{app['id']}", headers=employee_headers)
            assert detail.status_code == (200 if index == 1 else 403), detail.text
        if module == "lead":
            listing = await client.get("/api/v1/leads?stage=assigned", headers=employee_headers)
            assert listing.status_code == 200, listing.text
            assert (lid in {row["id"] for row in listing.json()["data"]}) == (index == 1), listing.text
        else:
            listing = await client.get("/api/v1/loan-cases", headers=employee_headers)
            assert listing.status_code == 200, listing.text
            assert (case_id in {row["id"] for row in listing.json()["data"]}) == (index == 1), listing.text
    assert await mock_db.applications.count_documents({"user_id": uid, "assigned_to": ids[1]}) == 2
    assert (await mock_db.leads.find_one({"_id": ObjectId(lid)}))["assigned_to"] == ids[1]
    if module == "loan":
        assert (await mock_db.application_workflows.find_one({"_id": ObjectId(case_id)}))["assigned_to"] == ids[1]


@pytest.mark.parametrize("workflow", ["normal", "reeligible", "rejected", "disburse", "topup"])
async def test_daily_workflow_views_and_badges_follow_reassignment_without_history_changes(
    client, mock_db, owner_headers, reassignment_world, workflow,
):
    _, ids, _, _, apps, employees = reassignment_world
    permission = await mock_db.permissions.find_one({"module": "daily_operations", "resource": "follow-ups"})
    for employee_id in ids:
        role = await mock_db.employee_roles.find_one({"employee_id": employee_id})
        await insert(mock_db, "role_permissions", RolePermission(role_id=role["role_id"], permission_id=str(permission["_id"]), granted_actions=["view", "create", "edit"]))
    linked = []
    for app in apps:
        response = await client.post("/api/v1/daily-operations/linked-follow-up", headers=owner_headers, json={"entity": "application", "record_id": app["id"]})
        assert response.status_code == 200, response.text
        linked.append(response.json()["data"]["id"])
    changes = {"status": "REJECTED", "status_label": "REJECTED"} if workflow == "rejected" else {"reeligible_state": "ready"} if workflow == "reeligible" else {}
    if workflow in {"disburse", "topup"}:
        changes = {"status": "DISBURSE", "status_label": "DISBURSE", "approved_bank_name": "Synthetic Bank", "approved_amount": 1000, "disbursed_amount": 900, "disbursed_at": utc_now(), "topup_enabled": True, "topup_period": "3", "topup_eligibility_date": utc_now() - timedelta(days=1)}
    await mock_db.daily_follow_ups.update_many({"_id": {"$in": [ObjectId(value) for value in linked]}}, {"$set": changes or {"reeligible_state": "none"}})
    before = {str(row["_id"]): row for row in await mock_db.daily_follow_ups.find({}).to_list(None)}
    response = await client.post(f"/api/v1/applications/{apps[0]['id']}/assign", headers=owner_headers, json={"employee_id": ids[1]})
    assert response.status_code == 200, response.text
    for index, headers in enumerate(employees):
        listing = await client.get(f"/api/v1/daily-operations/follow-ups?workflow={workflow}&customer_view=false", headers=headers)
        assert listing.status_code == 200, listing.text
        assert listing.json()["data"]["total"] == (2 if index == 1 else 0), listing.text
        counts = await client.get("/api/v1/daily-operations/follow-up-counts", headers=headers)
        assert counts.status_code == 200, counts.text
        assert counts.json()["data"][workflow] == ((2 if workflow in {"disburse", "topup"} else 1) if index == 1 else 0), counts.text
    for row in await mock_db.daily_follow_ups.find({}).to_list(None):
        assert row["assigned_to"] == ids[1]
        for field in ["history", "remarks", "status", "approved_amount", "disbursed_amount", "application_id"]:
            assert row.get(field) == before[str(row["_id"])].get(field)
