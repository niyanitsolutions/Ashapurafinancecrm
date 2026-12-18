"""Integrated new/legacy journeys through normal APIs on disposable MongoDB."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from app.utils.datetime import utc_now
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


@pytest.mark.parametrize("legacy", [False, True])
async def test_integrated_customer_followup_kyc_and_current_contracts(client, mock_db, owner_headers, private_store, monkeypatch, legacy):
    partner, headers, personal = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch, configure_contract=False)
    business = await _seed_product_and_form(mock_db)
    home = await _seed_product_and_form(mock_db)
    _, team = await seed_team(mock_db)
    ids = [entry[0].require_id() for entry in team]
    assert (await client.put("/api/v1/leads/auto-assignment", headers=owner_headers, json={"enabled": True, "employee_ids": ids})).status_code == 200
    coverage_path = f"/api/v1/referral-partners/portal/{partner['id']}/commission-coverage"
    coverage = (await client.get(coverage_path, headers=owner_headers)).json()["data"]
    assert all(not product["configured"] for product in coverage["products"])
    base_rule = {"label": "Synthetic independent contracts", "partner_id": partner["id"], "effective_from": (utc_now() - timedelta(days=1)).isoformat(), "terms": "Synthetic explicitly approved product contract"}
    rules = [{**base_rule, "request_key": str(uuid4()), "product_id": product["product_id"], "rate_or_amount": str(index + 1), "amount_basis": "approved_amount" if index else "disbursed_amount"} for index, product in enumerate([personal, business])]
    financial = "/api/v1/referral-partners/portal/financial-rules"
    if legacy:
        published = [(await client.post(financial, headers=owner_headers, json=rule)).json()["data"] for rule in rules]
    else:
        response = await client.post(financial + "/batch", headers=owner_headers, json={"rules": rules})
        assert response.status_code == 200, response.text
        published = response.json()["data"]
    assert len({row["id"] for row in published}) == 2
    blocked = await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json={"request_key": str(uuid4()), "full_name": "Unsupported customer", "mobile": "9700050055", "product_id": home["product_id"], "customer_consent": True})
    assert blocked.status_code == 422, blocked.text
    assert await mock_db.users.count_documents({"mobile": "9700050055"}) == 0
    link = await client.post("/api/v1/referral-partners/me/customer-links", headers=headers, json={"product_id": personal["product_id"]})
    assert link.status_code == 200, link.text
    link_data = link.json()["data"]
    first, retry_body = await manual_draft(client, headers, personal)
    assert (await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=retry_body)).json()["data"]["id"] == first["id"]
    second, _ = await manual_draft(client, headers, business)
    third, _ = await manual_draft(client, headers, personal)
    assert len({app["id"] for app in [first, second, third]}) == 3
    assert first["customer_id"] == second["customer_id"] == third["customer_id"]
    for app in [first, second, third]:
        response = await client.post("/api/v1/daily-operations/linked-follow-up", headers=owner_headers, json={"entity": "application", "record_id": app["id"]})
        assert response.status_code == 200, response.text
    if legacy:
        # Only initial fixture shape changes; no repair/backfill API is invoked.
        await mock_db.customers.update_one({"_id": ObjectId(first["customer_id"])}, {"$unset": {"primary_employee_id": "", "assignment_version": ""}})
        await mock_db.applications.update_one({"_id": ObjectId(second["id"])}, {"$set": {"assigned_to": None}})
        await mock_db.daily_follow_ups.update_many({}, {"$unset": {"application_oid": "", "customer_oid": ""}})
        await mock_db.partner_kyc_submissions.delete_many({"partner_id": partner["id"]})
    daily = (await client.get("/api/v1/daily-operations/follow-ups?customer_view=true", headers=owner_headers)).json()["data"]
    assert daily["total"] == 1 and len(daily["items"][0]["customer_workspaces"]) == 3
    assert daily["items"][0]["assigned_to"] == ids[0]
    histories = {str(row["_id"]): row["history"] async for row in mock_db.daily_follow_ups.find({})}
    bulk = "/api/v1/daily-operations/customer-assignments"
    preview = await client.post(bulk, headers=owner_headers, json={"employee_id": ids[1], "customers": [{"customer_id": first["customer_id"], "assignment_version": 0}]})
    item = preview.json()["data"]["results"][0]
    assert item["status"] == "ready"
    confirmed = await client.post(bulk, headers=owner_headers, json={"employee_id": ids[1], "customers": [{"customer_id": item["customer_id"], "assignment_version": item["assignment_version"]}], "confirm": True})
    assert confirmed.json()["data"]["results"][0]["status"] == "assigned", confirmed.text
    children = await client.get(f"/api/v1/leads/document-collection/grouped?group_key={first['customer_id']}", headers=owner_headers)
    assert children.status_code == 200, children.text
    assert children.json()["data"]["total"] == 3
    assert all(row["assigned_to"] == ids[1] for row in children.json()["data"]["items"])
    for row in await mock_db.daily_follow_ups.find({}).to_list(None):
        assert row["history"] == histories[str(row["_id"])]
    assert (await mock_db.auto_assignment_rotation.find_one({"_id": "document_collection"}))["sequence"] == 1
    kyc_path = "/api/v1/referral-partners/me/kyc"
    prior = (await client.get(kyc_path, headers=headers)).json()["data"]
    candidate = (await client.post(kyc_path + "/update", headers=headers, json={"version": prior["version"]})).json()["data"]
    submitted = await client.post(kyc_path + "/submit", headers=headers, json={"version": candidate["version"], "form_version_id": candidate["form_version_id"], "answers": {**candidate["answers"], "upi_id": "integrated.updated@bank"}, "document_ids": candidate["document_ids"], "accepted_agreement_ids": candidate["accepted_agreement_ids"]})
    assert submitted.status_code == 200, submitted.text
    approved = await client.post(f"/api/v1/referral-partners/kyc/review/{partner['id']}", headers=owner_headers, json={"version": submitted.json()["data"]["version"], "action": "approve", "verified_fields": ["upi_id"]})
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "approved"
    assert await mock_db.partner_kyc_submissions.count_documents({"partner_id": partner["id"]}) == 2
    original = await mock_db.commission_rules.find_one({"_id": ObjectId(published[0]["id"])})
    boundary = utc_now() + timedelta(seconds=3)
    replacement = {**rules[0], "request_key": str(uuid4()), "supersedes_id": published[0]["id"], "status": "inactive", "effective_from": boundary.isoformat()}
    retired = await client.post(financial, headers=owner_headers, json=replacement)
    assert retired.status_code == 200, retired.text
    while utc_now() <= boundary:
        await asyncio.sleep(0.05)
    token = link_data["path"].rsplit("/", 1)[1]
    unavailable = await client.get("/api/v1/partner-links/" + token)
    assert unavailable.status_code == 422 and "Commission rule is not configured" in unavailable.text
    assert (await client.get(f"/api/v1/referral-partners/me/referrals/{first['id']}", headers=headers)).status_code == 200
    assert await mock_db.commission_rules.find_one({"_id": original["_id"]}) == original
    stored_link = await mock_db.partner_customer_links.find_one({"_id": ObjectId(link_data["id"])})
    assert stored_link["status"] == "active" and not stored_link["is_deleted"]
