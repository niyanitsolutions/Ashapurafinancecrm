"""Current rule coverage uses real disposable MongoDB and normal referral APIs."""

from uuid import uuid4

from bson import ObjectId
from test_customer import _seed_product_and_form
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_daily_commission_workflow import private_store as store_fixture
from test_partner_finance import rule
from test_partner_referrals import manual_draft, setup_referral, upload_pan

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture

async def test_current_coverage_blocks_new_intake_but_preserves_existing_referral(client, mock_db, owner_headers, private_store, monkeypatch):
    partner, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    app, _ = await manual_draft(client, headers, product)
    await upload_pan(client, headers, product, app["id"])
    created = await client.post("/api/v1/referral-partners/me/customer-links", headers=headers, json={"product_id": product["product_id"]})
    assert created.status_code == 200, created.text
    before = await mock_db.applications.find_one({"_id": ObjectId(app["id"])})
    await mock_db.commission_rules.update_many({}, {"$set": {"status": "inactive"}})
    for path, body in [
        ("/referral-partners/me/customer-links", {"product_id": product["product_id"]}),
        ("/referral-partners/me/referrals", {"request_key": str(uuid4()), "full_name": "Blocked Synthetic", "mobile": "9700050099", "product_id": product["product_id"], "customer_consent": True}),
        (f"/referral-partners/me/referrals/{app['id']}/action", {"version": before["version"], "action": "submit_to_afs"}),
    ]:
        response = await client.post("/api/v1" + path, headers=headers, json=body)
        assert response.status_code == 422, response.text
        assert "Commission rule is not configured" in response.text
    assert await mock_db.applications.find_one({"_id": before["_id"]}) == before
    assert await mock_db.users.count_documents({"mobile": "9700050099"}) == 0
    assert (await client.get(f"/api/v1/referral-partners/me/referrals/{app['id']}", headers=headers)).status_code == 200
    coverage = await client.get(f"/api/v1/referral-partners/portal/{partner['id']}/commission-coverage", headers=owner_headers)
    assert coverage.status_code == 200, coverage.text
    assert coverage.json()["data"]["products"][0]["configured"] is False
    restored, _ = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"])
    assert restored.status_code == 200, restored.text
    assert (await client.get(f"/api/v1/referral-partners/portal/{partner['id']}/commission-coverage", headers=owner_headers)).json()["data"]["products"][0]["configured"] is True
    assert await mock_db.partner_customer_links.count_documents({}) == 1


async def test_atomic_multi_product_independent_terms_retry_and_rollback(client, mock_db, owner_headers, private_store, monkeypatch):
    partner, _, personal = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    business = await _seed_product_and_form(mock_db)
    # Obtain the same validated body used by the existing single-product API.
    _, body = await rule(client, owner_headers, status="inactive")
    body.pop("status")
    first = {**body, "request_key": str(uuid4()), "partner_id": partner["id"], "product_id": personal["product_id"], "rate_or_amount": "1"}
    second = {**body, "request_key": str(uuid4()), "partner_id": partner["id"], "product_id": business["product_id"], "amount_basis": "approved_amount", "rate_or_amount": "2"}
    path = "/api/v1/referral-partners/portal/financial-rules/batch"
    response = await client.post(path, headers=owner_headers, json={"rules": [first, second]})
    assert response.status_code == 200, response.text
    rows = response.json()["data"]
    assert len({row["id"] for row in rows}) == 2
    assert [row["rate_or_amount"] for row in rows] == ["1", "2"]
    assert rows[1]["amount_basis"] == "approved_amount"
    retry = await client.post(path, headers=owner_headers, json={"rules": [first, second]})
    assert retry.status_code == 200, retry.text
    assert [row["id"] for row in retry.json()["data"]] == [row["id"] for row in rows]
    count = await mock_db.commission_rules.count_documents({})
    third = await _seed_product_and_form(mock_db)
    failed = await client.post(path, headers=owner_headers, json={"rules": [
        {**first, "request_key": str(uuid4()), "product_id": third["product_id"]},
        {**second, "request_key": str(uuid4())},
    ]})
    assert failed.status_code == 409, failed.text
    assert await mock_db.commission_rules.count_documents({}) == count
    assert await mock_db.commission_rules.count_documents({"product_id": third["product_id"]}) == 0


async def test_coverage_and_batch_are_owner_only(client, mock_db, owner_headers, employee_headers, private_store, monkeypatch):
    from app.features.auth.models import User
    from app.security.password import hash_password
    from test_workflow import _login

    _, partner_headers, _ = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    customer = User(mobile="9700050022", role="customer", password_hash=hash_password("CustomerPass1!"), is_mobile_verified=True)
    await mock_db.users.insert_one(customer.model_dump(by_alias=True, exclude={"id"}))
    customer_headers = await _login(client, customer.mobile, "CustomerPass1!")
    for headers in [employee_headers, partner_headers, customer_headers]:
        response = await client.get(f"/api/v1/referral-partners/portal/{ObjectId()}/commission-coverage", headers=headers)
        assert response.status_code == 403, response.text
        assert (await client.post("/api/v1/referral-partners/portal/financial-rules/batch", headers=headers, json={"rules": []})).status_code == 403
        denied = await client.post("/api/v1/daily-operations/customer-assignments", headers=headers, json={"employee_id": str(ObjectId()), "customers": [{"customer_id": str(ObjectId()), "assignment_version": 0}]})
        assert denied.status_code == 403, denied.text
