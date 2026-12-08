"""Draft slots, immutable submissions and submission-scoped document decisions."""

import asyncio

import pytest
import test_partner_kyc
from app.features.referral_partner_management.kyc import PartnerKycService
from bson import ObjectId
from test_partner_account_creation_mongo import partner_replica_db as _replica
from test_partner_kyc import configured_kyc, image_bytes

private_store = test_partner_kyc.private_store
partner_replica_db = _replica


async def upload(client, headers, form, key, filename="replacement.png"):
    response = await client.post(
        "/api/v1/referral-partners/me/kyc/documents",
        headers=headers,
        data={"field_key": key, "form_version_id": form["id"], "consent": "true"},
        files={"file": (filename, image_bytes(), "image/png")},
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def test_draft_slot_replacement_persists_without_submissions(
    client, mock_db, owner_headers, private_store
):
    _partner, headers, form, payload = await configured_kyc(client, owner_headers)
    original_pan = payload["document_ids"]["pan_document"]
    first = await upload(client, headers, form, "pan_document", "first.png")
    second = await upload(client, headers, form, "pan_document", "second.png")
    current = (
        await client.get("/api/v1/referral-partners/me/kyc", headers=headers)
    ).json()["data"]
    assert current["submission_number"] == 0 and current["version"] == 1
    owner_view = (
        await client.get(
            f"/api/v1/referral-partners/kyc/review/{_partner['id']}",
            headers=owner_headers,
        )
    ).json()["data"]
    assert owner_view["documents"] == [] and owner_view["answers"] == {}
    assert owner_view["form_version_id"] is None
    assert current["document_ids"]["pan_document"] == second["id"]
    assert (
        len([doc for doc in current["documents"] if doc["field_key"] == "pan_document"])
        == 1
    )
    assert current["document_ids"]["passbook"] == payload["document_ids"]["passbook"]
    assert current["documents"][0].get("s3_key") is None
    assert await mock_db.partner_kyc_submissions.count_documents({}) == 0
    for document_id in [original_pan, first["id"]]:
        assert await mock_db.partner_kyc_documents.find_one(
            {"_id": ObjectId(document_id)}
        )
    payload["document_ids"]["pan_document"] = second["id"]
    response = await client.post(
        "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["submission_number"] == 1
    retry = await client.post(
        "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload
    )
    assert retry.status_code == 409
    assert await mock_db.partner_kyc_submissions.count_documents({}) == 1


async def test_review_corrections_carry_forward_and_immutable_history(
    client, mock_db, owner_headers, private_store
):
    partner, headers, form, payload = await configured_kyc(client, owner_headers)
    submitted = await client.post(
        "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload
    )
    assert submitted.status_code == 200
    first = await mock_db.partner_kyc_submissions.find_one(
        {"partner_id": partner["id"]}
    )
    sid = str(first["_id"])
    for key, document_id in payload["document_ids"].items():
        action = (
            "reject"
            if key == "selfie"
            else "reupload_required"
            if key == "passbook"
            else "approve"
        )
        reason = (
            "Photo is not clear. Please upload a new photograph."
            if key == "selfie"
            else "Account holder name is not visible."
            if key == "passbook"
            else "Verified evidence"
        )
        response = await client.post(
            f"/api/v1/referral-partners/kyc/documents/{document_id}/review",
            headers=owner_headers,
            json={
                "action": action,
                "reason": reason,
                "version": 1,
                "submission_id": sid,
            },
        )
        assert response.status_code == 200, response.text
    assert (
        await mock_db.partner_kyc_submissions.find_one({"_id": first["_id"]}) == first
    )
    current = (
        await client.get("/api/v1/referral-partners/me/kyc", headers=headers)
    ).json()["data"]
    assert current["status"] == "reupload_required"
    assert next(
        doc for doc in current["submitted_documents"] if doc["field_key"] == "selfie"
    )["review_reason"].startswith("Photo is not clear")
    new_selfie = await upload(client, headers, form, "selfie")
    new_passbook = await upload(client, headers, form, "passbook")
    owner = (
        await client.get(
            f"/api/v1/referral-partners/kyc/review/{partner['id']}",
            headers=owner_headers,
        )
    ).json()["data"]
    assert owner["document_ids"]["selfie"] == payload["document_ids"]["selfie"]
    assert new_selfie["id"] not in [doc["id"] for doc in owner["documents"]]
    corrected = {
        **payload,
        "version": current["version"],
        "document_ids": {
            **payload["document_ids"],
            "selfie": new_selfie["id"],
            "passbook": new_passbook["id"],
        },
    }
    corrected["answers"] = {
        **payload["answers"],
        "current_address": "Draft correction address",
    }
    saved = await client.put(
        "/api/v1/referral-partners/me/kyc", headers=headers, json=corrected
    )
    assert saved.status_code == 200, saved.text
    owner_view = (
        await client.get(
            f"/api/v1/referral-partners/kyc/review/{partner['id']}",
            headers=owner_headers,
        )
    ).json()["data"]
    assert (
        owner_view["answers"]["current_address"]
        == payload["answers"]["current_address"]
    )
    blocked = await client.post(
        f"/api/v1/referral-partners/kyc/review/{partner['id']}",
        headers=owner_headers,
        json={
            "action": "approve",
            "version": saved.json()["data"]["version"],
            "verified_fields": [field["key"] for field in form["fields"]],
        },
    )
    assert blocked.status_code == 422
    corrected["version"] = saved.json()["data"]["version"]
    resubmit = await client.post(
        "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=corrected
    )
    assert resubmit.status_code == 200, resubmit.text
    assert resubmit.json()["data"]["submission_number"] == 2
    assert resubmit.json()["data"]["status"] == "submitted"
    second = await mock_db.partner_kyc_submissions.find_one({"submission_number": 2})
    pan = next(
        doc for doc in second["document_metadata"] if doc["field_key"] == "pan_document"
    )
    assert (
        pan["review_status"] == "approved"
        and pan["id"] == payload["document_ids"]["pan_document"]
    )
    assert (
        next(
            doc for doc in second["document_metadata"] if doc["field_key"] == "selfie"
        )["review_status"]
        == "pending"
    )
    stale = await client.post(
        f"/api/v1/referral-partners/kyc/documents/{pan['id']}/review",
        headers=owner_headers,
        json={
            "action": "reject",
            "reason": "Stale old screen",
            "version": pan["version"],
            "submission_id": sid,
        },
    )
    assert stale.status_code == 409
    stale_token = await client.post(
        f"/api/v1/referral-partners/kyc/documents/{pan['id']}/review",
        headers=owner_headers,
        json={
            "action": "reject",
            "reason": "Stale old token",
            "version": pan["version"] - 1,
        },
    )
    assert stale_token.status_code == 409
    history = (
        await client.get(
            "/api/v1/referral-partners/me/kyc/history?kind=submissions", headers=headers
        )
    ).json()["data"]
    assert [item["submission_number"] for item in history] == [2, 1]
    old_selfie = next(
        doc for doc in history[1]["documents"] if doc["field_key"] == "selfie"
    )
    assert old_selfie["review_status"] == "rejected" and old_selfie[
        "review_reason"
    ].startswith("Photo is not clear")
    assert (
        await mock_db.partner_kyc_submissions.find_one({"_id": first["_id"]}) == first
    )
    assert (
        await mock_db.partner_kyc_submissions.find_one({"_id": second["_id"]}) == second
    )


@pytest.mark.parametrize("reason", ["", " ", "x", "..."])
async def test_individual_review_requires_meaningful_remark(
    client, mock_db, owner_headers, private_store, reason
):
    partner, headers, _, payload = await configured_kyc(client, owner_headers)
    assert (
        await client.post(
            "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload
        )
    ).status_code == 200
    for action in ["reject", "reupload_required"]:
        response = await client.post(
            f"/api/v1/referral-partners/kyc/documents/{payload['document_ids']['passbook']}/review",
            headers=owner_headers,
            json={"action": action, "reason": reason, "version": 1},
        )
        assert response.status_code == 422
    assert (await mock_db.partner_kyc.find_one({"partner_id": partner["id"]}))[
        "status"
    ] == "submitted"


async def test_real_submission_and_review_concurrency(
    partner_replica_db, client, mock_db, owner_headers, private_store
):
    from app.config.database import get_database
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
    _partner, headers, _, payload = await configured_kyc(client, owner_headers)
    results = await asyncio.gather(
        *(
            client.post(
                "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload
            )
            for _ in range(2)
        )
    )
    assert any(result.status_code == 200 for result in results)
    assert all(result.status_code in {200, 409} for result in results)
    assert await db.partner_kyc_submissions.count_documents({}) == 1
    path = f"/api/v1/referral-partners/kyc/documents/{payload['document_ids']['passbook']}/review"
    reviews = await asyncio.gather(
        *(
            client.post(
                path,
                headers=owner_headers,
                json={"action": "reject", "reason": reason, "version": 1},
            )
            for reason in ["First owner remark", "Other owner remark"]
        )
    )
    assert sorted(result.status_code for result in reviews) == [200, 409]
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "partner_kyc_document_reviewed"}
        )
        == 1
    )
    before = await db.partner_kyc_submissions.find_one({})
    view = await PartnerKycService(db).submission_view(before, 1)
    assert (
        next(doc for doc in view["documents"] if doc["field_key"] == "passbook")[
            "review_status"
        ]
        == "rejected"
    )
    assert await db.partner_kyc_submissions.find_one({"_id": before["_id"]}) == before


async def test_legacy_unsaved_uploads_are_recovered_without_rewriting_history(
    client, mock_db, owner_headers, private_store
):
    _partner, headers, form, payload = await configured_kyc(client, owner_headers)
    await mock_db.partner_kyc_drafts.delete_many(
        {}
    )  # Simulate records from before draft slots.
    before = await mock_db.partner_kyc_documents.find({}).to_list(None)
    current = (
        await client.get("/api/v1/referral-partners/me/kyc", headers=headers)
    ).json()["data"]
    assert current["document_ids"] == payload["document_ids"]
    assert await mock_db.partner_kyc_documents.find({}).to_list(None) == before
    replacement = await upload(client, headers, form, "pan_document")
    current = (
        await client.get("/api/v1/referral-partners/me/kyc", headers=headers)
    ).json()["data"]
    assert current["document_ids"]["pan_document"] == replacement["id"]
    assert current["document_ids"]["passbook"] == payload["document_ids"]["passbook"]
    assert await mock_db.partner_kyc_submissions.count_documents({}) == 0
