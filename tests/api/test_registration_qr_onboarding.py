"""QR context composes existing OTP/PIN registration and application submission."""

from uuid import uuid4

from app.features.auth.models import User
from app.features.public_qr.service import PermanentQR
from bson import ObjectId
from test_customer import _seed_product_and_form, _seed_workflow_definitions
from test_customer_pin_registration import DETAILS, verified
from test_customer_pin_registration import registration as registration_fixture
from test_new_customer_registration_flow import partner_replica_db as replica_fixture
from test_new_customer_registration_flow import pin_mongo as mongo_fixture

registration = registration_fixture
pin_mongo = mongo_fixture
partner_replica_db = replica_fixture


async def test_qr_verified_registration_draft_submission_preserve_source(
    registration, monkeypatch
):
    from app.features.auth import pin_service

    monkeypatch.setattr(pin_service.secrets, "randbelow", lambda n: 8621)
    client, db, _ = registration
    owner = User.model_validate(
        {"_id": ObjectId(), "mobile": "9000000044", "role": "owner"}
    )
    qr = await PermanentQR(db).generate("registration", owner)
    token = await PermanentQR(db).registration_context(qr["public_id"])
    proof, _ = await verified(registration)
    response = await client.post(
        "/api/v1/customer-registration/complete",
        json=DETAILS | {"authorization": proof, "qr_entry_token": token},
    )
    assert response.status_code == 200, response.text
    identity = await db.users.find_one({"mobile": DETAILS["mobile"]})
    assert identity["registration_source"] == "qr_customer"
    assert identity["registration_qr_id"] == qr["public_id"]
    from app.features.leads.document_collection import CollectionFilters, grouped

    records = await grouped(
        db,
        owner,
        CollectionFilters(source_id="submission:qr_customer"),
        page=1,
        page_size=20,
        group_key=None,
    )
    assert records.data["total"] == 1
    assert records.data["items"][0]["submission_source"] == "qr_customer"
    assert records.data["items"][0]["primary"] is None  # no artificial application
    login = await client.post(
        "/api/v1/auth/pin/login",
        json={"mobile": DETAILS["mobile"], "pin": DETAILS["pin"]},
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    product = await _seed_product_and_form(db)
    await _seed_workflow_definitions(db)
    response = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={
            "product_category": "loan",
            "product_id": product["product_id"],
            "request_key": str(uuid4()),
            "qr_entry_token": token,
        },
    )
    assert response.status_code == 200, response.text
    app = response.json()["data"]
    response = await client.patch(
        f"/api/v1/applications/{app['id']}",
        headers=headers,
        json={
            "form_data": {"loan_amount": 50000},
            "pending_profile": {
                "full_name": "Dummy QR Customer",
                "email": "dummyqr@example.com",
                "date_of_birth": "1990-04-17",
                "pan_number": "ABCDE1234F",
                "aadhaar_number": "123456789012",
                "line1": "Dummy Street",
                "city": "Pune",
                "state": "Maharashtra",
                "pincode": "411001",
            },
        },
    )
    assert response.status_code == 200, response.text
    upload = await client.post(
        f"/api/v1/applications/{app['id']}/documents/upload-url",
        headers=headers,
        json={
            "document_type_id": product["document_type_id"],
            "file_name": "dummy-pan.pdf",
        },
    )
    assert upload.status_code == 200, upload.text
    document = await client.post(
        f"/api/v1/applications/{app['id']}/documents",
        headers=headers,
        json={
            "document_type_id": product["document_type_id"],
            "file_name": "dummy-pan.pdf",
            "s3_key": upload.json()["data"]["s3_key"],
        },
    )
    assert document.status_code == 200, document.text
    response = await client.post(
        f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
    )
    assert response.status_code == 200, response.text
    stored = await db.applications.find_one({"_id": ObjectId(app["id"])})
    assert (
        stored["status"] == "submitted" and stored["submission_source"] == "qr_customer"
    )
    assert stored["customer_id"] and await db.customers.count_documents({}) == 1
    assert (
        await db.application_workflows.count_documents({"application_id": app["id"]})
        == 1
    )
