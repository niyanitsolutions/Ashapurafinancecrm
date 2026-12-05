"""Partner isolation, record preservation and real referral transaction guarantees."""

import asyncio
from uuid import uuid4

import pytest
from bson import ObjectId
from test_partner_account_creation_mongo import partner_replica_db  # noqa: F401
from test_partner_kyc import private_store  # noqa: F401
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_referral_partner_management import _create_and_approve_partner


async def test_cross_partner_isolation_owner_correction_and_history_guard(client, mock_db, owner_headers, employee_headers, private_store, monkeypatch):
    first, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    app, _ = await manual_draft(client, headers, product)
    document = await upload_pan(client, headers, product, app["id"])
    second, other_headers = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700057701")
    detail_path = f"/api/v1/referral-partners/me/referrals/{app['id']}"
    assert (await client.get(detail_path, headers=other_headers)).status_code == 404
    assert (await client.get(detail_path + f"/documents/{document['id']}", headers=other_headers)).status_code == 404
    deletion = await client.delete(f"/api/v1/bin/referral_partners/{first['id']}", headers=owner_headers)
    assert deletion.status_code == 422, deletion.text
    current = await mock_db.applications.find_one({"_id": ObjectId(app["id"])})
    original = current["partner_attribution"].copy()
    correction_path = f"/api/v1/referral-partners/portal/referrals/{app['id']}/attribution-correction"
    body = {"version": current["version"], "partner_id": second["id"], "reason": "Synthetic consented attribution correction", "customer_authorization_confirmed": True, "preserve_existing_financial_history": True}
    assert (await client.post(correction_path, headers=employee_headers, json=body)).status_code == 403
    response = await client.post(correction_path, headers=owner_headers, json=body)
    assert response.status_code == 200, response.text
    changed = await mock_db.applications.find_one({"_id": current["_id"]})
    assert changed["partner_attribution_history"][0]["previous"] == original
    assert changed["partner_attribution"]["referral_id"] == original["referral_id"]
    assert changed["partner_attribution"]["partner_id"] == second["id"]
    assert (await client.get(detail_path, headers=headers)).status_code == 404
    assert (await client.get(detail_path, headers=other_headers)).status_code == 200
    scoped_list = await client.get("/api/v1/referral-partners/me/referrals", headers=other_headers)
    assert scoped_list.status_code == 200, scoped_list.text
    assert "Synthetic consented attribution correction" not in scoped_list.text
    assert "partner_attribution_history" not in scoped_list.text
    assert "assigned_to" not in scoped_list.text
    assert (await client.delete(f"/api/v1/bin/referral_partners/{first['id']}", headers=owner_headers)).status_code == 422
    assert await mock_db.commission_entries.count_documents({}) == 0


async def test_profile_edits_preserve_identity_and_require_new_kyc(client, mock_db, owner_headers, employee_headers, private_store, monkeypatch):
    partner, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    profile = await mock_db.referral_partners.find_one({"_id": ObjectId(partner["id"])})
    identity = await mock_db.users.find_one({"_id": ObjectId(profile["user_id"])})
    snapshot = await mock_db.partner_kyc_submissions.find_one({"partner_id": partner["id"]})
    body = {"version": profile["version"], "full_name": "Updated Synthetic Partner", "email": "new@example.com", "business_name": "Synthetic business", "reason": "Owner reviewed permitted identity details"}
    path = f"/api/v1/referral-partners/portal/profile/{partner['id']}"
    assert (await client.put(path, headers=employee_headers, json=body)).status_code == 403
    assert (await client.put(path, headers=owner_headers, json={**body, "mobile": "9999999999"})).status_code == 422
    response = await client.put(path, headers=owner_headers, json=body)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["kyc_status"] == "pending"
    assert await mock_db.users.find_one({"_id": identity["_id"]}) == identity
    assert await mock_db.partner_kyc_submissions.find_one({"_id": snapshot["_id"]}) == snapshot
    assert (await client.post("/api/v1/referral-partners/me/customer-links", headers=headers, json={"product_id": product["product_id"]})).status_code == 403


async def test_public_tokens_share_rate_limit_and_partner_forms_are_bounded(client):
    for index in range(20):
        assert (await client.get(f"/api/v1/partner-links/nonexistent-{index}")).status_code == 404
    assert (await client.get("/api/v1/partner-links/another-token")).status_code == 429
    response = await client.patch("/api/v1/referral-partners/me/referrals/000000000000000000000001", content=b" " * (256 * 1024 + 1), headers={"Content-Type": "application/json"})
    assert response.status_code == 413, response.text


async def test_real_manual_referral_rollback_and_concurrent_retry(partner_replica_db, client, mock_db, owner_headers, private_store, monkeypatch):
    from app.config.database import get_database
    from app.features.referral_partner_management import portal_service
    from app.features.referral_partner_management.indexes import (
        ensure_referral_partner_management_indexes,
    )

    db = partner_replica_db
    await ensure_referral_partner_management_indexes(db)
    for name in await mock_db.list_collection_names():
        rows = await mock_db[name].find({}).to_list(None)
        if rows:
            await db[name].insert_many(rows)
    client._transport.app.dependency_overrides[get_database] = lambda: db
    partner, headers, product = await setup_referral(client, db, owner_headers, private_store, monkeypatch)
    original = portal_service.audit
    before_users = await db.users.count_documents({})
    before_partner = await db.referral_partners.find_one({"_id": ObjectId(partner["id"])})
    async def fail(db, session, actor, event, **metadata):
        if event == "partner_referral_created":
            raise RuntimeError("Injected referral audit failure")
        return await original(db, session, actor, event, **metadata)
    monkeypatch.setattr(portal_service, "audit", fail)
    body = {"request_key": str(uuid4()), "full_name": "Synthetic Customer", "mobile": "9700058801", "product_id": product["product_id"], "customer_consent": True, "form_data": {"loan_amount": 100000}}
    with pytest.raises(RuntimeError, match="Injected referral audit failure"):
        await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=body)
    assert await db.users.count_documents({}) == before_users
    assert await db.customers.count_documents({}) == 0
    assert await db.applications.count_documents({}) == 0
    assert await db.referral_partners.find_one({"_id": before_partner["_id"]}) == before_partner
    monkeypatch.setattr(portal_service, "audit", original)
    responses = await asyncio.gather(*(client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=body) for _ in range(2)))
    assert any(response.status_code == 200 for response in responses)
    assert all(response.status_code in {200, 409} for response in responses), [response.text for response in responses]
    retried = await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=body)
    assert retried.status_code == 200, retried.text
    assert await db.users.count_documents({}) == before_users + 1
    assert await db.customers.count_documents({}) == 1
    assert await db.applications.count_documents({}) == 1
