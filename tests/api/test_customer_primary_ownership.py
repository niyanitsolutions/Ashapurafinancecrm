"""Customer ownership consumes one rotation slot across normal Partner drafts."""

import asyncio

from app.features.customer.ownership import CustomerOwnership
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_daily_commission_workflow import private_store as store_fixture
from test_partner_referrals import manual_draft, setup_referral
from test_unified_operations import seed_team

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture


async def test_registered_identity_drafts_share_owner_before_and_after_profile(client, mock_db, owner_headers):
    from uuid import uuid4

    from app.features.auth.models import User
    from app.security.pin import hash_pin

    owner, team = await seed_team(mock_db)
    employee_ids = [item[0].require_id() for item in team[:2]]
    await AutoAssignment(mock_db).save(AssignmentSettings(enabled=True, employee_ids=employee_ids), owner)
    personal = await _seed_product_and_form(mock_db)
    business = await _seed_product_and_form(mock_db)
    user = User(mobile="9700050077", role="customer", is_mobile_verified=True, registration_method="mobile_pin", pin_hash=hash_pin("0472"))
    uid = (await mock_db.users.insert_one(user.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    await mock_db.users.update_one({"_id": uid}, {"$set": {"registration_method": "mobile_pin"}})
    login = await client.post("/api/v1/auth/pin/login", json={"mobile": user.mobile, "pin": "0472"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    credentials = await mock_db.users.find_one({"_id": uid})
    apps = []
    for product in [personal, personal, business]:
        body = {"product_category": "loan", "product_id": product["product_id"], "request_key": str(uuid4()), "resume_draft": False}
        response = await client.post("/api/v1/applications", headers=headers, json=body)
        assert response.status_code == 200, response.text
        app = response.json()["data"]
        retry = await client.post("/api/v1/applications", headers=headers, json=body)
        assert retry.status_code == 200 and retry.json()["data"]["id"] == app["id"], retry.text
        apps.append(app)
    assert len({app["id"] for app in apps}) == 3
    assert all(app["customer_id"] is None and app["assigned_to"] == employee_ids[0] for app in apps)
    assert await mock_db.customers.count_documents({}) == 0
    cursor = await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"})
    assert cursor["sequence"] == 1
    for app in apps:
        response = await client.post("/api/v1/daily-operations/linked-follow-up", headers=owner_headers, json={"entity": "application", "record_id": app["id"]})
        assert response.status_code == 200, response.text
    daily = (await client.get("/api/v1/daily-operations/follow-ups?customer_view=true", headers=owner_headers)).json()["data"]
    assert daily["total"] == 1 and len(daily["items"][0]["customer_workspaces"]) == 3
    body = {"employee_id": employee_ids[1], "customers": [{"kind": "registered_user", "customer_id": str(uid), "assignment_version": 1}]}
    preview = await client.post("/api/v1/daily-operations/customer-assignments", headers=owner_headers, json=body)
    assert preview.json()["data"]["results"][0]["status"] == "ready", preview.text
    result = await client.post("/api/v1/daily-operations/customer-assignments", headers=owner_headers, json={**body, "confirm": True})
    assert result.json()["data"]["results"][0]["status"] == "assigned", result.text
    profile = await client.post("/api/v1/customers/me", headers=headers, json={"full_name": "Registered Draft Customer"})
    assert profile.status_code == 200, profile.text
    cid = profile.json()["data"]["id"]
    assert profile.json()["data"]["primary_employee_id"] == employee_ids[1]
    assert await mock_db.applications.count_documents({"user_id": str(uid), "customer_id": cid, "assigned_to": employee_ids[1]}) == 3
    assert (await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"}))["sequence"] == 1
    after = await mock_db.users.find_one({"_id": uid})
    for field in ["role", "pin_hash", "password_hash", "registration_method", "version"]:
        assert after.get(field) == credentials.get(field)
    assert (await client.post("/api/v1/auth/pin/login", json={"mobile": user.mobile, "pin": "0472"})).status_code == 200


async def test_conflicting_linked_identity_rolls_back_reassignment(client, mock_db, owner_headers, private_store, monkeypatch):
    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    owner, team = await seed_team(mock_db)
    ids = [entry[0].require_id() for entry in team[:2]]
    await AutoAssignment(mock_db).save(AssignmentSettings(enabled=True, employee_ids=ids), owner)
    app, _ = await manual_draft(client, headers, product)
    foreign = await mock_db.leads.insert_one({"customer_id": str(ObjectId()), "user_id": str(ObjectId()), "is_deleted": False, "assigned_to": ids[1]})
    await mock_db.applications.update_one({"_id": ObjectId(app["id"])}, {"$set": {"lead_id": str(foreign.inserted_id)}})
    before = await mock_db.customers.find_one({"_id": ObjectId(app["customer_id"])})
    result = await client.post("/api/v1/daily-operations/customer-assignments", headers=owner_headers, json={"employee_id": ids[1], "customers": [{"customer_id": app["customer_id"], "assignment_version": before["assignment_version"]}], "confirm": True})
    assert result.status_code == 200 and result.json()["data"]["results"][0]["status"] == "failed", result.text
    assert "conflicting identity" in result.json()["data"]["results"][0]["reason"]
    assert await mock_db.customers.find_one({"_id": before["_id"]}) == before
    assert (await mock_db.applications.find_one({"_id": ObjectId(app["id"])}))["assigned_to"] == ids[0]
    assert (await mock_db.leads.find_one({"_id": foreign.inserted_id}))["assigned_to"] == ids[1]

async def test_two_products_share_one_rotation_and_owner_reassignment(client, mock_db, owner_headers, private_store, monkeypatch):
    _, headers, personal = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    owner, team = await seed_team(mock_db)
    ids = [item[0].require_id() for item in team[:2]]
    await AutoAssignment(mock_db).save(AssignmentSettings(enabled=True, employee_ids=ids), owner)
    business = await _seed_product_and_form(mock_db)
    first, _ = await manual_draft(client, headers, personal)
    second, _ = await manual_draft(client, headers, business)
    a = await mock_db.applications.find_one({"_id": ObjectId(first["id"])})
    b = await mock_db.applications.find_one({"_id": ObjectId(second["id"])})
    customer = await mock_db.customers.find_one({"_id": ObjectId(first["customer_id"])})
    assert a["assigned_to"] == b["assigned_to"] == customer["primary_employee_id"] == ids[0]
    rotation = await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"})
    assert rotation["sequence"] == 1
    response = await client.post(f"/api/v1/applications/{first['id']}/assign", headers=owner_headers, json={"employee_id": ids[1]})
    assert response.status_code == 200, response.text
    assert await mock_db.applications.count_documents({"customer_id": first["customer_id"], "assigned_to": ids[1]}) == 2
    assert await mock_db.audit_logs.count_documents({"event_type": "customer_primary_reassigned", "metadata.customer_id": first["customer_id"]}) == 1
    retry = await client.post(f"/api/v1/applications/{second['id']}/assign", headers=owner_headers, json={"employee_id": ids[1]})
    assert retry.status_code == 200, retry.text
    assert await mock_db.audit_logs.count_documents({"event_type": "customer_primary_reassigned", "metadata.customer_id": first["customer_id"]}) == 1
    third, _ = await manual_draft(client, headers, personal, mobile="9700050088", full_name="Second synthetic identity")
    assert (await mock_db.applications.find_one({"_id": ObjectId(third["id"])}))["assigned_to"] == ids[1]


async def test_unambiguous_legacy_adoption_and_conflict_preservation(mock_db):
    owner, team = await seed_team(mock_db)
    cid, first, second = ObjectId(), ObjectId(), ObjectId()
    uid = str(ObjectId())
    eid = team[0][0].require_id()
    await mock_db.customers.insert_one({"_id": cid, "user_id": uid, "is_deleted": False})
    await mock_db.applications.insert_many([
        {"_id": first, "application_code": "SYNTHETIC-LEGACY-1", "user_id": uid, "customer_id": str(cid), "is_deleted": False, "assigned_to": eid, "version": 1},
        {"_id": second, "application_code": "SYNTHETIC-LEGACY-2", "user_id": uid, "customer_id": str(cid), "is_deleted": False, "assigned_to": None, "version": 1},
    ])
    service = CustomerOwnership(mock_db)
    assert (await service.inspect(str(cid)))[1] == eid
    # Adoption is the same transactional intake path, not a manual repair API.
    from app.features.leads.assignment_engine import AssignmentEngine

    async def adopt(db):
        return await CustomerOwnership(db).establish(str(cid), None, owner, source="existing_assignment")
    results = await asyncio.gather(*[AssignmentEngine(AutoAssignment(mock_db)).transaction(adopt) for _ in range(2)])
    assert results == [eid, eid]
    assert (await mock_db.applications.find_one({"_id": second}))["assigned_to"] == eid
    assert await mock_db.audit_logs.count_documents({"event_type": "customer_primary_assignment_established"}) == 1
    # A genuinely ambiguous legacy graph is never assigned arbitrarily.
    await mock_db.customers.update_one({"_id": cid}, {"$unset": {"primary_employee_id": ""}})
    await mock_db.applications.update_one({"_id": second}, {"$set": {"assigned_to": team[1][0].require_id()}})
    import pytest
    from app.core.exceptions import ConflictError

    with pytest.raises(ConflictError, match="Conflicting"):
        await service.inspect(str(cid))
    assert (await mock_db.applications.find_one({"_id": first}))["assigned_to"] == eid


async def test_daily_customer_view_bulk_preview_retry_and_access(client, mock_db, owner_headers, private_store, monkeypatch):
    from test_workflow import _login

    _, headers, personal = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    owner, team = await seed_team(mock_db)
    ids = [entry[0].require_id() for entry in team[:2]]
    await AutoAssignment(mock_db).save(AssignmentSettings(enabled=True, employee_ids=ids), owner)
    business = await _seed_product_and_form(mock_db)
    first, _ = await manual_draft(client, headers, personal)
    second, _ = await manual_draft(client, headers, business)
    records = []
    for app in [first, second]:
        response = await client.post("/api/v1/daily-operations/linked-follow-up", headers=owner_headers, json={"entity": "application", "record_id": app["id"]})
        assert response.status_code == 200, response.text
        records.append(response.json()["data"])
    history = {str(row["_id"]): row["history"] async for row in mock_db.daily_follow_ups.find({})}
    # Reproduce pre-upgrade data only in this disposable database. Normal reads,
    # not a repair endpoint, must infer the one proven existing employee.
    await mock_db.customers.update_one({"_id": ObjectId(first["customer_id"])}, {"$unset": {"primary_employee_id": "", "assignment_version": ""}})
    await mock_db.applications.update_one({"_id": ObjectId(second["id"])}, {"$set": {"assigned_to": None}})
    await mock_db.daily_follow_ups.update_many({}, {"$unset": {"application_oid": "", "customer_oid": ""}})
    previous_headers = await _login(client, team[0][1].mobile, "InitialPass1!")
    existing = await client.get("/api/v1/leads?stage=document_collection", headers=previous_headers)
    assert existing.status_code == 200, existing.text
    assert {app["application_id"] for app in existing.json()["data"]} == {first["id"], second["id"]}
    assert {app["assigned_to"] for app in existing.json()["data"]} == {ids[0]}
    path = "/api/v1/daily-operations/follow-ups"
    grouped = await client.get(path + "?customer_view=true", headers=owner_headers)
    assert grouped.status_code == 200, grouped.text
    data = grouped.json()["data"]
    assert data["total"] == 1
    assert len(data["items"][0]["customer_workspaces"]) == 2
    assert len(data["items"][0]["related_applications"]) == 2
    visible = await client.get(path + "?customer_view=true", headers=previous_headers)
    assert visible.status_code == 200, visible.text
    assert visible.json()["data"]["total"] == 1
    assert len(visible.json()["data"]["items"][0]["customer_workspaces"]) == 2
    raw = await client.get(path, headers=owner_headers)
    assert raw.json()["data"]["total"] == 2
    bulk = "/api/v1/daily-operations/customer-assignments"
    preview = await client.post(bulk, headers=owner_headers, json={"employee_id": ids[1], "customers": [{"customer_id": first["customer_id"], "assignment_version": 0}]})
    assert preview.status_code == 200, preview.text
    item = preview.json()["data"]["results"][0]
    assert item["status"] == "ready"
    assert await mock_db.applications.count_documents({"assigned_to": ids[0]}) == 1
    assert (await mock_db.applications.find_one({"_id": ObjectId(second["id"])}))["assigned_to"] is None
    assert "primary_employee_id" not in await mock_db.customers.find_one({"_id": ObjectId(first["customer_id"])})
    payload = {"employee_id": ids[1], "customers": [{"customer_id": item["customer_id"], "assignment_version": item["assignment_version"]}], "confirm": True}
    changed = await client.post(bulk, headers=owner_headers, json=payload)
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["results"][0]["status"] == "assigned"
    retry = await client.post(bulk, headers=owner_headers, json=payload)
    assert retry.json()["data"]["results"][0]["status"] == "already_assigned"
    for row in await mock_db.daily_follow_ups.find({}).to_list(None):
        assert row["history"] == history[str(row["_id"])]
        assert row["assigned_to"] == ids[1]
    previous_headers = await _login(client, team[0][1].mobile, "InitialPass1!")
    next_headers = await _login(client, team[1][1].mobile, "InitialPass1!")
    assert (await client.post(bulk, headers=previous_headers, json=payload)).status_code == 403
    for record in records:
        assert (await client.get(path + "/" + record["id"], headers=previous_headers)).status_code == 403
        accessible = await client.get(path + "/" + record["id"], headers=next_headers)
        assert accessible.status_code == 200, accessible.text
    registered = await client.get("/api/v1/registered-customers", headers=owner_headers)
    assert registered.status_code == 200, registered.text
    assert registered.json()["data"]["items"][0]["primary_employee_id"] == ids[1]


async def test_concurrent_first_customer_products_and_owner_versions(client, mock_db, owner_headers, private_store, monkeypatch):
    from uuid import uuid4

    _, headers, personal = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    _, team = await seed_team(mock_db)
    ids = [entry[0].require_id() for entry in team]
    settings = await client.put("/api/v1/leads/auto-assignment", headers=owner_headers, json={"enabled": True, "employee_ids": ids})
    assert settings.status_code == 200, settings.text
    business = await _seed_product_and_form(mock_db)
    bodies = [{"request_key": str(uuid4()), "full_name": "Concurrent Customer", "mobile": "9700050066", "product_id": product["product_id"], "customer_consent": True} for product in [personal, business]]
    responses = await asyncio.gather(*[client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=body) for body in bodies])
    for index, response in enumerate(responses):
        assert response.status_code in {200, 409}, response.text
        if response.status_code == 409:
            responses[index] = await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=bodies[index])
            assert responses[index].status_code == 200, responses[index].text
    assert await mock_db.customers.count_documents({"mobile": "9700050066"}) == 1
    customer = await mock_db.customers.find_one({"mobile": "9700050066"})
    assert await mock_db.applications.count_documents({"customer_id": str(customer["_id"]), "assigned_to": ids[0]}) == 2
    assert (await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"}))["sequence"] == 1
    bulk = "/api/v1/daily-operations/customer-assignments"
    results = await asyncio.gather(*[client.post(bulk, headers=owner_headers, json={"employee_id": eid, "customers": [{"customer_id": str(customer["_id"]), "assignment_version": customer["assignment_version"]}], "confirm": True}) for eid in ids[1:]])
    assert all(result.status_code == 200 for result in results)
    outcomes = [result.json()["data"]["results"][0]["status"] for result in results]
    assert sorted(outcomes) == ["assigned", "failed"]
    current = await mock_db.customers.find_one({"_id": customer["_id"]})
    assert await mock_db.applications.count_documents({"customer_id": str(customer["_id"]), "assigned_to": current["primary_employee_id"]}) == 2


async def test_existing_employee_transfer_remains_available_and_owner_can_synchronize(client, mock_db, owner_headers, private_store, monkeypatch):
    from uuid import uuid4

    from test_partner_referrals import upload_pan
    from test_workflow import _login

    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    owner, team = await seed_team(mock_db)
    first_id, second_id = [entry[0].require_id() for entry in team[:2]]
    await AutoAssignment(mock_db).save(AssignmentSettings(enabled=True, employee_ids=[first_id]), owner)
    app, _ = await manual_draft(client, headers, product)
    await upload_pan(client, headers, product, app["id"])
    detail = (await client.get(f"/api/v1/referral-partners/me/referrals/{app['id']}", headers=headers)).json()["data"]
    released = await client.post(f"/api/v1/referral-partners/me/referrals/{app['id']}/action", headers=headers, json={"version": detail["version"], "action": "submit_to_afs"})
    assert released.status_code == 200, released.text
    app = released.json()["data"]
    first_headers = await _login(client, team[0][1].mobile, "InitialPass1!")
    second_headers = await _login(client, team[1][1].mobile, "InitialPass1!")
    transferred = await client.post("/api/v1/leads/employee-transfers", headers=first_headers, json={"records": [{"entity": "application", "record_id": app["id"], "version": app["version"]}], "destination_employee_id": second_id, "reason": "Existing Employee transfer", "request_key": str(uuid4()), "confirmed": True})
    assert transferred.status_code == 200, transferred.text
    assert (await client.get(f"/api/v1/applications/{app['id']}", headers=first_headers)).status_code == 403
    detail = await client.get(f"/api/v1/applications/{app['id']}", headers=second_headers)
    assert detail.status_code == 200 and detail.json()["data"]["assigned_to"] == second_id, detail.text
    customer = await mock_db.customers.find_one({"_id": ObjectId(app["customer_id"])})
    assert customer["primary_employee_id"] == first_id
    next_app, _ = await manual_draft(client, headers, product)
    assert (await mock_db.applications.find_one({"_id": ObjectId(next_app["id"])}))["assigned_to"] == first_id
    assert (await mock_db.applications.find_one({"_id": ObjectId(app["id"])}))["assigned_to"] == second_id
    bulk = "/api/v1/daily-operations/customer-assignments"
    preview = await client.post(bulk, headers=owner_headers, json={"employee_id": first_id, "customers": [{"customer_id": app["customer_id"], "assignment_version": customer["assignment_version"]}]})
    assert preview.json()["data"]["results"][0]["status"] == "ready"
    restored = await client.post(bulk, headers=owner_headers, json={"employee_id": first_id, "customers": [{"customer_id": app["customer_id"], "assignment_version": customer["assignment_version"]}], "confirm": True})
    assert restored.json()["data"]["results"][0]["status"] == "assigned", restored.text
    assert await mock_db.employee_work_transfers.count_documents({}) == 1
    assert await mock_db.audit_logs.count_documents({"event_type": "customer_primary_assignment_synchronized"}) == 1
    assert (await client.get(f"/api/v1/applications/{app['id']}", headers=second_headers)).status_code == 403
    assert (await client.get(f"/api/v1/applications/{app['id']}", headers=first_headers)).status_code == 200
