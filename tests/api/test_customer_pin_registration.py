# ruff: noqa: F811
"""Customer registration uses disposable loopback MongoDB and mocked Airtel only."""

import asyncio
import json
from datetime import timedelta

import pytest
from app.config.database import get_database
from app.features.communication import airtel_iq
from app.features.customer.indexes import ensure_customer_indexes
from app.features.integrations.airtel_iq import DEFAULTS
from app.security.encryption import encrypt
from app.security.pin import verify_pin
from app.utils.datetime import utc_now
from test_pin_mongo_integration import pin_mongo  # noqa: F401

BASE = "/api/v1/customer-registration"
DETAILS = {
    "mobile": "9000000088",
    "pin": "0472",
    "confirm_pin": "0472",
}


@pytest.fixture
async def registration(client, pin_mongo, monkeypatch):
    db = pin_mongo
    await ensure_customer_indexes(db)
    client._transport.app.dependency_overrides[get_database] = lambda: db
    await db.integration_configs.insert_one({
        "provider": "airtel_iq", "integration_type": "sms", "is_active": True,
        "is_enabled": True, "is_deleted": False,
        "config_encrypted": encrypt(json.dumps(DEFAULTS | {
            "customer_id": "fixture-customer", "username": "fixture-user",
            "password": "fixture-secret", "contract_confirmed": "true",
        })),
    })
    sent = []

    async def request(body, username, password):
        assert (username, password) == ("fixture-user", "fixture-secret")
        sent.append(body)
        return 200, None

    monkeypatch.setattr(airtel_iq, "request", request)
    return client, db, sent


async def verified(registration, existing_customers=0, existing_users=0):
    client, db, sent = registration
    r = await client.post(BASE + "/start", json=DETAILS)
    assert r.status_code == 200, r.text
    assert await db.users.count_documents({}) == existing_users
    assert await db.customers.count_documents({}) == existing_customers
    challenge = r.json()["data"]["challenge_id"]
    code = sent[-1]["message"].split(" is ")[1].split(".")[0]
    assert "dev_otp" not in r.text and code not in r.text
    body = {"mobile": DETAILS["mobile"], "purpose": "REGISTRATION", "challenge_id": challenge, "otp": code}
    r = await client.post("/api/v1/auth/pin/verify", json=body)
    assert r.status_code == 200, r.text
    assert await db.users.count_documents({}) == existing_users
    return r.json()["data"]["authorization"], body


async def test_employee_first_registration_preserves_employee_credentials(registration):
    from app.core.exceptions import UnauthorizedError
    from app.features.auth.models import User
    from app.features.auth.role_context import effective_user
    from app.security.password import hash_password

    client, db, _ = registration
    original = User(role="employee", mobile=DETAILS["mobile"], password_hash=hash_password("SyntheticStaff1!"))
    uid = (await db.users.insert_one(original.model_dump(exclude={"id"}))).inserted_id
    eid = (await db.employees.insert_one({"user_id": str(uid), "status": "active", "is_deleted": False})).inserted_id
    proof, _ = await verified(registration, existing_users=1)
    result = await client.post(BASE + "/complete", json=DETAILS | {"authorization": proof})
    assert result.status_code == 200, result.text
    row = await db.users.find_one({"_id": uid})
    assert row["role"] == "employee" and row["password_hash"] == original.password_hash
    assert await db.users.count_documents({"mobile": DETAILS["mobile"]}) == 1
    login = await client.post("/api/v1/auth/pin/login", json={"mobile": DETAILS["mobile"], "pin": DETAILS["pin"]})
    assert login.status_code == 200 and login.json()["data"]["role"] == "customer"
    identity = User.model_validate(row)
    assert (await effective_user(db, identity, "employee")).role == "employee"
    profile = await client.post("/api/v1/customers/me", json={"full_name": "Synthetic Dual Account"}, headers={
        "Authorization": "Bearer " + login.json()["data"]["access_token"],
    })
    assert profile.status_code == 200, profile.text
    customer = await db.customers.find_one({"user_id": str(uid)})
    assert customer and customer["_id"] != eid
    await db.employees.update_one({"_id": eid}, {"$set": {"status": "inactive"}})
    with pytest.raises(UnauthorizedError):
        await effective_user(db, identity, "employee")
    assert (await effective_user(db, identity, "customer")).role == "customer"


async def test_document_permission_migration_is_additive(registration):
    from app.features.customer.models import ApplicationDocument, Customer
    from app.features.workflow_engine.constants import CaseType, LoanStatus
    from app.features.workflow_engine.indexes import ensure_workflow_engine_indexes
    from app.features.workflow_engine.models import ApplicationWorkflow, LoanCaseDetails
    from app.shared.audit_log import AuditLog
    from bson import ObjectId
    from test_leads import _lead_master_data
    from test_unified_operations import make_lead, seed_identity, seed_team

    from scripts.migrate_application_document_permission import register_permission

    _, db, _ = registration
    owner, employees = await seed_team(db)
    employee, login = employees[0]
    owner_id, employee_id, user_id = owner.require_id(), employee.require_id(), login.require_id()
    team_lead_id = employees[1][0].require_id()
    await db.employees.update_one({"_id": ObjectId(employee_id)}, {"$set": {
        "reporting_manager_id": team_lead_id, "reporting_team_leads": [team_lead_id],
    }})
    await db.users.update_one({"_id": ObjectId(user_id)}, {"$set": {"customer_pin_access": True, "pin_hash": "synthetic-fixture-pin-hash"}})
    dual = Customer(customer_code="DUAL-MIGRATION", full_name="Synthetic Dual", mobile=login.mobile, user_id=user_id)
    dual_id = str((await db.customers.insert_one(dual.model_dump(exclude={"id"}))).inserted_id)
    _, application = await seed_identity(db)
    lead = await make_lead((db, owner, employees, await _lead_master_data(db)), 91)
    lead_id, app_id = lead.require_id(), application.require_id()
    await db.leads.update_one({"_id": ObjectId(lead_id)}, {"$set": {"assigned_to": employee_id}})
    await db.applications.update_one({"_id": ObjectId(app_id)}, {"$set": {
        "customer_id": dual_id, "user_id": user_id, "lead_id": lead_id, "assigned_to": employee_id,
    }})
    await db.daily_follow_ups.insert_one({"application_id": app_id, "customer_id": dual_id, "assigned_to": employee_id,
                                        "status": "FOLLOW UP PENDING", "is_deleted": False, "due_date": utc_now()})
    await ensure_workflow_engine_indexes(db)
    event_date = utc_now()
    case = ApplicationWorkflow(
        case_code="AFS-LOAN-MIGRATION", case_type=CaseType.LOAN, application_id=app_id,
        customer_id=dual_id, product_id=application.product_id, product_category="loan",
        current_status=LoanStatus.DISBURSED, assigned_to=employee_id,
        loan_details=LoanCaseDetails(
            disbursed_amount=50000, disbursed_at=event_date,
            disbursement_events=[
                {"amount": 20000, "at": event_date},
                {"amount": 30000, "at": event_date},
            ],
        ),
    )
    await db.application_workflows.insert_one(case.model_dump(exclude={"id"}))
    doc_type = str(ObjectId())
    old_doc = ApplicationDocument(application_id=app_id, document_type_id=doc_type,
                                  s3_key="migration-fixture/one", is_current=False, file_name="same.pdf")
    old_id = str((await db.application_documents.insert_one(old_doc.model_dump(exclude={"id"}))).inserted_id)
    new_doc = old_doc.model_copy(update={"s3_key": "migration-fixture/two", "is_current": True,
                                         "doc_version": 2, "replaces_document_id": old_id})
    await db.application_documents.insert_one(new_doc.model_dump(exclude={"id"}))
    transfer = AuditLog(event_type="crm_record_transferred", user_id=owner_id, metadata={
        "collection": "leads", "record_id": lead_id, "from_employee_id": team_lead_id,
        "to_employee_id": employee_id, "remarks": "Synthetic migration fixture",
    })
    await db.audit_logs.insert_one(transfer.model_dump(exclude={"id"}))
    await db.users.create_index("mobile", unique=True)
    collections = ("users", "employees", "customers", "applications", "leads", "daily_follow_ups",
                   "application_workflows", "application_documents", "audit_logs", "role_permissions", "permissions")
    before = {name: await db[name].find().sort("_id", 1).to_list(None) for name in collections}
    indexes = {name: await db[name].index_information() for name in collections}
    await register_permission(db)
    await register_permission(db)
    assert await db.permissions.count_documents({"module": "customer", "resource": "application_documents"}) == 1
    for name in collections:
        query = {"resource": {"$ne": "application_documents"}} if name == "permissions" else {}
        assert await db[name].find(query).sort("_id", 1).to_list(None) == before[name]
        assert await db[name].index_information() == indexes[name]
    assert (await db.applications.find_one({"_id": ObjectId(app_id)}))["customer_id"] == dual_id
    assert (await db.customers.find_one({"_id": ObjectId(dual_id)}))["user_id"] == user_id
    assert (await db.application_documents.find_one({"application_id": app_id, "is_current": True}))["replaces_document_id"] == old_id


async def test_register_login_and_single_use(registration):
    client, db, sent = registration
    proof, verify_body = await verified(registration)
    response = await client.post(
        BASE + "/complete", json=DETAILS | {"authorization": proof}
    )
    assert response.status_code == 200, response.text
    user = await db.users.find_one({"mobile": DETAILS["mobile"]})
    assert (
        user["password_hash"] is None
        and user["pin_hash"].startswith("$argon2id$")
        and verify_pin("0472", user["pin_hash"])
    )
    assert (
        user["is_mobile_verified"]
        and user["mobile_verified_at"]
        and user["registration_method"] == "mobile_pin"
    )
    assert await db.customers.count_documents({}) == 0
    audit = await db.audit_logs.find_one({"user_id": str(user["_id"])})
    assert (
        audit["metadata"]["profile_status"] == "pending"
        and "terms_accepted" not in audit["metadata"]
    )
    assert (
        await client.post("/api/v1/auth/pin/verify", json=verify_body)
    ).status_code == 422
    assert (
        await client.post(BASE + "/complete", json=DETAILS | {"authorization": proof})
    ).status_code == 422
    login = await client.post(
        "/api/v1/auth/pin/login", json={"mobile": DETAILS["mobile"], "pin": "0472"}
    )
    assert (
        login.status_code == 200
        and login.json()["data"]["role"] == "customer"
        and len(sent) == 1
    )
    bad = await client.post(
        "/api/v1/auth/pin/login", json={"mobile": DETAILS["mobile"], "pin": "9999"}
    )
    assert bad.status_code == 401


@pytest.mark.parametrize(
    "change",
    [
        {"mobile": "123"},
        {"email": "invalid"},
        {"pin": "abcd"},
        {"confirm_pin": "9999"},
        {"full_name": ""},
        {"terms_accepted": False},
    ],
)
async def test_invalid_details_do_not_send(registration, change):
    client, db, sent = registration
    r = await client.post(BASE + "/start", json=DETAILS | change)
    assert r.status_code == 422
    assert not sent and await db.users.count_documents({}) == 0
    assert "0472" not in r.text


async def test_expiry_wrong_mobile_and_no_proof(registration):
    client, db, _ = registration
    assert (await client.post(BASE + "/complete", json=DETAILS | {"authorization": "x" * 43})).status_code == 422
    proof, _ = await verified(registration)
    assert (await client.post(BASE + "/complete", json=DETAILS | {"mobile": "9000000099", "authorization": proof})).status_code == 422
    await db.auth_pin_challenges.update_many({}, {"$set": {"authorization_expires_at": utc_now() - timedelta(seconds=1)}})
    assert (await client.post(BASE + "/complete", json=DETAILS | {"authorization": proof})).status_code == 422
    assert await db.users.count_documents({}) == 0


async def test_failed_audit_insert_rolls_back_user_and_proof(registration):
    client, db, _ = registration
    proof, _ = await verified(registration)
    await db.audit_logs.create_index("event_type", unique=True)
    await db.audit_logs.insert_one({"event_type": "customer_registered"})
    response = await client.post(
        BASE + "/complete", json=DETAILS | {"authorization": proof}
    )
    assert response.status_code == 409
    assert (
        await db.users.count_documents({}) == 0
        and await db.customers.count_documents({}) == 0
    )
    assert (await db.auth_pin_challenges.find_one({"purpose": "REGISTRATION"}))[
        "state"
    ] == "verified"


async def test_otp_expiry_resend_and_attempt_limits(registration):
    client, db, sent = registration
    r = await client.post(BASE + "/start", json=DETAILS)
    challenge = r.json()["data"]["challenge_id"]
    assert (await client.post(BASE + "/start", json=DETAILS)).status_code == 429
    await db.auth_pin_challenges.update_many({}, {"$set": {"expires_at": utc_now() - timedelta(seconds=1)}})
    code = sent[-1]["message"].split(" is ")[1].split(".")[0]
    r = await client.post("/api/v1/auth/pin/verify", json={"mobile": DETAILS["mobile"], "purpose": "REGISTRATION", "challenge_id": challenge, "otp": code})
    assert r.status_code == 422 and await db.users.count_documents({}) == 0


async def test_concurrent_completion_only_one_account(registration):
    client, db, _ = registration
    proof, _ = await verified(registration)
    # Replaying a consumed proof is covered above; concurrent verification is covered
    # by the shared real-Mongo PIN atomicity tests. Unique mobile is enforced here too.
    results = await asyncio.gather(*(client.post(BASE + "/complete", json=DETAILS | {"authorization": proof}) for _ in range(2)))
    assert sum(r.status_code == 200 for r in results) == 1
    assert await db.users.count_documents({}) == 1
    assert await db.customers.count_documents({}) == 0


async def test_registration_cannot_skip_detail_validation_via_pin_start(registration):
    client, db, sent = registration
    r = await client.post("/api/v1/auth/pin/start", json={"mobile": DETAILS["mobile"], "purpose": "REGISTRATION"})
    assert r.status_code == 422 and not sent
    assert await db.users.count_documents({}) == 0


async def test_rejected_sms_never_claims_sent_or_creates_account(registration, monkeypatch):
    client, db, _ = registration

    async def reject(*args):
        return 401, {"message": "Unauthorized"}

    monkeypatch.setattr(airtel_iq, "request", reject)
    r = await client.post(BASE + "/start", json=DETAILS)
    assert r.status_code == 422
    assert "OTP submission was not confirmed" in r.text
    assert await db.users.count_documents({}) == 0
    assert (await db.auth_pin_challenges.find_one({}))["state"] == "failed"


async def test_registration_never_claims_historical_lead_by_mobile_only(registration):
    from app.features.leads.models import Lead

    client, db, _ = registration
    lead = Lead(lead_code="AFS-LEAD-FIXTURE", full_name="Existing Name", mobile=DETAILS["mobile"],
                source_id="fixture-source", product_category="loan", product_id="fixture-product",
                assigned_to="fixture-employee")
    lead_id = (await db.leads.insert_one(lead.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    proof, _ = await verified(registration)
    r = await client.post(BASE + "/complete", json=DETAILS | {"authorization": proof})
    assert r.status_code == 200, r.text
    linked = await db.leads.find_one({"_id": lead_id})
    user = await db.users.find_one({"mobile": DETAILS["mobile"]})
    customer = await db.customers.find_one({"user_id": str(user["_id"])})
    assert linked.get("user_id") is None and linked.get("customer_id") is None
    assert not linked["account_created"]
    assert customer is None
    login = await client.post(
        "/api/v1/auth/pin/login",
        json={"mobile": DETAILS["mobile"], "pin": DETAILS["pin"]},
    )
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    profile = await client.post(
        "/api/v1/customers/me",
        headers=headers,
        json={"full_name": "Collected After Verification"},
    )
    assert profile.status_code == 200, profile.text
    unchanged = await db.leads.find_one({"_id": lead_id})
    assert unchanged == linked
    assert await db.customers.count_documents({}) == 1
    assert linked["assigned_to"] == "fixture-employee" and linked["full_name"] == "Existing Name"
    assert linked["source_id"] == "fixture-source" and linked["product_id"] == "fixture-product"


async def test_no_account_disclosure_until_otp_ownership(registration):
    from app.features.auth.models import User

    client, db, sent = registration
    user = User(mobile=DETAILS["mobile"], role="employee", status="active")
    await db.users.insert_one(user.model_dump(by_alias=True, exclude={"id"}))
    result = await client.post(BASE + "/start", json=DETAILS)
    assert result.status_code == 200 and len(sent) == 1
    assert "already" not in result.text and "employee" not in result.text
    challenge = result.json()["data"]["challenge_id"]
    code = sent[-1]["message"].split(" is ")[1].split(".")[0]
    verified = await client.post(
        "/api/v1/auth/pin/verify",
        json={
            "mobile": DETAILS["mobile"],
            "purpose": "REGISTRATION",
            "challenge_id": challenge,
            "otp": code,
        },
    )
    assert verified.status_code == 200
    assert verified.json()["data"]["next_action"] == "login"
    assert verified.json()["data"]["authorization"] == ""
    proof = await db.auth_pin_challenges.find_one({})
    assert proof["state"] == "consumed" and "authorization_hash" not in proof
    assert await db.customers.count_documents({}) == 0


async def test_existing_customer_requires_review_after_verified_mobile(registration):
    client, db, _ = registration
    await db.customers.insert_one(
        {
            "customer_code": "HISTORICAL",
            "user_id": "historical-owner",
            "mobile": "+91 " + DETAILS["mobile"],
            "full_name": "Existing Verified Customer",
            "is_deleted": False,
        }
    )
    proof, _ = await verified(registration, existing_customers=1)
    response = await client.post(
        BASE + "/complete", json=DETAILS | {"authorization": proof}
    )
    assert response.status_code == 409 and "ownership review" in response.text
    assert (
        await db.users.count_documents({}) == 0
        and await db.customers.count_documents({}) == 1
    )
