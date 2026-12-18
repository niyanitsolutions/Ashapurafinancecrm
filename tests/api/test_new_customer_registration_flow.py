"""Integrated new PIN customer onboarding; isolated replica DB and mocked SMS."""

import asyncio
from uuid import uuid4

import pytest
import test_customer_pin_registration as registration_tests
import test_partner_account_creation_mongo as replica
from app.features.auth.indexes import ensure_auth_indexes
from app.features.customer.application_onboarding import profile
from app.features.customer.models import FormFieldDefinition
from app.security.encryption import decrypt
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorCollection
from test_customer import _seed_product_and_form, _seed_workflow_definitions

partner_replica_db = replica.partner_replica_db
registration = registration_tests.registration


@pytest.fixture
async def pin_mongo(partner_replica_db):
    await ensure_auth_indexes(partner_replica_db)
    return partner_replica_db


@pytest.fixture
async def onboarding(registration):
    client, db, _sent = registration
    proof, _ = await registration_tests.verified(registration)
    result = await client.post(
        registration_tests.BASE + "/complete",
        json=registration_tests.DETAILS | {"authorization": proof},
    )
    assert result.status_code == 200, result.text
    login = await client.post(
        "/api/v1/auth/pin/login",
        json={"mobile": registration_tests.DETAILS["mobile"], "pin": "0472"},
    )
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    await _seed_workflow_definitions(db)
    product = await _seed_product_and_form(db)
    await db.application_form_definitions.update_one(
        {"product_id": product["product_id"]},
        {"$set": {"required_documents": []}},
    )
    return client, db, headers, product


async def start(context):
    client, _, headers, product = context
    response = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={
            "product_category": "loan",
            "product_id": product["product_id"],
            "request_key": str(uuid4()),
            "resume_draft": True,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def ready(context):
    client, _, headers, _ = context
    app = await start(context)
    response = await client.patch(
        f"/api/v1/applications/{app['id']}",
        headers=headers,
        json={
            "form_data": {"loan_amount": 50000},
            "pending_profile": {
                "full_name": "New Applicant",
                "email": "applicant@example.com",
                "date_of_birth": "1990-04-17",
                "pan_number": "ABCDE1234F",
                "aadhaar_number": "123456789012",
                "line1": "Example Street",
                "city": "Pune",
                "state": "Maharashtra",
                "pincode": "411001",
            },
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def test_profile_deferred_draft_resume_atomic_submission_and_existing_applications(
    onboarding,
):
    client, db, headers, product = onboarding
    applications = await asyncio.gather(*(start(onboarding) for _ in range(4)))
    assert len({app["id"] for app in applications}) == 1
    assert await db.customers.count_documents({}) == 0
    app = await ready(onboarding)
    assert app["pending_profile"]["full_name"] == "New Applicant"
    assert app["pending_profile"]["has_pan_number"]
    assert "ABCDE1234F" not in str(app["pending_profile"])
    stored = await db.applications.find_one({"_id": ObjectId(app["id"])})
    assert stored["pending_profile"]["pan_number"] != "ABCDE1234F"
    # A subsequent autosave sends only the safe/public values and keeps secrets.
    await client.patch(
        f"/api/v1/applications/{app['id']}",
        headers=headers,
        json={"pending_profile": app["pending_profile"]},
    )
    response = await client.post(
        f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["status"] == "submitted" and result["customer_id"]
    customer = await db.customers.find_one({"_id": ObjectId(result["customer_id"])})
    assert customer["mobile"] == registration_tests.DETAILS["mobile"]
    assert (
        customer["full_name"] == "New Applicant"
        and customer["address"]["city"] == "Pune"
    )
    assert decrypt(customer["pan_number_encrypted"]) == "ABCDE1234F"
    assert decrypt(customer["aadhaar_number_encrypted"]) == "123456789012"
    assert customer["customer_code"].startswith("AFS-CUS-")
    assert result["application_code"].startswith("AFS-APP-")
    assert (
        await db.application_workflows.count_documents({"application_id": app["id"]})
        == 1
    )
    assert (
        await client.post(
            f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
        )
    ).status_code == 200
    assert (
        await db.customers.count_documents({})
        == await db.applications.count_documents({})
        == 1
    )
    another = await start(onboarding)
    assert (
        another["id"] != app["id"] and another["customer_id"] == result["customer_id"]
    )
    assert await db.customers.find_one({"_id": customer["_id"]}) == customer
    assert product["product_id"] == result["product_id"]


async def test_failed_submission_rolls_back_profile_status_and_case(
    onboarding, monkeypatch
):
    client, db, headers, _ = onboarding
    app = await ready(onboarding)
    original = AsyncIOMotorCollection.insert_one

    async def fail(collection, document, *args, **kwargs):
        if (
            collection.name == "audit_logs"
            and document.get("event_type") == "application_submitted"
        ):
            raise RuntimeError("Injected submission failure")
        return await original(collection, document, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", fail)
    with pytest.raises(RuntimeError):
        await client.post(
            f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
        )
    assert await db.customers.count_documents({}) == 0
    assert (await db.applications.find_one({"_id": ObjectId(app["id"])}))[
        "status"
    ] == "draft"
    assert await db.application_workflows.count_documents({}) == 0
    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", original)
    assert (
        await client.post(
            f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
        )
    ).status_code == 200


async def test_required_fields_and_idor_and_missing_profile_remain_protected(
    onboarding,
):
    client, db, headers, _ = onboarding
    app = await start(onboarding)
    assert (
        await client.post(
            f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
        )
    ).status_code == 422
    assert await db.customers.count_documents({}) == 0
    assert (await client.get(f"/api/v1/applications/{app['id']}")).status_code == 401
    assert (
        await client.get("/api/v1/applications/" + str(ObjectId()), headers=headers)
    ).status_code == 404


async def test_cross_customer_draft_profile_and_submission_are_private(onboarding):
    from app.features.auth.models import User
    from app.security.pin import hash_pin

    client, db, _headers, _ = onboarding
    app = await ready(onboarding)
    other = User(
        mobile="9000000071",
        role="customer",
        pin_hash=hash_pin("5938"),
        is_mobile_verified=True,
    )
    await db.users.insert_one(other.model_dump(exclude={"id"}))
    login = await client.post(
        "/api/v1/auth/pin/login", json={"mobile": other.mobile, "pin": "5938"}
    )
    other_headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    for method, suffix, body in [
        ("GET", "", None),
        ("PATCH", "", {"pending_profile": {"full_name": "Intruder"}}),
        ("POST", "/submit", {}),
    ]:
        response = await client.request(
            method,
            f"/api/v1/applications/{app['id']}{suffix}",
            headers=other_headers,
            json=body,
        )
        assert response.status_code == 403
        assert (
            "ABCDE1234F" not in response.text and "New Applicant" not in response.text
        )


async def test_concurrent_submissions_and_existing_profile_are_not_duplicated(
    onboarding,
):
    client, db, headers, _ = onboarding
    app = await ready(onboarding)
    product = await _seed_product_and_form(db, product_name="Business Loan")
    await db.application_form_definitions.update_one(
        {"product_id": product["product_id"]}, {"$set": {"required_documents": []}}
    )
    pending = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={"product_category": "loan", "product_id": product["product_id"]},
    )
    pending_id = pending.json()["data"]["id"]
    results = await asyncio.gather(
        *(
            client.post(
                f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
            )
            for _ in range(3)
        )
    )
    assert any(result.status_code == 200 for result in results)
    assert all(result.status_code in {200, 409} for result in results), [
        result.text for result in results
    ]
    assert await db.customers.count_documents({}) == 1
    assert await db.application_workflows.count_documents({}) == 1
    before = await db.customers.find_one({})
    await client.patch(
        f"/api/v1/applications/{pending_id}",
        headers=headers,
        json={"form_data": {"loan_amount": 65000}},
    )
    resumed = await client.post(
        f"/api/v1/applications/{pending_id}/submit", headers=headers, json={}
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["data"]["customer_id"] == str(before["_id"])
    another = await start(onboarding)
    await client.patch(
        f"/api/v1/applications/{another['id']}",
        headers=headers,
        json={"form_data": {"loan_amount": 75000}},
    )
    result = await client.post(
        f"/api/v1/applications/{another['id']}/submit",
        headers=headers,
        json={"profile": {"full_name": "", "email": None}},
    )
    assert result.status_code == 200, result.text
    assert await db.customers.find_one({}) == before


async def test_unverified_accounts_cannot_bypass_profile_gate(onboarding):
    client, db, headers, product = onboarding
    await db.users.update_one(
        {"mobile": registration_tests.DETAILS["mobile"]},
        {"$set": {"is_mobile_verified": False}},
    )
    response = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={"product_category": "loan", "product_id": product["product_id"]},
    )
    assert response.status_code == 422
    assert await db.applications.count_documents({}) == 0


def test_mapping_uses_visible_schema_fields_and_does_not_fabricate_profile():
    from types import SimpleNamespace

    schema = SimpleNamespace(
        fields=[
            FormFieldDefinition(
                key="full_name_as_per_pan_card", label="Applicant", field_type="text"
            ),
            FormFieldDefinition(key="pan_number", label="PAN", field_type="text"),
        ]
    )
    application = SimpleNamespace(
        pending_profile={"email": "person@example.com"},
        form_data={
            "full_name_as_per_pan_card": "Actual Applicant",
            "pan_number": "ABCDE1234F",
            "co_applicant_name": "Wrong",
        },
    )
    result = profile(application, schema, None)
    assert result.full_name == "Actual Applicant" and result.pan_number == "ABCDE1234F"
    assert result.email == "person@example.com" and result.address is None


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_NEW_REGISTRATION_BROWSER_CHECK") != "1",
    reason="Opt-in real local registration browser check",
)
async def test_new_registration_browser_journey(registration, monkeypatch):
    import json
    import os
    from pathlib import Path

    import uvicorn
    from app.features.auth import pin_service
    from app.security.password import hash_password
    from test_unified_operations import seed_team

    client, db, _ = registration
    await _seed_workflow_definitions(db)
    for name in ["Personal Loan", "Business Loan"]:
        product = await _seed_product_and_form(db, product_name=name)
        await db.application_form_definitions.update_one(
            {"product_id": product["product_id"]}, {"$set": {"required_documents": []}}
        )
    owner, employees = await seed_team(db)
    await db.users.update_one(
        {"_id": ObjectId(owner.require_id())},
        {"$set": {"password_hash": hash_password("OwnerPass1!")}},
    )
    monkeypatch.setattr(pin_service.secrets, "randbelow", lambda _: 8621)
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=18791,
            log_level="error",
            lifespan="off",
        )
    )
    task = asyncio.create_task(server.serve())
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        root = Path(__file__).resolve().parents[2]
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/new-customer-registration-ui-check.mjs"),
            cwd=root,
            env={
                **os.environ,
                "AFS_NEW_REGISTRATION_SEED": json.dumps(
                    {
                        "ownerMobile": owner.mobile,
                        "employeeId": employees[0][0].require_id(),
                        "employeeMobile": employees[0][1].mobile,
                    }
                ),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 360)
        assert process.returncode == 0, output.decode(errors="replace")
        assert await db.customers.count_documents({}) == 3
        assert await db.applications.count_documents({"status": "submitted"}) == 6
        print(output.decode(errors="replace"))
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task
