"""Canonical partner/staff draft and document integration on disposable MongoDB."""

import os

import pytest
import test_partner_account_creation_mongo as replica
import test_partner_kyc as kyc
from app.features.customer.indexes import ensure_customer_indexes
from app.features.customer.schemas import (
    ConfirmDocumentRequest,
    UpdateApplicationRequest,
)
from app.features.customer.service import CustomerService
from app.features.leads.document_collection import CollectionFilters, grouped
from bson import ObjectId
from test_partner_kyc import image_bytes
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_unified_operations import seed_team

partner_replica_db = replica.partner_replica_db
private_store = kyc.private_store


@pytest.fixture
async def mock_db(partner_replica_db):
    await ensure_customer_indexes(partner_replica_db)
    return partner_replica_db


async def test_shared_draft_documents_assignment_and_concurrency(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    _, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    owner, employees = await seed_team(mock_db)
    from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment

    await AutoAssignment(mock_db).save(
        AssignmentSettings(enabled=True, employee_ids=[employees[0][0].require_id()]),
        owner,
    )
    draft, _ = await manual_draft(client, headers, product)
    aid = draft["id"]
    assigned = await mock_db.applications.find_one({"_id": ObjectId(aid)})
    assert assigned["assigned_to"] == employees[0][0].require_id()
    assert assigned["partner_attribution"]["released_at"] is None
    canonical = CustomerService(mock_db, None)
    current = await canonical.get_application_for_staff(aid, employees[0][1])
    assert current.require_id() == aid and current.status == "draft"
    response = await grouped(mock_db, employees[0][1], CollectionFilters(), 1, 20, None)
    assert response.data["total"] == 1 and aid in str(response.data["items"])
    from app.features.leads.service import LeadService

    assert (
        await LeadService(mock_db).get_tab_counts(employees[0][1])
    ).document_collection == 1
    from app.core.exceptions import ForbiddenError

    with pytest.raises(ForbiddenError, match="assigned"):
        await canonical.get_application_for_staff(aid, employees[1][1])
    await canonical.update_application(
        aid,
        UpdateApplicationRequest(
            version=current.version,
            reason="Employee update",
            form_data={"loan_amount": 222222},
        ),
        employees[0][1],
    )
    latest = (
        await client.get(
            f"/api/v1/referral-partners/me/referrals/{aid}", headers=headers
        )
    ).json()["data"]
    assert latest["form_data"]["loan_amount"] == 222222
    stale = await client.patch(
        f"/api/v1/referral-partners/me/referrals/{aid}",
        headers=headers,
        json={"version": draft["version"], "form_data": {"loan_amount": 333333}},
    )
    assert stale.status_code == 409
    saved = await client.patch(
        f"/api/v1/referral-partners/me/referrals/{aid}",
        headers=headers,
        json={"version": latest["version"], "form_data": {"loan_amount": 333333}},
    )
    assert saved.status_code == 200, saved.text
    assert (await canonical.get_application_for_staff(aid, employees[0][1])).form_data[
        "loan_amount"
    ] == 333333
    uploaded = await upload_pan(client, headers, product, aid)
    assert any(
        d.require_id() == uploaded["id"]
        for d in await canonical.list_documents_for_staff(aid, employees[0][1])
    )
    key = f"application-documents/{draft['application_code']}/{product['document_type_id']}/employee.png"
    doc = await canonical.confirm_document(
        aid,
        ConfirmDocumentRequest(
            document_type_id=product["document_type_id"],
            file_name="employee.png",
            s3_key=key,
            content_type="image/png",
        ),
        employees[0][1],
    )
    latest = (
        await client.get(
            f"/api/v1/referral-partners/me/referrals/{aid}", headers=headers
        )
    ).json()["data"]
    assert any(d["id"] == doc.require_id() for d in latest["documents"])
    history = await client.get(
        f"/api/v1/referral-partners/me/referrals/{aid}/document-history/{product['document_type_id']}",
        headers=headers,
    )
    assert history.status_code == 200 and len(history.json()["data"]) == 2
    assert await mock_db.applications.count_documents({}) == 1
    assert (await mock_db.applications.find_one({"_id": ObjectId(aid)}))[
        "status"
    ] == "draft"
    stale_upload = await client.post(
        f"/api/v1/referral-partners/me/referrals/{aid}/documents",
        headers=headers,
        data={
            "document_type_id": product["document_type_id"],
            "version": draft["version"],
        },
        files={"file": ("pan.png", image_bytes(), "image/png")},
    )
    assert stale_upload.status_code == 409
    assert (
        len(
            (
                await client.get(
                    f"/api/v1/referral-partners/me/referrals/{aid}/document-history/{product['document_type_id']}",
                    headers=headers,
                )
            ).json()["data"]
        )
        == 2
    )


@pytest.mark.parametrize("product_index", range(10))
async def test_product_schema_and_no_duplicate(
    client, mock_db, owner_headers, private_store, monkeypatch, product_index
):
    _, headers, _ = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    from test_customer import _seed_product_and_form

    product = await _seed_product_and_form(
        mock_db, product_name=f"Supported loan {product_index}"
    )
    draft, payload = await manual_draft(
        client, headers, product, mobile=f"97000510{product_index:02}"
    )
    repeated = await client.post(
        "/api/v1/referral-partners/me/referrals", headers=headers, json=payload
    )
    assert repeated.status_code == 200 and repeated.json()["data"]["id"] == draft["id"]
    detail = await client.get(
        f"/api/v1/referral-partners/me/referrals/{draft['id']}", headers=headers
    )
    assert detail.status_code == 200
    assert detail.json()["data"]["form"]["id"] == draft["form_definition_id"]
    assert await mock_db.applications.count_documents({}) == 1
    assert await mock_db.users.count_documents({"role": "customer"}) == 1


async def test_existing_document_collection_http_contract(
    client, mock_db, owner_headers, monkeypatch
):
    from test_document_collection_http import (
        test_grouped_http_records_empty_pagination_filters_and_counts,
    )

    target = mock_db.client["afs_shared_collection_http_test"]
    await test_grouped_http_records_empty_pagination_filters_and_counts(
        client, mock_db, owner_headers, target, monkeypatch
    )


async def test_failed_upload_preserves_current_document_and_queues_unconfirmed_object(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    from app.features.referral_partner_management import portal_service

    _, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    draft, _ = await manual_draft(client, headers, product)
    current = await upload_pan(client, headers, product, draft["id"])
    before = await mock_db.application_documents.find_one(
        {"_id": ObjectId(current["id"])}
    )

    class OfflineStore:
        def put_object(self, **kwargs):
            raise RuntimeError("Synthetic storage outage")

        def delete_object(self, **kwargs):
            raise RuntimeError("Synthetic cleanup outage")

    monkeypatch.setattr(portal_service, "get_s3_client", lambda: OfflineStore())
    with pytest.raises(RuntimeError, match="Synthetic storage outage"):
        await upload_pan(client, headers, product, draft["id"])
    assert (
        await mock_db.application_documents.find_one({"_id": before["_id"]}) == before
    )
    assert (
        await mock_db.application_documents.count_documents(
            {"application_id": draft["id"]}
        )
        == 1
    )
    assert await mock_db.bin_file_cleanup.count_documents({"done": False}) == 1


async def test_submitted_partner_can_only_supply_missing_or_rejected_documents(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    from app.utils.datetime import utc_now

    _, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    draft, _ = await manual_draft(client, headers, product)
    aid = draft["id"]
    await mock_db.applications.update_one(
        {"_id": ObjectId(aid)},
        {
            "$set": {
                "status": "submitted",
                "partner_attribution.state": "submitted_to_afs",
                "partner_attribution.released_at": utc_now(),
            }
        },
    )
    uploaded = await upload_pan(client, headers, product, aid)
    denied = await client.post(
        f"/api/v1/referral-partners/me/referrals/{aid}/documents",
        headers=headers,
        data={"document_type_id": product["document_type_id"]},
        files={"file": ("pan.png", image_bytes(), "image/png")},
    )
    assert denied.status_code == 409
    await mock_db.application_documents.update_one(
        {"_id": ObjectId(uploaded["id"])}, {"$set": {"verification_status": "rejected"}}
    )
    replacement = await upload_pan(client, headers, product, aid)
    assert replacement["id"] != uploaded["id"] and replacement["doc_version"] == 2
    assert (await mock_db.applications.find_one({"_id": ObjectId(aid)}))[
        "status"
    ] == "submitted"


async def test_shared_history_and_unavailable_declaration_are_partner_scoped(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    _, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    draft, _ = await manual_draft(client, headers, product)
    aid = draft["id"]
    tid = product["document_type_id"]
    declared = await client.post(
        f"/api/v1/referral-partners/me/referrals/{aid}/document-not-available/{tid}",
        headers=headers,
        json={"version": draft["version"]},
    )
    assert declared.status_code == 200, declared.text
    latest = await client.get(
        f"/api/v1/referral-partners/me/referrals/{aid}", headers=headers
    )
    assert latest.headers["cache-control"] == "no-store"
    assert latest.json()["data"]["documents"][0]["document_status"] == "not_available"
    assert (await mock_db.applications.find_one({"_id": ObjectId(aid)}))[
        "status"
    ] == "draft"
    from test_referral_partner_management import _create_and_approve_partner

    _, other = await _create_and_approve_partner(
        client, mock_db, owner_headers, mobile="9700060011"
    )
    denied = await client.get(
        f"/api/v1/referral-partners/me/referrals/{aid}/document-history/{tid}",
        headers=other,
    )
    assert denied.status_code == 404
    denied = await client.post(
        f"/api/v1/referral-partners/me/referrals/{aid}/document-not-available/{tid}",
        headers=other,
        json={"version": latest.json()["data"]["version"]},
    )
    assert denied.status_code == 404


@pytest.fixture
async def pin_mongo(partner_replica_db):
    return partner_replica_db


import test_customer_pin_registration as customer_pin_fixture

registration = customer_pin_fixture.registration


@pytest.mark.skipif(
    os.environ.get("AFS_CUSTOMER_PIN_BROWSER_CHECK") != "1",
    reason="Opt-in isolated browser with a local frontend preview",
)
async def test_existing_customer_pin_browser_with_owned_mongo(
    registration, monkeypatch
):
    from test_customer_pin_browser import (
        test_customer_registration_login_forgot_pin_browser,
    )

    await test_customer_registration_login_forgot_pin_browser(registration, monkeypatch)


async def test_ambiguous_upload_database_outcome_retains_file_for_review(client,mock_db,owner_headers,private_store,monkeypatch):
    from motor.motor_asyncio import AsyncIOMotorCollection
    from pymongo.errors import AutoReconnect
    _,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    draft,_=await manual_draft(client,headers,product)
    original=AsyncIOMotorCollection.insert_one
    async def uncertain(collection,*args,**kwargs):
        if collection.name=="application_documents":
            raise AutoReconnect("Synthetic uncertain document acknowledgement")
        return await original(collection,*args,**kwargs)
    count=len(private_store.objects)
    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection,"insert_one",uncertain)
        response=await client.post(f"/api/v1/referral-partners/me/referrals/{draft['id']}/documents",headers=headers,data={"document_type_id":product["document_type_id"]},files={"file":("pan.png",image_bytes(),"image/png")})
    assert response.status_code==409,response.text
    assert len(private_store.objects)==count+1
    assert await mock_db.audit_logs.find_one({"event_type":"partner_referral_upload_unconfirmed"})
    assert await mock_db.application_documents.count_documents({"application_id":draft["id"]})==0
    assert (await mock_db.applications.find_one({"_id":ObjectId(draft["id"])}))["status"]=="draft"
