"""Partner eligibility is checked against trusted current state on every mutation."""

from uuid import uuid4

import pytest
import test_partner_kyc
from bson import ObjectId
from test_partner_referrals import manual_draft, setup_referral

private_store = test_partner_kyc.private_store


@pytest.mark.parametrize(
    "kyc,status,allowed",
    [
        ("pending", "active", False),
        ("rejected", "active", False),
        ("approved", "active", True),
        ("approved", "deactivated", False),
        ("approved", "pending_approval", False),
        ("pending", "deactivated", False),
    ],
)
async def test_current_eligibility_matrix(
    client, mock_db, owner_headers, private_store, monkeypatch, kyc, status, allowed
):
    partner, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    draft, _ = await manual_draft(client, headers, product)
    await mock_db.referral_partners.update_one(
        {"_id": ObjectId(partner["id"])},
        {"$set": {"kyc_status": kyc, "approval_status": status}},
    )
    before = await mock_db.applications.find_one({"_id": ObjectId(draft["id"])})
    access = await client.get(
        "/api/v1/referral-partners/me/referral-access", headers=headers
    )
    assert access.status_code == 200, access.text
    assert access.json()["data"]["allowed"] is allowed
    assert access.json()["data"]["approval_status"] == status
    for suffix in ["dashboard", "referrals", "commission-entries"]:
        assert (
            await client.get(f"/api/v1/referral-partners/me/{suffix}", headers=headers)
        ).status_code == 200
    assert (
        await client.get(
            f"/api/v1/referral-partners/me/referrals/{draft['id']}", headers=headers
        )
    ).status_code == 200
    body = {
        "request_key": str(uuid4()),
        "full_name": "Eligibility Customer",
        "mobile": "9700050199",
        "product_id": product["product_id"],
        "customer_consent": True,
        "kyc_status": "approved",
        "approval_status": "active",
    }
    expected = 200 if allowed else 403
    created = await client.post(
        "/api/v1/referral-partners/me/referrals", headers=headers, json=body
    )
    assert created.status_code == expected, created.text
    linked = await client.post(
        "/api/v1/referral-partners/me/customer-links",
        headers=headers,
        json={"product_id": product["product_id"]},
    )
    assert linked.status_code == expected, linked.text
    action = await client.post(
        f"/api/v1/referral-partners/me/referrals/{draft['id']}/action",
        headers=headers,
        json={"version": draft["version"], "action": "review"},
    )
    assert action.status_code == expected, action.text
    if not allowed:
        assert await mock_db.applications.find_one({"_id": before["_id"]}) == before
        assert await mock_db.applications.count_documents({}) == 1


async def test_owner_suspend_and_reactivate_uses_current_kyc(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    partner, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    path = f"/api/v1/referral-partners/{partner['id']}"
    assert (
        await client.post(path + "/deactivate", headers=owner_headers)
    ).status_code == 200
    denied = await client.post(
        "/api/v1/referral-partners/me/customer-links",
        headers=headers,
        json={"product_id": product["product_id"]},
    )
    assert denied.status_code == 403
    assert (
        await client.get("/api/v1/referral-partners/me/dashboard", headers=headers)
    ).status_code == 200
    assert (
        await client.post(path + "/approve", headers=owner_headers)
    ).status_code == 200
    assert (
        await client.get(
            "/api/v1/referral-partners/me/referral-access", headers=headers
        )
    ).json()["data"]["allowed"] is True
    await mock_db.referral_partners.update_one(
        {"_id": ObjectId(partner["id"])}, {"$set": {"kyc_status": "pending"}}
    )
    assert (
        await client.post(path + "/deactivate", headers=owner_headers)
    ).status_code == 200
    assert (
        await client.post(path + "/approve", headers=owner_headers)
    ).status_code == 422
    assert (
        await client.get(
            "/api/v1/referral-partners/me/referral-access", headers=headers
        )
    ).json()["data"]["allowed"] is False
    assert (await mock_db.referral_partners.find_one({"_id": ObjectId(partner["id"])}))[
        "kyc_status"
    ] == "pending"


async def test_access_is_authenticated_role_scoped_and_read_only(
    client, mock_db, owner_headers, employee_headers, private_store, monkeypatch
):
    partner, headers, _ = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    path = "/api/v1/referral-partners/me/referral-access"
    assert (await client.get(path)).status_code == 401
    assert (await client.get(path, headers=employee_headers)).status_code == 403
    assert (await client.get(path, headers=owner_headers)).status_code == 403
    before = await mock_db.referral_partners.find_one({"_id": ObjectId(partner["id"])})
    assert (await client.get(path, headers=headers)).status_code == 200
    assert await mock_db.referral_partners.find_one({"_id": before["_id"]}) == before
