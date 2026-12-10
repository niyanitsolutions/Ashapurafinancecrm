"""Real Mongo integration for account -> draft -> submitted list/profile/rotation."""

import asyncio
import os
from uuid import uuid4

import pytest
import test_new_customer_registration_flow as registered
from app.features.auth.models import User
from app.features.customer.models import FormFieldDefinition
from app.features.customer.schemas import (
    StartApplicationRequest,
)
from app.features.customer.service import CustomerService
from app.features.leads.auto_assignment import AssignmentSettings
from app.features.leads.document_collection import CollectionFilters, grouped
from app.features.leads.models import Lead
from app.security.encryption import decrypt
from bson import ObjectId
from test_independent_assignment_rotation import setup as rotation_setup

partner_replica_db = registered.partner_replica_db
pin_mongo = registered.pin_mongo
registration = registered.registration
onboarding = registered.onboarding


async def listing(db, actor, **filters):
    return (await grouped(db, actor, CollectionFilters(**filters), 1, 200, None)).data


async def applicant(db, index):
    user = User(mobile=f"9812000{index:03d}", role="customer", is_mobile_verified=True)
    user.id = str(
        (
            await db.users.insert_one(
                {**user.model_dump(exclude={"id"}), "registration_method": "mobile_pin"}
            )
        ).inserted_id
    )
    return user


async def test_account_draft_submit_contact_status_profile_and_scope(
    onboarding, mock_redis
):
    client, db, headers, product = onboarding
    rotation, owner, employees, pool = await rotation_setup(db)
    await rotation.save(
        AssignmentSettings(enabled=True, employee_ids=pool[:2], version=1), owner
    )
    original = await listing(db, owner)
    assert original["total"] == 1
    row = original["items"][0]
    assert row["name"] == "Name unavailable" and row["mobile"] == "9000000088"
    assert row["application_count"] == 0 and row["primary"] is None
    assert (
        await db.applications.count_documents({})
        == await db.customers.count_documents({})
        == 0
    )
    assert (await listing(db, employees[0][1]))["total"] == 0
    assert (await listing(db, employees[0][1], assigned_to="__unassigned__"))["total"] == 0
    assert (await listing(db, owner, search="9000000088"))["total"] == 1
    assert (await listing(db, owner, customer_status="not_recorded"))["total"] == 1
    fields = [
        FormFieldDefinition(
            key=key, label=key, field_type="date" if key == "date_of_birth" else "text"
        )
        for key in [
            "full_name_as_per_pan_card",
            "mobile_number_linked_with_bank_account",
            "personal_email_id",
            "date_of_birth",
            "gender",
            "pan_card_number",
            "aadhaar_card_number",
            "current_residential_address_with_pin_code",
        ]
    ]
    await db.application_form_definitions.update_one(
        {"product_id": product["product_id"]},
        {"$push": {"fields": {"$each": [field.model_dump() for field in fields]}}},
    )
    response = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={
            "product_category": "loan",
            "product_id": product["product_id"],
            "request_key": str(uuid4()),
        },
    )
    assert response.status_code == 200, response.text
    app = response.json()["data"]
    data = {
        "loan_amount": 50000,
        "full_name_as_per_pan_card": "Ramesh Kumar",
        "mobile_number_linked_with_bank_account": "9876543210",
        "personal_email_id": "ramesh@example.com",
        "date_of_birth": "1995-08-15",
        "gender": "Male",
        "pan_card_number": "ABCDE1234F",
        "aadhaar_card_number": "123456789012",
        "current_residential_address_with_pin_code": "Example street, Chennai 600001",
    }
    saved = await client.patch(
        f"/api/v1/applications/{app['id']}", headers=headers, json={"form_data": data}
    )
    assert saved.status_code == 200, saved.text
    draft = (await listing(db, owner))["items"][0]
    assert draft["name"] == "Ramesh Kumar" and draft["mobile"] == "9876543210"
    assert (
        draft["primary"]["customer_status"] == "draft"
        and draft["application_count"] == 1
    )
    assert await db.customers.count_documents({}) == 0
    assert (await listing(db, owner, search="9876543210"))["total"] == 1
    assert (await listing(db, owner, customer_status="draft"))["total"] == 1
    assert (await listing(db, owner, customer_status="active"))["total"] == 0
    assert (await listing(db, employees[0][1]))["total"] == 1
    assert (await listing(db, employees[1][1]))["total"] == 0
    submitted = await client.post(
        f"/api/v1/applications/{app['id']}/submit", headers=headers, json={}
    )
    assert submitted.status_code == 200, submitted.text
    profile = await db.customers.find_one({})
    assert profile["full_name"] == "Ramesh Kumar" and profile["mobile"] == "9000000088"
    assert (
        profile["email"] == "ramesh@example.com"
        and profile["date_of_birth"].date().isoformat() == "1995-08-15"
    )
    assert decrypt(profile["pan_number_encrypted"]) == "ABCDE1234F"
    assert profile["gender"] == "male"
    assert decrypt(profile["aadhaar_number_encrypted"]) == "123456789012"
    assert (
        profile["address"]["line1"] == data["current_residential_address_with_pin_code"]
    )
    active = (await listing(db, owner))["items"][0]
    assert active["name"] == "Ramesh Kumar" and active["mobile"] == "9000000088"
    assert active["primary"]["customer_status"] == "active"
    assert (
        await db.customers.count_documents({})
        == await db.applications.count_documents({})
        == 1
    )
    assert (await rotation.settings())["sequence"] == 0
    assert (await rotation.settings())["document_collection_sequence"] == 1
    # The application-details endpoint and its existing assigned-employee scope remain.
    await CustomerService(db, mock_redis).get_application_for_staff(
        app["id"], employees[0][1]
    )


async def test_first_pin_applications_alternate_despite_unrelated_manual_leads(
    onboarding, mock_redis
):
    _, db, _, product = onboarding
    rotation, owner, _, pool = await rotation_setup(db)
    await rotation.save(
        AssignmentSettings(enabled=True, employee_ids=pool[:2], version=1), owner
    )
    people = [await applicant(db, i) for i in range(6)]
    originals = []
    for index, user in enumerate(people):
        lead = Lead(
            lead_code=f"HISTORY-{index}",
            full_name="Existing manual lead",
            mobile=user.mobile,
            source_id=str(ObjectId()),
            product_id=product["product_id"],
            product_category="loan",
            assigned_to=pool[0],
            assignment_origin="manual",
        )
        oid = (await db.leads.insert_one(lead.model_dump(exclude={"id"}))).inserted_id
        originals.append(await db.leads.find_one({"_id": oid}))
    service = CustomerService(db, mock_redis)
    apps = await asyncio.gather(
        *(
            service.start_application(
                StartApplicationRequest(
                    product_category="loan",
                    product_id=product["product_id"],
                    request_key=str(uuid4()),
                ),
                user,
            )
            for user in people
        )
    )
    records = (
        await db.applications.find({}).sort("assignment_sequence", -1).to_list(None)
    )
    assert [row.get("assignment_sequence") for row in records] == [
        -1,
        -2,
        -3,
        -4,
        -5,
        -6,
    ]
    assert [row["assigned_to"] for row in records] == pool[:2] * 3
    for original in originals:
        assert await db.leads.find_one({"_id": original["_id"]}) == original
    assert all(app.lead_id is None for app in apps)
    settings = await rotation.settings()
    assert settings["sequence"] == 0 and settings["document_collection_sequence"] == 6
    person = await applicant(db, 7)
    assert (
        await service.start_application(
            StartApplicationRequest(
                product_category="loan", product_id=product["product_id"]
            ),
            person,
        )
    ).assigned_to == pool[0]
    from app.features.customer.schemas import CompleteProfileRequest

    profile = await service.complete_profile(
        CompleteProfileRequest(full_name="Existing PIN Customer"), people[0]
    )
    another = await service.start_application(
        StartApplicationRequest(
            product_category="loan",
            product_id=product["product_id"],
            request_key=str(uuid4()),
        ),
        people[0],
    )
    assert another.assigned_to == pool[1]
    # Authenticated relationships still inherit an existing manual owner.
    await db.leads.update_one(
        {"_id": originals[0]["_id"]},
        {
            "$set": {
                "user_id": people[0].require_id(),
                "customer_id": profile.require_id(),
            }
        },
    )
    before = await rotation.settings()
    linked = await service.start_application(
        StartApplicationRequest(
            product_category="loan",
            product_id=product["product_id"],
            request_key=str(uuid4()),
        ),
        people[0],
    )
    assert linked.assigned_to == pool[0]
    assert await rotation.settings() == before


async def test_draft_overrides_profile_for_list_only_and_submitted_remains_unchanged(
    onboarding, mock_redis
):
    client, db, headers, product = onboarding
    _, owner, _, _ = await rotation_setup(db)
    from test_new_customer_registration_flow import ready

    first = await ready(onboarding)
    assert (
        await client.post(
            f"/api/v1/applications/{first['id']}/submit", headers=headers, json={}
        )
    ).status_code == 200
    profile = await db.customers.find_one({})
    user = User.model_validate(
        await db.users.find_one({"_id": ObjectId(profile["user_id"])})
    )
    app = await CustomerService(db, mock_redis).start_application(
        StartApplicationRequest(
            product_category="loan",
            product_id=product["product_id"],
            request_key=str(uuid4()),
        ),
        user,
    )
    await db.applications.update_one(
        {"_id": ObjectId(app.require_id())},
        {"$set": {"pending_profile": {"full_name": "Draft Applicant"}}},
    )
    children = (
        await grouped(db, owner, CollectionFilters(), 1, 200, str(profile["_id"]))
    ).data
    draft = next(row for row in children["items"] if row["id"] == app.require_id())
    submitted = next(row for row in children["items"] if row["id"] == first["id"])
    assert (
        draft["customer_name"] == "Draft Applicant"
        and draft["customer_status"] == "draft"
    )
    assert (
        submitted["customer_name"] == profile["full_name"]
        and submitted["customer_status"] == "active"
    )
    assert await db.customers.find_one({"_id": profile["_id"]}) == profile


@pytest.mark.skipif(
    os.environ.get("AFS_THREE_CUSTOMER_BROWSER_CHECK") != "1",
    reason="Opt-in integrated local browser",
)
async def test_three_issue_browser_flow(registration, mock_redis, monkeypatch):
    import json
    from pathlib import Path

    import uvicorn
    from app.features.auth import pin_service
    from app.security.password import hash_password
    from test_customer import _seed_product_and_form, _seed_workflow_definitions

    client, db, _ = registration
    await _seed_workflow_definitions(db)
    products = []
    for name in ["Personal Loan", "Business Loan"]:
        product = await _seed_product_and_form(db, product_name=name)
        await db.application_form_definitions.update_one(
            {"product_id": product["product_id"]}, {"$set": {"required_documents": []}}
        )
        products.append(product)
    fields = [
        FormFieldDefinition(key=key, label=label, field_type="text", required=True)
        for key, label in [
            ("full_name_as_per_pan_card", "Full Name (as per PAN Card)"),
            (
                "mobile_number_linked_with_bank_account",
                "Mobile Number (Linked with Bank Account)",
            ),
            ("personal_email_id", "Personal Email ID"),
            ("pan_card_number", "PAN Card Number"),
            (
                "current_residential_address_with_pin_code",
                "Current Residential Address with PIN Code",
            ),
        ]
    ]
    await db.application_form_definitions.update_one(
        {"product_id": products[0]["product_id"]},
        {"$push": {"fields": {"$each": [field.model_dump() for field in fields]}}},
    )
    rotation, owner, employees, pool = await rotation_setup(db)
    await rotation.save(
        AssignmentSettings(enabled=True, employee_ids=pool[:2], version=1), owner
    )
    await db.users.update_one(
        {"_id": ObjectId(owner.require_id())},
        {"$set": {"password_hash": hash_password("OwnerPass1!")}},
    )
    originals = []
    for index in range(3):
        lead = Lead(
            lead_code=f"BROWSER-HISTORY-{index}",
            full_name="Historical manual lead",
            mobile=f"90000000{90 + index}",
            source_id=str(ObjectId()),
            product_id=products[0]["product_id"],
            product_category="loan",
            assigned_to=pool[0],
            assignment_origin="manual",
        )
        oid = (await db.leads.insert_one(lead.model_dump(exclude={"id"}))).inserted_id
        originals.append(await db.leads.find_one({"_id": oid}))
    fresh = Lead(
        lead_code="BROWSER-FRESH",
        full_name="Fresh rotation sample",
        mobile="9000000055",
        source_id=str(ObjectId()),
        product_id=products[0]["product_id"],
        product_category="loan",
        auto_assignment_eligible=True,
    )
    fresh_id = (await db.leads.insert_one(fresh.model_dump(exclude={"id"}))).inserted_id
    await rotation.assign("leads", str(fresh_id), owner)
    assert (await rotation.settings())["sequence"] == 1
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
                        "employeeId": pool[0],
                        "employeeMobile": employees[0][1].mobile,
                    }
                ),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 420)
        assert process.returncode == 0, output.decode(errors="replace")
        rows = (
            await db.applications.find({}).sort("assignment_sequence", -1).to_list(None)
        )
        assert len(rows) == 6 and all(row["status"] == "submitted" for row in rows)
        assert [row["assigned_to"] for row in rows] == pool[:2] * 3
        assert [row["assignment_sequence"] for row in rows] == list(range(-1, -7, -1))
        assert (await rotation.settings())["sequence"] == 1
        assert (await rotation.settings())["document_collection_sequence"] == 6
        for original in originals:
            assert await db.leads.find_one({"_id": original["_id"]}) == original
        assert await db.customers.count_documents({}) == 3
        print(output.decode(errors="replace"))
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task
