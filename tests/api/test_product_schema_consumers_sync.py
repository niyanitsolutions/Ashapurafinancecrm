"""Immutable disposable schema fixtures read by all four real intake workflows.

These are newly created test products, never changes to existing business schemas.
"""

from copy import deepcopy
from uuid import uuid4

import pytest
from app.features.auth.models import User
from app.features.auth.service import AuthService, RequestContext
from app.features.customer.models import ApplicationFormDefinition, FormFieldDefinition
from app.features.system_settings.models import LoanProduct
from bson import ObjectId
from test_partner_daily_commission_workflow import mock_db as db_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_kyc import private_store as store_fixture
from test_partner_referrals import setup_referral

mock_db = db_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
BASE = "/api/v1"


@pytest.fixture
async def products(mock_db):
    result = []
    # Independent newly seeded metadata; every consumer reads these exact records.
    for name, upi_required, upi_hidden, pan_hidden in [
        ("Personal Loan fixture", False, False, False),
        ("Business Loan fixture", True, False, True),
        ("Vehicle Loan fixture", False, True, False),
    ]:
        product = LoanProduct(name=name)
        pid = str(
            (
                await mock_db.loan_products.insert_one(
                    product.model_dump(exclude={"id"})
                )
            ).inserted_id
        )
        fields = [
            FormFieldDefinition(
                key="loan_amount",
                label="Loan Amount",
                field_type="number",
                required=True,
                section="Basics",
            ),
            FormFieldDefinition(
                key="upi_id",
                label="UPI ID",
                field_type="text",
                required=upi_required,
                hidden=upi_hidden,
                section="Payment",
            ),
            FormFieldDefinition(
                key="pan_number",
                label="PAN",
                field_type="text",
                required=not pan_hidden,
                hidden=pan_hidden,
                section="Identity",
                validation={"format": "pan"},
            ),
        ]
        schema = ApplicationFormDefinition(
            product_category="loan", product_id=pid, fields=fields, status="active"
        )
        sid = (
            await mock_db.application_form_definitions.insert_one(
                schema.model_dump(exclude={"id"})
            )
        ).inserted_id
        original = await mock_db.application_form_definitions.find_one({"_id": sid})
        result.append(
            {
                "id": pid,
                "schema_id": str(sid),
                "original": original,
                "required_upi": upi_required,
                "hidden_pan": pan_hidden,
                "hidden_upi": upi_hidden,
            }
        )
    return result


async def customer_session(db, redis, number):
    user = User(
        mobile=number, role="customer", status="active", is_mobile_verified=True
    )
    user.id = str(
        (
            await db.users.insert_one(
                user.model_dump(exclude={"id"}) | {"registration_method": "mobile_pin"}
            )
        ).inserted_id
    )
    session = await AuthService(db, redis).issue_session(
        user=user,
        ctx=RequestContext(ip_address="127.0.0.1", user_agent="schema-consumer-test"),
        login_method="pin",
    )
    return {"Authorization": "Bearer " + session.access_token}


async def test_all_four_consumers_share_schema_validation_and_preserve_records(
    client, mock_db, mock_redis, owner_headers, private_store, monkeypatch, products
):
    _, partner, _ = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    for index, product in enumerate(products):
        data = {
            "loan_amount": 50000,
            **({} if product["hidden_pan"] else {"pan_number": "ABCDE1234F"}),
            **({"upi_id": "dummy@upi"} if product["required_upi"] else {}),
        }
        for mode in ("staff", "partner", "link", "portal"):
            answers = deepcopy(data)
            mobile = (
                f"98650{index}{['staff', 'partner', 'link', 'portal'].index(mode)}001"
            )
            if mode == "staff":
                response = await client.post(
                    BASE + "/staff-customer-intake",
                    headers=owner_headers,
                    json={
                        "mobile": mobile,
                        "product_id": product["id"],
                        "request_key": str(uuid4()),
                        "form_data": answers,
                        "profile": {
                            "full_name": "Dummy Schema Applicant",
                            "date_of_birth": "1990-01-01",
                        },
                    },
                )
                assert response.status_code == 200, response.text
                app = response.json()["data"]
                auth = owner_headers
            elif mode == "partner":
                response = await client.post(
                    BASE + "/referral-partners/me/referrals",
                    headers=partner,
                    json={
                        "request_key": str(uuid4()),
                        "full_name": "Dummy Schema Applicant",
                        "mobile": mobile,
                        "date_of_birth": "1990-01-01",
                        "product_id": product["id"],
                        "customer_consent": True,
                        "form_data": answers,
                    },
                )
                assert response.status_code == 200, response.text
                app = response.json()["data"]
                auth = partner
            else:
                auth = await customer_session(mock_db, mock_redis, mobile)
                if mode == "link":
                    created = await client.post(
                        BASE + "/referral-partners/me/customer-links",
                        headers=partner,
                        json={"product_id": product["id"]},
                    )
                    assert created.status_code == 200, created.text
                    token = created.json()["data"]["path"].split("/")[-1]
                    claimed = await client.post(
                        f"{BASE}/partner-links/{token}/claim",
                        headers=auth,
                        json={"request_key": str(uuid4()), "customer_consent": True},
                    )
                    assert claimed.status_code == 200, claimed.text
                    aid = claimed.json()["data"]["application_id"]
                else:
                    created = await client.post(
                        BASE + "/applications",
                        headers=auth,
                        json={
                            "product_category": "loan",
                            "product_id": product["id"],
                            "request_key": str(uuid4()),
                        },
                    )
                    assert created.status_code == 200, created.text
                    aid = created.json()["data"]["id"]
                edited = await client.patch(
                    f"{BASE}/applications/{aid}",
                    headers=auth,
                    json={
                        "form_data": answers,
                        "pending_profile": {"full_name": "Dummy Schema Applicant"},
                    },
                )
                assert edited.status_code == 200, edited.text
                app = edited.json()["data"]
            aid = app["id"]
            stored = await mock_db.applications.find_one({"_id": ObjectId(aid)})
            assert stored["form_definition_id"] == product["schema_id"]
            if mode == "partner":
                detail = await client.get(
                    f"{BASE}/referral-partners/me/referrals/{aid}", headers=auth
                )
                definition = detail.json()["data"]["form"]
            else:
                detail = await client.get(
                    f"{BASE}/applications/{aid}/form-definition", headers=auth
                )
                definition = detail.json()["data"]
            assert detail.status_code == 200, detail.text
            assert [
                (f["key"], f["required"], f["hidden"]) for f in definition["fields"]
            ] == [
                (f["key"], f["required"], f["hidden"])
                for f in product["original"]["fields"]
            ]
            # Missing visible required fields cannot be bypassed by forged flags.
            await mock_db.applications.update_one(
                {"_id": ObjectId(aid)}, {"$set": {"form_data": {"loan_amount": 50000}}}
            )
            if mode == "partner":
                invalid = await client.post(
                    f"{BASE}/referral-partners/me/referrals/{aid}/action",
                    headers=auth,
                    json={
                        "version": app["version"],
                        "action": "submit_to_afs",
                        "hidden": True,
                        "required": False,
                    },
                )
            elif mode == "staff":
                invalid = await client.post(
                    f"{BASE}/applications/{aid}/staff-submit",
                    headers=auth,
                    json={"hidden": True, "required": False},
                )
            else:
                invalid = await client.post(
                    f"{BASE}/applications/{aid}/submit",
                    headers=auth,
                    json={"referral_consent": True, "hidden": True, "required": False},
                )
            assert invalid.status_code == 422, (mode, invalid.text)
            assert (await mock_db.applications.find_one({"_id": ObjectId(aid)}))[
                "status"
            ] == "draft"
            await mock_db.applications.update_one(
                {"_id": ObjectId(aid)}, {"$set": {"form_data": answers}}
            )
            if mode == "partner":
                response = await client.post(
                    f"{BASE}/referral-partners/me/referrals/{aid}/action",
                    headers=auth,
                    json={"version": app["version"], "action": "submit_to_afs"},
                )
            elif mode == "staff":
                response = await client.post(
                    f"{BASE}/applications/{aid}/staff-submit", headers=auth, json={}
                )
            else:
                response = await client.post(
                    f"{BASE}/applications/{aid}/submit",
                    headers=auth,
                    json={"referral_consent": True},
                )
            assert response.status_code == 200, (mode, product["id"], response.text)
        assert (
            await mock_db.application_form_definitions.find_one(
                {"_id": ObjectId(product["schema_id"])}
            )
            == product["original"]
        )


async def test_mismatched_product_schema_rejected_without_mutation(
    client, mock_db, mock_redis, products
):
    headers = await customer_session(mock_db, mock_redis, "9865999001")
    created = await client.post(
        BASE + "/applications",
        headers=headers,
        json={
            "product_category": "loan",
            "product_id": products[0]["id"],
            "request_key": str(uuid4()),
        },
    )
    aid = created.json()["data"]["id"]
    # Corrupt only a disposable application relationship, not either schema.
    await mock_db.applications.update_one(
        {"_id": ObjectId(aid)},
        {"$set": {"form_definition_id": products[1]["schema_id"]}},
    )
    original = await mock_db.applications.find_one({"_id": ObjectId(aid)})
    for response in [
        await client.get(f"{BASE}/applications/{aid}/form-definition", headers=headers),
        await client.patch(
            f"{BASE}/applications/{aid}",
            headers=headers,
            json={"form_data": {"loan_amount": 1}},
        ),
        await client.post(
            f"{BASE}/applications/{aid}/submit", headers=headers, json={}
        ),
    ]:
        assert response.status_code == 409, response.text
    assert await mock_db.applications.find_one({"_id": ObjectId(aid)}) == original


async def test_historical_draft_keeps_its_schema_while_new_intake_uses_active_version(
    client, mock_db, mock_redis
):
    from app.features.customer.models import Application
    from test_customer import _seed_workflow_definitions

    await _seed_workflow_definitions(mock_db)
    headers = await customer_session(mock_db, mock_redis, "9865888001")
    identity = await mock_db.users.find_one({"mobile": "9865888001"})
    pid = str(
        (
            await mock_db.loan_products.insert_one(
                LoanProduct(name="Versioned disposable loan").model_dump(exclude={"id"})
            )
        ).inserted_id
    )
    basic = FormFieldDefinition(
        key="loan_amount", label="Loan Amount", field_type="number", required=True
    )
    old = ApplicationFormDefinition(
        product_category="loan",
        product_id=pid,
        status="archived",
        schema_version=1,
        fields=[basic],
    )
    active = ApplicationFormDefinition(
        product_category="loan",
        product_id=pid,
        status="active",
        schema_version=2,
        fields=[
            basic,
            FormFieldDefinition(
                key="upi_id", label="New version UPI", field_type="text", required=True
            ),
        ],
    )
    old_id = str(
        (
            await mock_db.application_form_definitions.insert_one(
                old.model_dump(exclude={"id"})
            )
        ).inserted_id
    )
    active_id = str(
        (
            await mock_db.application_form_definitions.insert_one(
                active.model_dump(exclude={"id"})
            )
        ).inserted_id
    )
    snapshots = await mock_db.application_form_definitions.find(
        {"product_id": pid}
    ).to_list(2)
    historical = Application(
        application_code="TEST-PINNED-DRAFT",
        user_id=str(identity["_id"]),
        product_category="loan",
        product_id=pid,
        form_definition_id=old_id,
        submission_source="customer_portal",
        form_data={"loan_amount": 50000},
        pending_profile={"full_name": "Historical Dummy"},
    )
    aid = str(
        (
            await mock_db.applications.insert_one(historical.model_dump(exclude={"id"}))
        ).inserted_id
    )
    form = await client.get(
        f"{BASE}/applications/{aid}/form-definition", headers=headers
    )
    assert form.status_code == 200 and form.json()["data"]["id"] == old_id
    submitted = await client.post(
        f"{BASE}/applications/{aid}/submit", headers=headers, json={}
    )
    assert submitted.status_code == 200, submitted.text
    started = await client.post(
        BASE + "/applications",
        headers=headers,
        json={
            "product_category": "loan",
            "product_id": pid,
            "request_key": str(uuid4()),
        },
    )
    assert started.status_code == 200, started.text
    assert started.json()["data"]["form_definition_id"] == active_id
    assert (
        await mock_db.application_form_definitions.find({"product_id": pid}).to_list(2)
        == snapshots
    )
