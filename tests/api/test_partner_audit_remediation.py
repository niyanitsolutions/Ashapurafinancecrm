"""Audit fixes: insurance scheduling, ordinary creation and Employee hold isolation."""

import asyncio
from uuid import uuid4

import pytest
from bson import ObjectId
from test_customer import (
    _create_employee,
    _grant_customer_permission,
    _login,
    _seed_product_and_form,
)
from test_partner_account_creation_mongo import partner_replica_db  # noqa: F401
from test_partner_finance import disburse, ready_case, rule
from test_partner_kyc import private_store  # noqa: F401
from test_partner_referrals import manual_draft, setup_referral
from test_referral_partner_management import _seed_historical_referral

from app.features.auth.models import User
from app.features.customer.models import Application
from app.features.customer.schemas import CompleteProfileRequest, StartApplicationRequest
from app.features.customer.service import CustomerService
from app.features.referral_partner_management.indexes import (
    ensure_referral_partner_management_indexes,
)
from app.features.system_settings.models import LeadSource
from app.features.workflow_engine.models import ApplicationWorkflow, InsuranceCaseDetails
from app.security.password import hash_password
from app.utils.datetime import utc_now


async def customer_identity(db, mobile="9700060100"):
    user = User(mobile=mobile, role="customer", password_hash=hash_password("CustomerPass1!"))
    user.id = str((await db.users.insert_one(user.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    await CustomerService(db, None)._create_customer_from_profile(
        CompleteProfileRequest(full_name="Ordinary audit Customer"), user, converted_from_lead_id=None,
    )
    return user


async def test_ordinary_customer_creation_needs_no_partner_session_or_fences(client, mock_db, monkeypatch):
    product = await _seed_product_and_form(mock_db)
    user = await customer_identity(mock_db)
    headers = await _login(client, user.mobile, "CustomerPass1!")

    async def forbidden_session(*args, **kwargs):
        raise AssertionError("Ordinary Customer creation must not start a Partner session")

    monkeypatch.setattr(type(mock_db.client), "start_session", forbidden_session)
    response = await client.post("/api/v1/applications", headers=headers, json={
        "product_category": "loan", "product_id": product["product_id"],
    })
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["status"] == "draft"
    assert result["product_id"] == product["product_id"]
    assert (await mock_db.applications.find_one({"_id": ObjectId(result["id"])})).get("partner_attribution") is None
    assert await mock_db.partner_referral_claims.count_documents({}) == 0
    assert await mock_db.partner_customer_links.count_documents({}) == 0
    assert await mock_db.referral_leads.count_documents({}) == 0


async def test_existing_partner_resume_needs_no_new_fence_and_attributed_creation_is_bound(
    client, mock_db, owner_headers, private_store, monkeypatch,
):
    from app.core.exceptions import ValidationError

    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    record, payload = await manual_draft(client, headers, product)
    user = User.model_validate(await mock_db.users.find_one({"mobile": payload["mobile"]}))
    fences = await mock_db.partner_referral_claims.find({}).to_list(None)

    async def forbidden_session(*args, **kwargs):
        raise AssertionError("Read-only resume must not start a session")

    monkeypatch.setattr(type(mock_db.client), "start_session", forbidden_session)
    service = CustomerService(mock_db, None)
    resumed = await service.start_application(StartApplicationRequest(product_category="loan", product_id=product["product_id"]), user)
    assert resumed.require_id() == record["id"]
    assert await mock_db.partner_referral_claims.find({}).to_list(None) == fences
    form = await service.get_form_definition("loan", product["product_id"])
    with pytest.raises(ValidationError, match="authorized Partner transaction"):
        await service._create_application(user_id=user.require_id(), customer_id=None, lead_id=None,
            product_category="loan", product_id=product["product_id"], form_definition=form, actor=user,
            partner_attribution={"partner_id": record["partner_attribution"]["partner_id"]})
    assert await mock_db.applications.count_documents({}) == 1


async def test_partner_creation_still_requires_session(client, mock_db, owner_headers, private_store, monkeypatch):
    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    before = await mock_db.users.count_documents({})

    async def unavailable_session(*args, **kwargs):
        raise RuntimeError("Synthetic transaction topology unavailable")

    monkeypatch.setattr(type(mock_db.client), "start_session", unavailable_session)
    with pytest.raises(RuntimeError, match="topology unavailable"):
        await client.post("/api/v1/referral-partners/me/referrals", headers=headers, json={
            "request_key": str(uuid4()), "full_name": "No partial Customer", "mobile": "9700060199",
            "product_id": product["product_id"], "customer_consent": True,
        })
    assert await mock_db.users.count_documents({}) == before
    assert await mock_db.applications.count_documents({}) == 0
    assert await mock_db.partner_referral_claims.count_documents({}) == 0


async def test_customer_link_claim_requires_session_without_partial_application(
    client, mock_db, owner_headers, private_store, monkeypatch,
):
    _, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    link = await client.post("/api/v1/referral-partners/me/customer-links", headers=headers, json={"product_id": product["product_id"]})
    assert link.status_code == 200, link.text
    token = link.json()["data"]["path"].rsplit("/", 1)[-1]
    customer = await customer_identity(mock_db)
    customer_headers = await _login(client, customer.mobile, "CustomerPass1!")
    before = await mock_db.partner_customer_links.find_one({"_id": ObjectId(link.json()["data"]["id"])})

    async def unavailable_session(*args, **kwargs):
        raise RuntimeError("Synthetic claim transaction unavailable")

    monkeypatch.setattr(type(mock_db.client), "start_session", unavailable_session)
    with pytest.raises(RuntimeError, match="claim transaction unavailable"):
        await client.post(f"/api/v1/partner-links/{token}/claim", headers=customer_headers,
            json={"request_key": str(uuid4()), "customer_consent": True})
    assert await mock_db.applications.count_documents({}) == 0
    assert await mock_db.partner_referral_claims.count_documents({}) == 0
    assert await mock_db.partner_customer_links.find_one({"_id": before["_id"]}) == before


async def test_employee_assignment_precedes_partner_hold_and_ordinary_access_is_preserved(
    client, mock_db, owner_headers, master_data, private_store, monkeypatch,
):
    partner, partner_headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    held, _ = await manual_draft(client, partner_headers, product)
    first = await _create_employee(client, owner_headers, master_data, mobile="9700060201", email="audit-first@example.com")
    second = await _create_employee(client, owner_headers, master_data, mobile="9700060202", email="audit-second@example.com")
    first_headers = await _login(client, "9700060201", "InitialPass1!")
    second_headers = await _login(client, "9700060202", "InitialPass1!")
    await mock_db.applications.update_one({"_id": ObjectId(held["id"])}, {"$set": {"assigned_to": first["id"]}})
    path = f"/api/v1/applications/{held['id']}"
    assert (await client.get(path, headers=first_headers)).status_code == 403  # no view grant
    for employee in (first, second):
        await _grant_customer_permission(client, owner_headers, employee["id"], ["view"], role_name="Audit " + employee["id"])
    permission_collections = ("permissions", "roles", "role_permissions", "employee_roles", "temporary_access")
    before = {name: await mock_db[name].find({}).to_list(None) for name in permission_collections}
    assert (await client.get(path, headers=first_headers)).status_code == 404  # assigned but held
    assert (await client.get(path, headers=second_headers)).status_code == 403  # original assignment denial
    assert (await client.get(path, headers=owner_headers)).status_code == 200
    assert (await client.get(f"/api/v1/referral-partners/me/referrals/{held['id']}", headers=partner_headers)).status_code == 200
    listed = await client.get("/api/v1/applications", headers=first_headers)
    assert listed.status_code == 200 and listed.json()["data"] == []
    # Release metadata represents the existing final-review gate; full release
    # execution is covered by test_partner_referrals. Test downstream access here.
    await mock_db.applications.update_one({"_id": ObjectId(held["id"])}, {"$set": {"partner_attribution.released_at": utc_now(), "partner_attribution.state": "submitted_to_afs"}})
    assert (await client.get(path, headers=first_headers)).status_code == 200
    assert (await client.get(path, headers=second_headers)).status_code == 403
    assert (await client.get("/api/v1/applications", headers=first_headers)).json()["data"][0]["id"] == held["id"]
    original = await mock_db.applications.find_one({"_id": ObjectId(held["id"])})
    ordinary = Application(application_code="AFS-APP-ORDINARY-AUDIT", user_id=original["user_id"], customer_id=original["customer_id"],
        product_category="loan", product_id=product["product_id"], form_definition_id=original["form_definition_id"], assigned_to=first["id"])
    ordinary_id = str((await mock_db.applications.insert_one(ordinary.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    ordinary_path = f"/api/v1/applications/{ordinary_id}"
    assert (await client.get(ordinary_path, headers=first_headers)).status_code == 200
    assert (await client.get(ordinary_path, headers=second_headers)).status_code == 403
    search = await client.get("/api/v1/applications?search=AFS-APP-ORDINARY-AUDIT", headers=first_headers)
    assert search.status_code == 200, search.text
    assert [row["id"] for row in search.json()["data"]] == [ordinary_id]
    assert (await client.get("/api/v1/applications?search=AFS-APP-ORDINARY-AUDIT", headers=second_headers)).json()["data"] == []
    assert {name: await mock_db[name].find({}).to_list(None) for name in permission_collections} == before
    assert partner["id"] == held["partner_attribution"]["partner_id"]


async def insurance_fixture(client, db, owner_headers, private_store, monkeypatch):
    partner, _, _, loan_case = await ready_case(client, db, owner_headers, private_store, monkeypatch)
    product = await _seed_product_and_form(db, category="insurance", product_name="Audit insurance")
    source_id = str((await db.lead_sources.insert_one(LeadSource(name="Audit referral").model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    lead_id = await _seed_historical_referral(db, partner["id"], {**product, "source_id": source_id}, full_name="Policy Customer", mobile="9700060300")
    loan = await db.application_workflows.find_one({"_id": ObjectId(loan_case)})
    customer_application = await db.applications.find_one({"_id": ObjectId(loan["application_id"])})
    application = Application(application_code="AFS-APP-INSURANCE-AUDIT", user_id=customer_application["user_id"],
        customer_id=loan["customer_id"], lead_id=lead_id, product_category="insurance", product_id=product["product_id"], form_definition_id=str(ObjectId()), status="submitted")
    application.id = str((await db.applications.insert_one(application.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    case = ApplicationWorkflow(case_code="AFS-INS-AUDIT", case_type="insurance", application_id=application.id,
        customer_id=loan["customer_id"], product_id=product["product_id"], product_category="insurance", current_status="payment",
        insurance_details=InsuranceCaseDetails(premium_amount=25000, amount_paid=25000, policy_issue_date=utc_now()))
    case.id = str((await db.application_workflows.insert_one(case.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    result = await client.post("/api/v1/commission-rules", headers=owner_headers, json={
        "label": "Existing insurance contract", "product_category": "insurance", "calculation_type": "percentage",
        "rate_or_amount": 4, "trigger_event": "insurance_policy_issued",
    })
    assert result.status_code == 200, result.text
    return case, loan_case


async def test_scheduled_insurance_issuance_idempotency_and_loan_isolation(client, mock_db, owner_headers, private_store, monkeypatch):
    from app.worker.tasks import referral_partner
    from app.worker.worker_settings import WorkerSettings

    await ensure_referral_partner_management_indexes(mock_db)
    case, loan_case = await insurance_fixture(client, mock_db, owner_headers, private_store, monkeypatch)
    monkeypatch.setattr(referral_partner, "get_database", lambda: mock_db)
    jobs = [job for job in WorkerSettings.cron_jobs if job.coroutine.__name__ == "check_insurance_commission_triggers"]
    assert len(jobs) == 1
    job = jobs[0].coroutine
    await job({})
    assert await mock_db.commission_entries.count_documents({}) == 0  # policy still in Payment
    issued = await client.post(f"/api/v1/insurance-cases/{case.id}/move-to-policy-issued", headers=owner_headers)
    assert issued.status_code == 200, issued.text
    await job({})  # actual scheduled entry point, after actual issuance API
    insurance_entry = await mock_db.commission_entries.find_one({"case_id": case.id})
    assert insurance_entry["commission_amount"] == 1000 and insurance_entry["case_type"] == "insurance"
    # Even with an active contract, an issued policy without a referral is ineligible.
    original_application = await mock_db.applications.find_one({"_id": ObjectId(case.application_id)})
    unreferenced = Application.model_validate(original_application).model_copy(update={"id": None, "lead_id": None, "application_code": "AFS-APP-NO-REFERRAL"})
    unreferenced_id = str((await mock_db.applications.insert_one(unreferenced.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    unrelated = case.model_copy(update={"id": None, "application_id": unreferenced_id, "case_code": "AFS-INS-NO-REFERRAL", "current_status": "policy_issued"})
    await mock_db.application_workflows.insert_one(unrelated.model_dump(by_alias=True, exclude={"id"}))
    await job({})
    assert await mock_db.commission_entries.count_documents({}) == 1
    # A second referred policy without an active matching rule is also ineligible.
    await mock_db.commission_rules.update_many({"product_category": "insurance"}, {"$set": {"status": "inactive"}})
    ineligible = case.model_copy(update={"id": None, "case_code": "AFS-INS-NO-RULE", "current_status": "policy_issued"})
    await mock_db.application_workflows.insert_one(ineligible.model_dump(by_alias=True, exclude={"id"}))
    assert (await rule(client, owner_headers))[0].status_code == 200
    confirmed = await disburse(client, owner_headers, loan_case)
    assert confirmed.status_code == 200, confirmed.text
    loan_before = await mock_db.commission_entries.find_one({"case_id": loan_case})
    assert loan_before["portal_ledger"] is True and loan_before["earned_minor"] == 1000000
    await job({})
    await job({})
    assert await mock_db.commission_entries.count_documents({}) == 2
    assert await mock_db.commission_entries.find_one({"case_id": case.id}) == insurance_entry
    assert await mock_db.commission_entries.find_one({"case_id": loan_case}) == loan_before


async def test_real_insurance_workers_share_unique_case_ledger(partner_replica_db, client, mock_db, owner_headers, private_store, monkeypatch):
    from app.config.database import get_database
    from app.worker.tasks import referral_partner

    db = partner_replica_db
    await ensure_referral_partner_management_indexes(db)
    for name in await mock_db.list_collection_names():
        rows = await mock_db[name].find({}).to_list(None)
        if rows:
            await db[name].insert_many(rows)
    client._transport.app.dependency_overrides[get_database] = lambda: db
    case, _ = await insurance_fixture(client, db, owner_headers, private_store, monkeypatch)
    issued = await client.post(f"/api/v1/insurance-cases/{case.id}/move-to-policy-issued", headers=owner_headers)
    assert issued.status_code == 200, issued.text
    monkeypatch.setattr(referral_partner, "get_database", lambda: db)
    await asyncio.gather(*(referral_partner.check_insurance_commission_triggers({}) for _ in range(3)))
    await referral_partner.check_insurance_commission_triggers({})
    assert await db.commission_entries.count_documents({"case_id": case.id}) == 1
    assert (await db.commission_entries.find_one({"case_id": case.id}))["commission_amount"] == 1000


async def test_confirmed_payment_floor_stays_protected(client, mock_db, owner_headers, private_store, monkeypatch):
    _, _, _, case_id = await ready_case(client, mock_db, owner_headers, private_store, monkeypatch)
    assert (await rule(client, owner_headers))[0].status_code == 200
    assert (await disburse(client, owner_headers, case_id)).status_code == 200
    entry = await mock_db.commission_entries.find_one({"case_id": case_id})
    path = f"/api/v1/referral-partners/portal/ledger/{entry['_id']}"
    approved = await client.post(path + "/action", headers=owner_headers, json={
        "request_key": str(uuid4()), "version": entry["version"], "action": "approve", "reason": "Synthetic payment approval",
    })
    assert approved.status_code == 200, approved.text
    paid = await client.post(path + "/payments", headers=owner_headers, json={
        "request_key": str(uuid4()), "version": approved.json()["data"]["version"], "amount": "5000",
        "payment_date": utc_now().isoformat(), "method": "bank_transfer", "reference": "AUDIT-CONFIRMED-PAYMENT", "confirmed": True,
    })
    assert paid.status_code == 200, paid.text
    before = await mock_db.commission_entries.find_one({"_id": entry["_id"]})
    reversal = await client.post(path + "/action", headers=owner_headers, json={
        "request_key": str(uuid4()), "version": before["version"], "action": "adjust", "amount": "-6000",
        "posting_id": before["postings"][0]["posting_id"], "correction_reference": "AUDIT-REVERSAL", "reason": "Must not fabricate recovery",
    })
    assert reversal.status_code == 422, reversal.text
    assert "cannot reverse confirmed payments" in reversal.json()["error"]["message"]
    assert await mock_db.commission_entries.find_one({"_id": entry["_id"]}) == before
