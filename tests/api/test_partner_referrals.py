"""Partner referral integration with canonical identity, application and loan services."""

from uuid import uuid4

import test_partner_kyc as kyc
from bson import ObjectId
from test_customer import _seed_product_and_form, _seed_workflow_definitions
from test_partner_kyc import image_bytes
from test_referral_partner_management import _create_and_approve_partner

private_store = kyc.private_store

async def setup_referral(client, mock_db, owner_headers, private_store, monkeypatch):
    from app.features.referral_partner_management import portal_service

    monkeypatch.setattr(portal_service, "get_s3_client", lambda: private_store)
    partner, headers = await _create_and_approve_partner(client, mock_db, owner_headers)
    product = await _seed_product_and_form(mock_db)
    await _seed_workflow_definitions(mock_db)
    return partner, headers, product


async def manual_draft(client, headers, product, **updates):
    payload = {"request_key": str(uuid4()), "full_name": "Synthetic Customer", "mobile": "9700050001", "product_id": product["product_id"], "customer_consent": True, "form_data": {"loan_amount": 100000}, **updates}
    response = await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    return response.json()["data"], payload


async def upload_pan(client, headers, product, application_id):
    uploaded = await client.post(f"/api/v1/referral-partners/me/referrals/{application_id}/documents", headers=headers, data={"document_type_id": product["document_type_id"]}, files={"file": ("pan.png", image_bytes(), "image/png")})
    assert uploaded.status_code == 200, uploaded.text
    return uploaded.json()["data"]


async def test_manual_requires_review_even_with_direct_mode_and_preserves_identity(
    client, mock_db, owner_headers, private_store, monkeypatch,
):
    partner, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    settings = (await client.get(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner_headers)).json()["data"]
    updated = await client.put(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner_headers, json={"version": settings["version"], "submission_mode": "direct_to_afs"})
    assert updated.status_code == 200, updated.text
    record, payload = await manual_draft(client, headers, product, submission_mode="direct_to_afs")
    assert record["partner_attribution"]["submission_mode"] == "partner_review_required"
    assert record["partner_attribution"]["released_at"] is None
    assert (await mock_db.applications.find_one({"_id": ObjectId(record["id"])}))["auto_assignment_eligible"] is True  # Draft intake is visible; Partner review remains required.
    assert await mock_db.application_workflows.count_documents({}) == 0
    duplicate = await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json=payload)
    assert duplicate.status_code == 200, duplicate.text
    assert duplicate.json()["data"]["id"] == record["id"]
    assert await mock_db.users.count_documents({"role": "customer"}) == 1
    assert await mock_db.customers.count_documents({}) == 1
    assert await mock_db.applications.count_documents({}) == 1
    # The authenticated Customer's ordinary Apply action resumes this canonical
    # referral rather than creating an unattributed duplicate of the same loan.
    user = await mock_db.users.find_one({"mobile": payload["mobile"]})
    from app.features.auth.models import User
    from app.features.customer.schemas import StartApplicationRequest
    from app.features.customer.service import CustomerService

    resumed = await CustomerService(mock_db, None).start_application(StartApplicationRequest(product_category="loan", product_id=product["product_id"]), User.model_validate(user))
    assert resumed.require_id() == record["id"]
    assert await mock_db.applications.count_documents({}) == 1
    premature = await client.post(f"/api/v1/referral-partners/me/referrals/{record['id']}/action", headers=headers, json={"version": record["version"], "action": "submit_to_afs"})
    assert premature.status_code == 422, premature.text
    await upload_pan(client, headers, product, record["id"])
    detail = await client.get(f"/api/v1/referral-partners/me/referrals/{record['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["data"]["validation_errors"] == []
    review = await client.post(f"/api/v1/referral-partners/me/referrals/{record['id']}/action", headers=headers, json={"version": detail.json()["data"]["version"], "action": "review"})
    assert review.status_code == 200, review.text
    released = await client.post(f"/api/v1/referral-partners/me/referrals/{record['id']}/action", headers=headers, json={"version": review.json()["data"]["version"], "action": "submit_to_afs"})
    assert released.status_code == 200, released.text
    assert released.json()["data"]["status"] == "submitted"
    assert released.json()["data"]["partner_attribution"]["state"] == "submitted_to_afs"
    assert (await mock_db.applications.find_one({"_id": ObjectId(record["id"])}))["partner_attribution"]["reviewed_by"]
    assert await mock_db.application_workflows.count_documents({"application_id": record["id"]}) == 1
    locked = await client.patch(f"/api/v1/referral-partners/me/referrals/{record['id']}", headers=headers, json={"version": released.json()["data"]["version"], "form_data": {"loan_amount": 200000}})
    assert locked.status_code == 409, locked.text


async def test_existing_active_application_is_not_reattributed_or_duplicated(client, mock_db, owner_headers, private_store, monkeypatch):
    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    record, _ = await manual_draft(client, headers, product)
    before = await mock_db.applications.find_one({"_id": ObjectId(record["id"])})
    duplicate = await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json={"request_key": str(uuid4()), "full_name": "Synthetic Customer", "mobile": "9700050001", "product_id": product["product_id"], "customer_consent": True})
    assert duplicate.status_code == 409, duplicate.text
    assert await mock_db.applications.find_one({"_id": before["_id"]}) == before
    assert await mock_db.applications.count_documents({}) == 1


async def test_customer_link_mode_snapshot_claim_reuse_and_direct_submission(client, mock_db, owner_headers, private_store, monkeypatch):
    from app.features.auth.models import User
    from app.security.password import hash_password

    partner, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    settings = (await client.get(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner_headers)).json()["data"]
    assert (await client.put(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner_headers, json={"version": settings["version"], "submission_mode": "direct_to_afs"})).status_code == 200
    link = await client.post("/api/v1/referral-partners/me/customer-links", headers=headers, json={"product_id": product["product_id"]})
    assert link.status_code == 200, link.text
    token = link.json()["data"]["path"].rsplit("/", 1)[-1]
    settings = (await client.get(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner_headers)).json()["data"]
    assert (await client.put(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner_headers, json={"version": settings["version"], "submission_mode": "partner_review_required"})).status_code == 200
    customer = User(mobile="9700050002", role="customer", password_hash=hash_password("CustomerPass1!"))
    user_id = (await mock_db.users.insert_one(customer.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    login = await client.post("/api/v1/auth/login", json={"mobile": customer.mobile, "password": "CustomerPass1!"})
    customer_headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    body = {"request_key": str(uuid4()), "customer_consent": True}
    claim = await client.post(f"/api/v1/partner-links/{token}/claim", headers=customer_headers, json=body)
    assert claim.status_code == 200, claim.text
    app_id = claim.json()["data"]["application_id"]
    assert (await client.post(f"/api/v1/partner-links/{token}/claim", headers=customer_headers, json=body)).json()["data"]["application_id"] == app_id
    assert (await client.patch(f"/api/v1/applications/{app_id}", headers=customer_headers, json={"form_data": {"loan_amount": 200000}})).status_code == 200
    await upload_pan(client, headers, product, app_id)
    submitted = await client.post(f"/api/v1/applications/{app_id}/submit", headers=customer_headers, json={"profile": {"full_name": "Synthetic Link Customer"}})
    assert submitted.status_code == 200, submitted.text
    row = await mock_db.applications.find_one({"_id": ObjectId(app_id)})
    assert row["user_id"] == str(user_id)
    assert row["partner_attribution"]["submission_mode"] == "direct_to_afs"
    assert row["partner_attribution"]["released_at"]
    assert row["auto_assignment_eligible"] is True
    assert await mock_db.application_workflows.count_documents({"application_id": app_id}) == 1


async def test_employee_cannot_create_partner_referrals_or_change_settings(client, owner_headers, employee_headers, mock_db, private_store, monkeypatch):
    partner, _, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    denied = await client.post("/api/v1/referral-partners/me/referrals", headers=employee_headers, json={"request_key": str(uuid4()), "full_name": "Customer", "mobile": "9700050003", "product_id": product["product_id"], "customer_consent": True})
    assert denied.status_code == 403, denied.text
    denied = await client.put(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=employee_headers, json={"version": 1, "submission_mode": "direct_to_afs"})
    assert denied.status_code == 403, denied.text


async def test_retired_immediate_lead_creation_is_disabled_even_after_kyc(client, mock_db, owner_headers, private_store, monkeypatch):
    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    before = await mock_db.leads.count_documents({})
    response = await client.post("/api/v1/referral-partners/me/leads", headers=headers, json={"full_name": "Must use review", "mobile": "9700050099", "product_category": "loan", "product_id": product["product_id"]})
    assert response.status_code == 403, response.text
    assert "explicit Partner review" in response.json()["error"]["message"]
    assert await mock_db.leads.count_documents({}) == before
    assert await mock_db.applications.count_documents({}) == 0
