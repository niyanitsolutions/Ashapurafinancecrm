"""Approved KYC remains effective while a candidate is reviewed."""

import pytest
from bson import ObjectId
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_daily_commission_workflow import private_store as store_fixture
from test_partner_kyc import configured_kyc

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture

@pytest.mark.parametrize("legacy", [False, True])
async def test_approved_update_rejection_and_promotion_preserve_baseline(client, mock_db, owner_headers, private_store, monkeypatch, legacy):
    partner, headers, form, payload = await configured_kyc(client, owner_headers)
    path = "/api/v1/referral-partners/me/kyc"
    review_path = f"/api/v1/referral-partners/kyc/review/{partner['id']}"
    submitted = await client.post(path + "/submit", headers=headers, json=payload)
    assert submitted.status_code == 200, submitted.text
    for doc in payload["document_ids"].values():
        response = await client.post(f"/api/v1/referral-partners/kyc/documents/{doc}/review", headers=owner_headers, json={"action": "approve", "version": 1})
        assert response.status_code == 200, response.text
    verified = [field["key"] for field in form["fields"]]
    approved = await client.post(review_path, headers=owner_headers, json={"action": "approve", "version": submitted.json()["data"]["version"], "verified_fields": verified})
    assert approved.status_code == 200, approved.text
    original = approved.json()["data"]
    activation = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", headers=owner_headers)
    assert activation.status_code == 200, activation.text
    original_payment = (await client.get("/api/v1/referral-partners/me/payment-details", headers=headers)).json()["data"]
    if legacy:
        await mock_db.partner_kyc_submissions.delete_many({"partner_id": partner["id"]})
    for action, new_upi in [("reject", "external.contractor@bank"), ("approve", "new.approved@bank")]:
        current = (await client.get(path, headers=headers)).json()["data"]
        started = await client.post(path + "/update", headers=headers, json={"version": current["version"]})
        assert started.status_code == 200, started.text
        assert started.json()["data"]["has_approved_baseline"] is True
        if legacy:
            assert await mock_db.partner_kyc_submissions.count_documents({"partner_id": partner["id"], "compatibility_snapshot": True}) == 1
        assert "answers_encrypted" not in started.text
        stale = await client.post(path + "/update", headers=headers, json={"version": current["version"]})
        assert stale.status_code == 409
        candidate = {**payload, "version": started.json()["data"]["version"], "answers": {**payload["answers"], "upi_id": new_upi}}
        submitted = await client.post(path + "/submit", headers=headers, json=candidate)
        assert submitted.status_code == 200, submitted.text
        access = await client.get("/api/v1/referral-partners/me/referral-access", headers=headers)
        assert access.status_code == 200 and access.json()["data"]["allowed"] is True, access.text
        queue = await client.get("/api/v1/referral-partners/kyc/review?status=submitted", headers=owner_headers)
        assert queue.status_code == 200, queue.text
        assert any(row["id"] == partner["id"] and row["kyc_status"] == "submitted" for row in queue.json()["data"])
        payment = (await client.get("/api/v1/referral-partners/me/payment-details", headers=headers)).json()["data"]
        assert payment["upi_id"] == original_payment["upi_id"]
        assert payment["masked_account_number"] == original_payment["masked_account_number"]
        assert (await mock_db.referral_partners.find_one({"_id": ObjectId(partner["id"])}))["kyc_status"] == "approved"
        owner_view = (await client.get(review_path, headers=owner_headers)).json()["data"]
        assert any(change["key"] == "upi_id" and change["after"] == new_upi for change in owner_view["changed_fields"])
        assert owner_view["changed_documents"] == []
        reviewed = await client.post(review_path, headers=owner_headers, json={"action": action, "version": submitted.json()["data"]["version"], "reason": "Synthetic version review", "verified_fields": ["upi_id"]})
        assert reviewed.status_code == 200, reviewed.text
        result = reviewed.json()["data"]
        assert result["status"] == "approved" and result["has_approved_baseline"] is False
        assert result["document_ids"] == original["document_ids"]
        payment = (await client.get("/api/v1/referral-partners/me/payment-details", headers=headers)).json()["data"]
        assert payment["upi_id"] == (original_payment["upi_id"] if action == "reject" else new_upi)
    assert await mock_db.partner_kyc_submissions.count_documents({"partner_id": partner["id"]}) == 3
    # Pending updates cannot extend the original approval's retention deadline.
    from datetime import timedelta

    from app.utils.datetime import utc_now
    from app.worker.tasks import partner_retention

    current = (await client.get(path, headers=headers)).json()["data"]
    assert (await client.post(path + "/update", headers=headers, json={"version": current["version"]})).status_code == 200
    await mock_db.partner_kyc.update_one({"partner_id": partner["id"]}, {"$set": {"approved_baseline.retention_until": utc_now() - timedelta(days=1)}})
    monkeypatch.setattr(partner_retention, "get_database", lambda: mock_db)
    await partner_retention.purge_expired_partner_kyc({})
    retained = await mock_db.partner_kyc.find_one({"partner_id": partner["id"]})
    assert "answers_encrypted" not in retained["approved_baseline"]
    assert retained["answers_encrypted"]
    assert (await client.get("/api/v1/referral-partners/me/payment-details", headers=headers)).json()["data"]["upi_id"] is None
    assert (await client.get("/api/v1/referral-partners/me/referral-access", headers=headers)).json()["data"]["allowed"] is False
