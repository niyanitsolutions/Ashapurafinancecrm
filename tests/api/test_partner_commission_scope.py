"""Commission boundaries on an owned, disposable real MongoDB replica set."""
from datetime import timedelta
from uuid import uuid4

import pytest
import test_partner_shared_workflow as shared
from app.features.auth.repository import UserRepository
from app.features.customer.indexes import ensure_customer_indexes
from app.features.customer.models import Application
from app.features.referral_partner_management.finance import PartnerFinance
from app.features.referral_partner_management.indexes import (
    ensure_referral_partner_management_indexes,
)
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.features.workflow_engine.indexes import ensure_workflow_engine_indexes
from app.features.workflow_engine.models import ApplicationWorkflow
from app.utils.datetime import utc_now
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_partner_finance import disburse, rule
from test_partner_kyc import private_store as store_fixture
from test_partner_link_management import customer
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_referral_partner_management import _create_and_approve_partner
from test_workflow import _seed_workflow_definitions

private_store = store_fixture
partner_replica_db = shared.partner_replica_db


@pytest.fixture
async def mock_db(partner_replica_db):
    await ensure_customer_indexes(partner_replica_db)
    await ensure_referral_partner_management_indexes(partner_replica_db)
    await ensure_workflow_engine_indexes(partner_replica_db)
    return partner_replica_db


async def setup(client, db, owner, store, monkeypatch, partner_number=1, business=False, link=False):
    partner, headers, product = await setup_referral(client, db, owner, store, monkeypatch)
    if partner_number != 1:
        partner, headers = await _create_and_approve_partner(client, db, owner, mobile=f"97000990{partner_number:02}")
    await db.referral_partners.update_one({"_id": ObjectId(partner["id"])}, {"$set": {"full_name": f"P{partner_number}"}})
    if business:
        product = await _seed_product_and_form(db)
    await db.loan_products.update_one({"_id": ObjectId(product["product_id"])}, {"$set": {"name": "Business Loan" if business else "Personal Loan"}})
    await db.workflow_definitions.delete_many({})
    await _seed_workflow_definitions(db)
    if link:
        settings = (await client.get(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner)).json()["data"]
        assert (await client.put(f"/api/v1/referral-partners/portal/settings/{partner['id']}", headers=owner, json={"version": settings["version"], "submission_mode": "direct_to_afs"})).status_code == 200
        generated = (await client.post("/api/v1/referral-partners/me/customer-links", headers=headers, json={"product_id": product["product_id"]})).json()["data"]
        _, auth = await customer(client, db, 1)
        token = generated["path"].split("/")[-1]
        claimed = await client.post(f"/api/v1/partner-links/{token}/claim", headers=auth, json={"request_key": str(uuid4()), "customer_consent": True})
        aid = claimed.json()["data"]["application_id"]
        assert (await client.patch(f"/api/v1/applications/{aid}", headers=auth, json={"form_data": {"loan_amount": 100000}})).status_code == 200
        await upload_pan(client, headers, product, aid)
        submitted = await client.post(f"/api/v1/applications/{aid}/submit", headers=auth, json={"referral_consent": True})
        assert submitted.status_code == 200, submitted.text
    else:
        app, _ = await manual_draft(client, headers, product)
        aid = app["id"]
        await upload_pan(client, headers, product, aid)
        detail = (await client.get(f"/api/v1/referral-partners/me/referrals/{aid}", headers=headers)).json()["data"]
        reviewed = (await client.post(f"/api/v1/referral-partners/me/referrals/{aid}/action", headers=headers, json={"version": detail["version"], "action": "review"})).json()["data"]
        released = await client.post(f"/api/v1/referral-partners/me/referrals/{aid}/action", headers=headers, json={"version": reviewed["version"], "action": "submit_to_afs"})
        assert released.status_code == 200, released.text
    case = await db.application_workflows.find_one({"application_id": aid})
    await db.application_workflows.update_one({"_id": case["_id"]}, {"$set": {"current_status": "send_for_disbursement", "moved_to_loan_management_at": utc_now(), "loan_details.offered_amount": 500000}})
    return partner, headers, product, str(case["_id"]), aid


@pytest.mark.parametrize("source", ["walk_in", "manual", "customer_portal", "meta_ads", "self_assisted", "website", "other"])
async def test_direct_sources_never_lookup_rules_or_earn(client, mock_db, owner_headers, private_store, monkeypatch, source):
    partner, _, product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    assert (await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"]))[0].status_code == 200
    await mock_db.applications.update_one({"_id": ObjectId(aid)}, {"$unset": {"partner_attribution": ""}, "$set": {"submission_source": source, "source_label": "Partner Referral"}})
    async def forbidden(*args):
        pytest.fail("Direct acquisition must not search Partner rules")
    monkeypatch.setattr(PartnerFinance, "matching_rule", forbidden)
    response = await disburse(client, owner_headers, cid, amount=400000)
    assert response.status_code == 200, response.text
    assert await mock_db.commission_entries.count_documents({}) == 0
    assert (await mock_db.application_workflows.find_one({"_id": ObjectId(cid)}))["current_status"] == "disbursed"


@pytest.mark.parametrize("damage", ["invalid_id", "missing_partner", "other_partner", "forged_referral", "no_consent", "no_provenance", "unknown_origin"])
async def test_invalid_attribution_is_not_earned_and_does_not_break_disbursement(client, mock_db, owner_headers, private_store, monkeypatch, damage):
    _, _, product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    assert (await rule(client, owner_headers, product_id=product["product_id"]))[0].status_code == 200
    field, value = "partner_attribution.partner_id", "invalid"
    if damage == "missing_partner": value = str(ObjectId())
    if damage == "other_partner":
        other = ObjectId()
        await mock_db.referral_partners.insert_one({"_id": other, "full_name": "Other genuine Partner", "is_deleted": False})
        value = str(other)
    if damage == "forged_referral": field, value = "partner_attribution.referral_id", str(uuid4())
    if damage == "no_consent": field, value = "partner_attribution.customer_authorized", False
    if damage == "unknown_origin": field, value = "partner_attribution.origin", "website"
    if damage == "no_provenance":
        await mock_db.audit_logs.delete_many({"event_type": "partner_referral_created", "metadata.application_id": aid})
    else:
        await mock_db.applications.update_one({"_id": ObjectId(aid)}, {"$set": {field: value}})
    async def forbidden(*args):
        pytest.fail("Untrusted attribution must not search Partner rules")
    monkeypatch.setattr(PartnerFinance, "matching_rule", forbidden)
    response = await disburse(client, owner_headers, cid)
    assert response.status_code == 200, response.text
    assert await mock_db.commission_entries.count_documents({}) == 0
    assert (await mock_db.partner_exceptions.find_one({"case_id": cid}))["reason"] == "invalid_referral_attribution"


@pytest.mark.parametrize("partner_number,business,rate", [(1, False, "1"), (1, True, "2"), (2, False, "1.5"), (2, True, "2.5"), (3, False, "3")])
async def test_exact_partner_product_and_override(client, mock_db, owner_headers, private_store, monkeypatch, partner_number, business, rate):
    partner, headers, product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch, partner_number, business)
    assert (await rule(client, owner_headers, rate_or_amount="9"))[0].status_code == 200
    assert (await rule(client, owner_headers, partner_id=partner["id"], rate_or_amount="8"))[0].status_code == 200
    other_product = await _seed_product_and_form(mock_db)
    assert (await rule(client, owner_headers, partner_id=partner["id"], product_id=other_product["product_id"], rate_or_amount="7"))[0].status_code == 200
    other_partner = ObjectId()
    await mock_db.referral_partners.insert_one({"_id": other_partner, "full_name": "Different Partner", "is_deleted": False})
    assert (await rule(client, owner_headers, partner_id=str(other_partner), product_id=product["product_id"], rate_or_amount="6"))[0].status_code == 200
    selected, _ = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"], rate_or_amount=rate)
    assert selected.status_code == 200
    assert (await disburse(client, owner_headers, cid, amount=400000)).status_code == 200
    entry = await mock_db.commission_entries.find_one({"case_id": cid})
    assert entry["partner_id"] == partner["id"]
    assert entry["earned_minor"] == int(float(rate) * 400000)
    assert entry["postings"][0]["rule_id"] == selected.json()["data"]["id"]
    own = (await client.get("/api/v1/referral-partners/me/ledger", headers=headers)).json()
    assert len(own["data"]) == 1 and own["data"][0]["partner_name"] == f"P{partner_number}"
    assert own["data"][0]["product_name"] == ("Business Loan" if business else "Personal Loan")
    assert own["data"][0]["customer_name"] == "Synthetic Customer"
    assert own["data"][0]["application_id"] == aid


@pytest.mark.parametrize("basis,expected", [("approved_amount", 500000), ("disbursed_amount", 400000)])
@pytest.mark.parametrize("link", [False, True])
async def test_amount_basis_snapshots_and_once_only_retries(client, mock_db, owner_headers, private_store, monkeypatch, basis, expected, link):
    partner, _, product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch, link=link)
    published, _ = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"], rate_or_amount="1", amount_basis=basis)
    assert published.status_code == 200
    assert (await disburse(client, owner_headers, cid, amount=400000)).status_code == 200
    entry = await mock_db.commission_entries.find_one({"case_id": cid})
    assert entry["earned_minor"] == expected
    first = entry["postings"][0].copy()
    assert first["calculation_amount_minor"] == (50000000 if basis == "approved_amount" else 40000000)
    assert first["amount_basis"] == basis and first["application_id"] == aid
    assert (await disburse(client, owner_headers, cid, amount=400000)).status_code == 200
    case = ApplicationWorkflow.model_validate(await mock_db.application_workflows.find_one({"_id": ObjectId(cid)}))
    app = Application.model_validate(await mock_db.applications.find_one({"_id": ObjectId(aid)}))
    async with await mock_db.client.start_session() as session, session.start_transaction():
        await PartnerFinance(PartnerSessionDB(mock_db, session)).post_disbursement(case, app, case.loan_details.partner_disbursements[0], (await UserRepository(mock_db).find_by_id((await mock_db.referral_partners.find_one({"_id": ObjectId(partner["id"])}))["user_id"])))
    from app.features.referral_partner_management.service import (
        ReferralPartnerManagementService,
    )
    assert await ReferralPartnerManagementService(mock_db).create_commission_entry_if_applicable(case) is None
    after_retry = await mock_db.commission_entries.find_one({"_id": entry["_id"]})
    assert len(after_retry["postings"]) == 1 and after_retry["earned_minor"] == expected
    tranche = await client.post(f"/api/v1/referral-partners/portal/cases/{cid}/disbursement-tranches", headers=owner_headers, json={"request_key": str(uuid4()), "amount": "100000", "reference": "SECOND-TRANCHE"})
    assert tranche.status_code == 200, tranche.text
    after = await mock_db.commission_entries.find_one({"_id": entry["_id"]})
    assert after["postings"][0] == first
    assert after["earned_minor"] == 500000
    assert await mock_db.applications.count_documents({}) == 1
    assert await mock_db.commission_entries.count_documents({}) == 1
    replaced, _ = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"], rate_or_amount="4", amount_basis=basis, effective_from=(utc_now() + timedelta(days=1)).isoformat(), supersedes_id=published.json()["data"]["id"])
    assert replaced.status_code == 200, replaced.text
    assert await mock_db.commission_entries.find_one({"_id": entry["_id"]}) == after


@pytest.mark.parametrize("invalid", ["inactive", "future", "expired", "approved_missing"])
async def test_unusable_rules_are_owner_exceptions_not_zero_commissions(client, mock_db, owner_headers, private_store, monkeypatch, invalid):
    partner, _, product, cid, _ = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    options = {"status": "inactive"} if invalid == "inactive" else {"effective_from": (utc_now() + timedelta(days=1)).isoformat()} if invalid == "future" else {"effective_from": (utc_now() - timedelta(days=3)).isoformat(), "effective_until": (utc_now() - timedelta(days=1)).isoformat()} if invalid == "expired" else {"amount_basis": "approved_amount"}
    assert (await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"], **options))[0].status_code == 200
    if invalid == "approved_missing":
        await mock_db.application_workflows.update_one({"_id": ObjectId(cid)}, {"$set": {"loan_details.offered_amount": None}})
    result = await disburse(client, owner_headers, cid)
    assert result.status_code == 200, result.text
    assert await mock_db.commission_entries.count_documents({}) == 0
    exception = await mock_db.partner_exceptions.find_one({"case_id": cid})
    assert exception["status"] == "open"
    assert exception["reason"] == ("approved_amount_unavailable" if invalid == "approved_missing" else "missing_or_conflicting_rule")


@pytest.mark.parametrize("stage", ["draft", "submitted", "approved"])
async def test_no_earnings_before_disbursement(client, mock_db, owner_headers, private_store, monkeypatch, stage):
    _, _, _, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    case = ApplicationWorkflow.model_validate(await mock_db.application_workflows.find_one({"_id": ObjectId(cid)})).model_copy(update={"current_status": stage})
    app = Application.model_validate(await mock_db.applications.find_one({"_id": ObjectId(aid)}))
    if stage == "draft": app = app.model_copy(update={"status": "draft"})
    async def forbidden(*args): pytest.fail("An ineligible stage must not look up a rule")
    monkeypatch.setattr(PartnerFinance, "matching_rule", forbidden)
    async with await mock_db.client.start_session() as session, session.start_transaction():
        await PartnerFinance(PartnerSessionDB(mock_db, session)).post_disbursement(case, app, {}, None)
    assert await mock_db.commission_entries.count_documents({}) == 0


async def test_partner_isolation_and_direct_history_filtering(client, mock_db, owner_headers, private_store, monkeypatch):
    import copy

    _partner, headers, product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    other, other_headers = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700099088")
    assert (await rule(client, owner_headers, product_id=product["product_id"]))[0].status_code == 200
    assert (await disburse(client, owner_headers, cid)).status_code == 200
    genuine = await mock_db.commission_entries.find_one({"case_id": cid})
    direct_app = copy.deepcopy(await mock_db.applications.find_one({"_id": ObjectId(aid)}))
    direct_app.update(_id=ObjectId(), creation_key="dummy-direct-" + str(uuid4()), application_code="DUMMY-DIRECT-APP", partner_attribution=None, submission_source="meta_ads")
    await mock_db.applications.insert_one(direct_app)
    direct_case = copy.deepcopy(await mock_db.application_workflows.find_one({"_id": ObjectId(cid)}))
    direct_case.update(_id=ObjectId(), case_code="DUMMY-DIRECT-CASE", application_id=str(direct_app["_id"]))
    await mock_db.application_workflows.insert_one(direct_case)
    false_history = copy.deepcopy(genuine)
    false_history.update(_id=ObjectId(), case_id=str(direct_case["_id"]))
    false_history["postings"][0]["application_id"] = str(direct_app["_id"])
    await mock_db.commission_entries.insert_one(false_history)
    own = await client.get(f"/api/v1/referral-partners/me/ledger?partner_id={other['id']}", headers=headers)
    assert own.json()["meta"]["pagination"]["total"] == 1
    assert [row["id"] for row in own.json()["data"]] == [str(genuine["_id"])]
    assert (await client.get("/api/v1/referral-partners/me/ledger", headers=other_headers)).json()["data"] == []
    assert (await client.get(f"/api/v1/referral-partners/me/ledger/{genuine['_id']}/statement", headers=other_headers)).status_code == 404
    assert (await client.get(f"/api/v1/referral-partners/me/ledger/{false_history['_id']}/statement", headers=headers)).status_code == 404
    legacy_api = await client.get("/api/v1/referral-partners/me/commission-entries", headers=headers)
    assert [row["id"] for row in legacy_api.json()["data"]] == [str(genuine["_id"])]
    metrics=(await client.get("/api/v1/referral-partners/me/metrics",headers=headers)).json()["data"]
    assert metrics["earned_minor"]==genuine["earned_minor"] and metrics["eligible_disbursed_minor"]==50000000
    assert metrics["disbursed_loans"]==1
    assert await mock_db.commission_entries.find_one({"_id": false_history["_id"]}) == false_history


async def test_old_rule_defaults_and_missing_product_display(client, mock_db, owner_headers, private_store, monkeypatch):
    import hashlib
    import json

    from app.features.referral_partner_management.finance import FinancialRule

    partner, headers, product, cid, _ = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    response, body = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"])
    rid = ObjectId(response.json()["data"]["id"])
    fingerprint = hashlib.sha256(json.dumps(FinancialRule(**body).model_dump(mode="json", exclude={"request_key", "amount_basis"}), sort_keys=True).encode()).hexdigest()
    await mock_db.commission_rules.update_one({"_id": rid}, {"$unset": {"amount_basis": ""}, "$set": {"request_fingerprint": fingerprint}})
    prior = await mock_db.commission_rules.find_one({"_id": rid})
    repeated = await client.post("/api/v1/referral-partners/portal/financial-rules", headers=owner_headers, json=body)
    assert repeated.status_code == 200 and repeated.json()["data"]["id"] == str(rid)
    assert await mock_db.commission_rules.find_one({"_id": rid}) == prior
    assert (await disburse(client, owner_headers, cid, amount=400000)).status_code == 200
    entry = await mock_db.commission_entries.find_one({"case_id": cid})
    assert entry["earned_minor"] == 800000 and entry["postings"][0]["amount_basis"] == "disbursed_amount"
    await mock_db.loan_products.delete_one({"_id": ObjectId(product["product_id"])})
    rows = (await client.get("/api/v1/referral-partners/me/ledger", headers=headers)).json()["data"]
    assert rows[0]["product_name"] == "Unavailable product"
    rules = (await client.get("/api/v1/referral-partners/portal/financial-rules", headers=owner_headers)).json()["data"]
    assert rules[0]["product_name"] == "Unavailable product" and rules[0]["product_id"] == product["product_id"]
    assert await mock_db.commission_entries.find_one({"_id": entry["_id"]}) == entry


async def test_multiple_products_for_one_customer_remain_independent(client, mock_db, owner_headers, private_store, monkeypatch):
    partner, headers, _product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    assert (await rule(client, owner_headers, rate_or_amount="1"))[0].status_code == 200
    second_product = await _seed_product_and_form(mock_db)
    assert (await rule(client, owner_headers, partner_id=partner["id"], product_id=second_product["product_id"], rate_or_amount="2"))[0].status_code == 200
    app, _ = await manual_draft(client, headers, second_product)
    await upload_pan(client, headers, second_product, app["id"])
    detail = (await client.get(f"/api/v1/referral-partners/me/referrals/{app['id']}", headers=headers)).json()["data"]
    reviewed = (await client.post(f"/api/v1/referral-partners/me/referrals/{app['id']}/action", headers=headers, json={"version": detail["version"], "action": "review"})).json()["data"]
    assert (await client.post(f"/api/v1/referral-partners/me/referrals/{app['id']}/action", headers=headers, json={"version": reviewed["version"], "action": "submit_to_afs"})).status_code == 200
    second_case = await mock_db.application_workflows.find_one({"application_id": app["id"]})
    await mock_db.application_workflows.update_one({"_id": second_case["_id"]}, {"$set": {"current_status": "send_for_disbursement", "moved_to_loan_management_at": utc_now()}})
    for case_id in (cid, str(second_case["_id"])):
        response = await disburse(client, owner_headers, case_id, amount=400000, reference="CASE-" + case_id)
        assert response.status_code == 200, response.text
    entries = await mock_db.commission_entries.find({}).to_list(None)
    assert len(entries) == 2 and {row["earned_minor"] for row in entries} == {400000, 800000}
    applications = await mock_db.applications.find({"_id": {"$in": [ObjectId(aid), ObjectId(app["id"])]}}).to_list(None)
    assert len({row["customer_id"] for row in applications}) == 1


async def test_owner_correction_preserves_paid_partner_history(client, mock_db, owner_headers, private_store, monkeypatch):
    partner, headers, product, cid, aid = await setup(client, mock_db, owner_headers, private_store, monkeypatch)
    other, other_headers = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700099099")
    assert (await rule(client, owner_headers, product_id=product["product_id"], rate_or_amount="1"))[0].status_code == 200
    assert (await disburse(client, owner_headers, cid, amount=400000)).status_code == 200
    row = await mock_db.commission_entries.find_one({"case_id": cid})
    path = f"/api/v1/referral-partners/portal/ledger/{row['_id']}"
    approved = await client.post(path + "/action", headers=owner_headers, json={"request_key": str(uuid4()), "version": row["version"], "action": "approve", "reason": "Dummy payment authorization"})
    assert approved.status_code == 200
    paid = await client.post(path + "/payments", headers=owner_headers, json={"request_key": str(uuid4()), "version": approved.json()["data"]["version"], "amount": "4000", "payment_date": utc_now().isoformat(), "method": "bank_transfer", "reference": "DUMMY-PAID-HISTORY", "confirmed": True})
    assert paid.status_code == 200
    before = await mock_db.commission_entries.find_one({"_id": row["_id"]})
    application = await mock_db.applications.find_one({"_id": ObjectId(aid)})
    correction = await client.post(f"/api/v1/referral-partners/portal/referrals/{aid}/attribution-correction", headers=owner_headers, json={"version": application["version"], "partner_id": other["id"], "reason": "Explicitly authorized dummy correction", "customer_authorization_confirmed": True, "preserve_existing_financial_history": True})
    assert correction.status_code == 200, correction.text
    assert (await client.get("/api/v1/referral-partners/me/ledger", headers=headers)).json()["data"][0]["partner_id"] == partner["id"]
    assert (await client.get("/api/v1/referral-partners/me/ledger", headers=other_headers)).json()["data"] == []
    tranche = await client.post(f"/api/v1/referral-partners/portal/cases/{cid}/disbursement-tranches", headers=owner_headers, json={"request_key": str(uuid4()), "amount": "100000", "reference": "AFTER-CORRECTION"})
    assert tranche.status_code == 200, tranche.text
    assert await mock_db.commission_entries.find_one({"_id": row["_id"]}) == before
    assert (await mock_db.partner_exceptions.find_one({"case_id": cid}))["reason"] == "existing_ledger_partner_mismatch"
