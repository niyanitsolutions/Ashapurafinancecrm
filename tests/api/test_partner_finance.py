"""Confirmed disbursement, immutable earnings and partial payout integration."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from bson import ObjectId
from test_partner_account_creation_mongo import partner_replica_db  # noqa: F401
from test_partner_kyc import private_store  # noqa: F401
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_workflow import _seed_workflow_definitions

from app.utils.datetime import utc_now


async def rule(client, owner_headers, **updates):
    body = {"request_key": str(uuid4()), "label": "Synthetic 2 percent", "rate_or_amount": "2", "effective_from": (utc_now() - timedelta(days=1)).isoformat(), "terms": "Eligible actual disbursements only", **updates}
    response = await client.post("/api/v1/referral-partners/portal/financial-rules", headers=owner_headers, json=body)
    return response, body


async def ready_case(client, mock_db, owner_headers, private_store, monkeypatch):
    partner, headers, product = await setup_referral(client, mock_db, owner_headers, private_store, monkeypatch)
    await mock_db.workflow_definitions.delete_many({})
    await _seed_workflow_definitions(mock_db)
    app, _ = await manual_draft(client, headers, product)
    await upload_pan(client, headers, product, app["id"])
    detail = (await client.get(f"/api/v1/referral-partners/me/referrals/{app['id']}", headers=headers)).json()["data"]
    reviewed = (await client.post(f"/api/v1/referral-partners/me/referrals/{app['id']}/action", headers=headers, json={"version": detail["version"], "action": "review"})).json()["data"]
    released = await client.post(f"/api/v1/referral-partners/me/referrals/{app['id']}/action", headers=headers, json={"version": reviewed["version"], "action": "submit_to_afs"})
    assert released.status_code == 200, released.text
    # Exercise rule loss after intake (existing cases must remain processable).
    await mock_db.commission_rules.delete_many({"label": "Referral test intake contract"})
    case = await mock_db.application_workflows.find_one({"application_id": app["id"]})
    # Staff processing is separately regression-tested; start the financial test
    # at its final authorized stage, never infer a confirmed financial event.
    await mock_db.application_workflows.update_one({"_id": case["_id"]}, {"$set": {"current_status": "send_for_disbursement", "moved_to_loan_management_at": utc_now()}})
    return partner, headers, product, str(case["_id"])


async def disburse(client, owner_headers, case_id, amount=500000, reference="SYNTHETIC-DISB-1"):
    return await client.post(f"/api/v1/loan-cases/{case_id}/disburse", headers=owner_headers, json={"disbursed_amount": amount, "disbursed_reference": reference})


async def test_actual_disbursement_override_partial_payment_and_retry(client, mock_db, owner_headers, employee_headers, private_store, monkeypatch):
    partner, headers, product, case_id = await ready_case(client, mock_db, owner_headers, private_store, monkeypatch)
    default, _ = await rule(client, owner_headers, product_id=product["product_id"])
    assert default.status_code == 200, default.text
    override, _ = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"], rate_or_amount="3")
    assert override.status_code == 200, override.text
    assert await mock_db.commission_entries.count_documents({}) == 0
    response = await disburse(client, owner_headers, case_id)
    assert response.status_code == 200, response.text
    entry = await mock_db.commission_entries.find_one({"case_id": case_id})
    assert entry["earned_minor"] == 1500000  # 500000 INR * 3 percent
    first_posting = entry["postings"][0].copy()
    assert first_posting["eligible_amount_minor"] == 50000000
    assert first_posting["rule_id"] == override.json()["data"]["id"]
    retry = await disburse(client, owner_headers, case_id)
    assert retry.status_code == 200, retry.text
    assert len((await mock_db.commission_entries.find_one({"_id": entry["_id"]}))["postings"]) == 1
    tranche_body = {"request_key": str(uuid4()), "amount": "100000", "reference": "SYNTHETIC-TRANCHE-2"}
    tranche = await client.post(f"/api/v1/referral-partners/portal/cases/{case_id}/disbursement-tranches", headers=owner_headers, json=tranche_body)
    assert tranche.status_code == 200, tranche.text
    assert (await client.post(f"/api/v1/referral-partners/portal/cases/{case_id}/disbursement-tranches", headers=owner_headers, json=tranche_body)).status_code == 200
    entry = await mock_db.commission_entries.find_one({"_id": entry["_id"]})
    assert entry["earned_minor"] == 1800000
    assert len(entry["postings"]) == 2 and entry["postings"][0] == first_posting
    base = f"/api/v1/referral-partners/portal/ledger/{entry['_id']}"
    approved = await client.post(base + "/action", headers=owner_headers, json={"request_key": str(uuid4()), "version": entry["version"], "action": "approve", "reason": "Verified synthetic disbursement"})
    assert approved.status_code == 200, approved.text
    payment = {"request_key": str(uuid4()), "version": approved.json()["data"]["version"], "amount": "10000", "payment_date": utc_now().isoformat(), "method": "bank_transfer", "reference": "SYNTHETIC-PAY-1", "confirmed": True, "remarks": "Owner confidential remark"}
    paid = await client.post(base + "/payments", headers=owner_headers, json=payment)
    assert paid.status_code == 200, paid.text
    assert paid.json()["data"]["paid_minor"] == 1000000
    assert (await client.post(base + "/payments", headers=owner_headers, json=payment)).status_code == 200
    excessive = await client.post(base + "/payments", headers=owner_headers, json={**payment, "request_key": str(uuid4()), "version": paid.json()["data"]["version"], "amount": "8000.01", "reference": "SYNTHETIC-PAY-2"})
    assert excessive.status_code == 422, excessive.text
    own = await client.get("/api/v1/referral-partners/me/ledger", headers=headers)
    assert own.status_code == 200 and "Owner confidential remark" not in own.text
    metrics = await client.get("/api/v1/referral-partners/me/metrics", headers=headers)
    assert metrics.status_code == 200, metrics.text
    assert metrics.json()["data"]["total_referrals"] == 1
    assert metrics.json()["data"]["disbursed_loans"] == 1
    assert metrics.json()["data"]["eligible_disbursed_minor"] == 60000000
    assert metrics.json()["data"]["earned_minor"] == 1800000
    assert metrics.json()["data"]["paid_minor"] == 1000000
    report = await client.get("/api/v1/referral-partners/portal/report?origin=manual&case_status=disbursed", headers=owner_headers)
    assert report.status_code == 200, report.text
    assert report.json()["data"][0]["eligible_disbursed_minor"] == 60000000
    payable_report = await client.get("/api/v1/referral-partners/portal/report?commission_status=payable", headers=owner_headers)
    assert payable_report.status_code == 200, payable_report.text
    assert payable_report.json()["meta"]["pagination"]["total"] == 1
    fully_paid = await client.get("/api/v1/referral-partners/portal/report?commission_status=paid", headers=owner_headers)
    assert fully_paid.status_code == 200 and fully_paid.json()["meta"]["pagination"]["total"] == 0
    for group_by in ("partner", "product"):
        grouped = await client.get(f"/api/v1/referral-partners/portal/referral-groups?group_by={group_by}", headers=owner_headers)
        assert grouped.status_code == 200, grouped.text
        assert grouped.json()["data"][0]["referrals"] == 1
        assert grouped.json()["data"][0]["eligible_disbursed_minor"] == 60000000
    assert (await client.get("/api/v1/referral-partners/portal/report?export=true", headers=owner_headers)).status_code == 200
    assert (await client.get("/api/v1/referral-partners/portal/metrics", headers=employee_headers)).status_code == 403
    assert (await client.post(base + "/action", headers=employee_headers, json={"request_key": str(uuid4()), "version": 1, "action": "approve", "reason": "Not authorized"})).status_code == 403
    legacy = await client.post(f"/api/v1/commission-entries/{entry['_id']}/settle", headers=owner_headers, json={"payment_reference": "BYPASS"})
    assert legacy.status_code == 422
    immutable_rule = await client.patch(f"/api/v1/commission-rules/{override.json()['data']['id']}", headers=owner_headers, json={"rate_or_amount": 99})
    assert immutable_rule.status_code == 422, immutable_rule.text


async def test_missing_rule_exception_resolution_and_rule_conflict(client, mock_db, owner_headers, private_store, monkeypatch):
    _, _, product, case_id = await ready_case(client, mock_db, owner_headers, private_store, monkeypatch)
    response = await disburse(client, owner_headers, case_id)
    assert response.status_code == 200, response.text
    assert await mock_db.commission_entries.count_documents({}) == 0
    exception = await mock_db.partner_exceptions.find_one({"case_id": case_id})
    assert exception["status"] == "open"
    published, body = await rule(client, owner_headers, product_id=product["product_id"])
    assert published.status_code == 200, published.text
    retried = await client.post("/api/v1/referral-partners/portal/financial-rules", headers=owner_headers, json=body)
    assert retried.json()["data"]["id"] == published.json()["data"]["id"]
    conflict, _ = await rule(client, owner_headers, product_id=product["product_id"], rate_or_amount="9")
    assert conflict.status_code == 409, conflict.text
    path = f"/api/v1/referral-partners/portal/exceptions/{exception['_id']}/resolve"
    resolved = await client.post(path, headers=owner_headers)
    assert resolved.status_code == 200, resolved.text
    assert (await client.post(path, headers=owner_headers)).status_code == 200
    ledger = await mock_db.commission_entries.find_one({"case_id": case_id})
    assert ledger["earned_minor"] == 1000000 and len(ledger["postings"]) == 1


async def test_rule_validation_and_partner_owner_isolation(client, owner_headers, employee_headers):
    invalid, _ = await rule(client, owner_headers, rate_or_amount="NaN")
    assert invalid.status_code == 422
    fixed, _ = await rule(client, owner_headers, calculation_type="flat", fixed_contract_approved=False)
    assert fixed.status_code == 422
    forbidden, _ = await rule(client, employee_headers)
    assert forbidden.status_code == 403
    assert (await client.get("/api/v1/referral-partners/portal/ledger", headers=employee_headers)).status_code == 403


async def test_effective_periods_rounding_hold_and_append_only_reversal(client, mock_db, owner_headers, private_store, monkeypatch):
    from app.features.referral_partner_management.finance import PartnerFinance

    partner, _, product, case_id = await ready_case(client, mock_db, owner_headers, private_store, monkeypatch)
    published, _ = await rule(client, owner_headers)
    assert published.status_code == 200, published.text
    tomorrow = utc_now() + timedelta(days=1)
    future, _ = await rule(client, owner_headers, partner_id=partner["id"], product_id=product["product_id"], rate_or_amount="3", effective_from=tomorrow.isoformat())
    assert future.status_code == 200, future.text
    confirmed = await disburse(client, owner_headers, case_id, amount=.25)
    assert confirmed.status_code == 200, confirmed.text
    entry = await mock_db.commission_entries.find_one({"case_id": case_id})
    assert entry["earned_minor"] == 1  # half a paisa rounds HALF_UP, never binary float
    assert entry["postings"][0]["rule_id"] == published.json()["data"]["id"]
    immutable_posting = entry["postings"][0].copy()
    path = f"/api/v1/referral-partners/portal/ledger/{entry['_id']}/action"
    hold = await client.post(path, headers=owner_headers, json={"request_key": str(uuid4()), "version": entry["version"], "action": "hold", "reason": "Synthetic financial review"})
    assert hold.status_code == 200
    blocked = await client.post(path, headers=owner_headers, json={"request_key": str(uuid4()), "version": hold.json()["data"]["version"], "action": "approve", "reason": "Must reject held commission"})
    assert blocked.status_code == 422
    released = await client.post(path, headers=owner_headers, json={"request_key": str(uuid4()), "version": hold.json()["data"]["version"], "action": "release_hold", "reason": "Review completed"})
    assert released.status_code == 200
    reversal = await client.post(path, headers=owner_headers, json={"request_key": str(uuid4()), "version": released.json()["data"]["version"], "action": "adjust", "amount": "-0.01", "posting_id": immutable_posting["posting_id"], "correction_reference": "SYNTHETIC-CORRECTION-1", "reason": "Authorized synthetic commission reversal"})
    assert reversal.status_code == 200, reversal.text
    after = await mock_db.commission_entries.find_one({"_id": entry["_id"]})
    assert after["earned_minor"] == 0 and after["postings"][0] == immutable_posting
    assert after["decisions"][-1]["amount_minor"] == -1
    retirement, _ = await rule(client, owner_headers, status="inactive", supersedes_id=published.json()["data"]["id"], effective_from=tomorrow.isoformat())
    assert retirement.status_code == 200, retirement.text
    matched = await PartnerFinance(mock_db).matching_rule(partner["id"], product["product_id"], tomorrow + timedelta(hours=1))
    assert str(matched["_id"]) == future.json()["data"]["id"]
    assert await PartnerFinance(mock_db).matching_rule("another-partner", product["product_id"], tomorrow + timedelta(hours=1)) is None


async def test_legacy_referral_future_disbursement_uses_events_without_document_grant(client, mock_db, owner_headers, private_store, monkeypatch):
    from test_referral_partner_management import _seed_historical_referral

    from app.features.system_settings.models import LeadSource
    from app.worker.worker_settings import WorkerSettings

    partner, headers, product, case_id = await ready_case(client, mock_db, owner_headers, private_store, monkeypatch)
    source_id = (await mock_db.lead_sources.insert_one(LeadSource(name="Historical Referral").model_dump(by_alias=True, exclude={"id"}))).inserted_id
    lead_id = await _seed_historical_referral(mock_db, partner["id"], {**product, "source_id": str(source_id), "product_category": "loan"}, full_name="Synthetic Customer", mobile="9700050001")
    case = await mock_db.application_workflows.find_one({"_id": ObjectId(case_id)})
    await mock_db.applications.update_one({"_id": ObjectId(case["application_id"])}, {"$set": {"lead_id": lead_id}, "$unset": {"partner_attribution": ""}})
    legacy_rule = await client.post("/api/v1/commission-rules", headers=owner_headers, json={"label": "Existing legacy contract", "product_category": "loan", "calculation_type": "percentage", "rate_or_amount": 2, "trigger_event": "loan_disbursed"})
    assert legacy_rule.status_code == 200, legacy_rule.text
    assert all(getattr(job.coroutine, "__name__", "") != "check_commission_triggers" for job in WorkerSettings.cron_jobs)
    confirmed = await disburse(client, owner_headers, case_id)
    assert confirmed.status_code == 200, confirmed.text
    entry = await mock_db.commission_entries.find_one({"case_id": case_id})
    assert entry["portal_ledger"] is True and entry["earned_minor"] == 1000000
    assert entry["postings"][0]["rule_id"] == legacy_rule.json()["data"]["id"]
    assert entry["postings"][0]["referral_id"].startswith("legacy:")
    assert not (await mock_db.applications.find_one({"_id": ObjectId(case["application_id"])})).get("partner_attribution")
    assert (await client.get(f"/api/v1/referral-partners/me/referrals/{case['application_id']}", headers=headers)).status_code == 404
    metrics = await client.get("/api/v1/referral-partners/me/metrics", headers=headers)
    assert metrics.status_code == 200, metrics.text
    assert metrics.json()["data"]["eligible_disbursed_minor"] == 50000000
    assert metrics.json()["data"]["disbursed_loans"] == 1
    assert metrics.json()["data"]["historical_referral_leads"] == 1
    frozen = await client.patch(f"/api/v1/commission-rules/{legacy_rule.json()['data']['id']}", headers=owner_headers, json={"rate_or_amount": 99})
    assert frozen.status_code == 422


async def test_real_financial_audit_failure_rolls_back_disbursement_then_retry_succeeds(
    partner_replica_db, client, mock_db, owner_headers, private_store, monkeypatch,
):
    from app.config.database import get_database
    from app.features.referral_partner_management import finance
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
    _, partner_headers, product, case_id = await ready_case(client, db, owner_headers, private_store, monkeypatch)
    published, _ = await rule(client, owner_headers, product_id=product["product_id"])
    assert published.status_code == 200, published.text
    before = await db.application_workflows.find_one({"_id": ObjectId(case_id)})
    history_before = await db.application_status_history.count_documents({})
    notification_count = await db.notifications.count_documents({})
    original = finance.audit

    async def fail(db, session, actor, event, **metadata):
        if event == "partner_commission_posted":
            raise RuntimeError("Injected commission audit failure")
        return await original(db, session, actor, event, **metadata)

    monkeypatch.setattr(finance, "audit", fail)
    with pytest.raises(RuntimeError, match="Injected commission audit failure"):
        await disburse(client, owner_headers, case_id)
    assert await db.application_workflows.find_one({"_id": before["_id"]}) == before
    assert await db.commission_entries.count_documents({}) == 0
    assert await db.application_status_history.count_documents({}) == history_before
    assert await db.notifications.count_documents({}) == notification_count
    monkeypatch.setattr(finance, "audit", original)
    successes = await asyncio.gather(disburse(client, owner_headers, case_id), disburse(client, owner_headers, case_id))
    assert any(result.status_code == 200 for result in successes)
    assert all(result.status_code in {200, 409} for result in successes), [result.text for result in successes]
    entry = await db.commission_entries.find_one({"case_id": case_id})
    assert len(entry["postings"]) == 1
    approved = await client.post(f"/api/v1/referral-partners/portal/ledger/{entry['_id']}/action", headers=owner_headers, json={"request_key": str(uuid4()), "version": entry["version"], "action": "approve", "reason": "Synthetic verified payment"})
    assert approved.status_code == 200, approved.text
    entry = await db.commission_entries.find_one({"_id": entry["_id"]})
    body = {"request_key": str(uuid4()), "version": entry["version"], "amount": "5000", "payment_date": utc_now().isoformat(), "method": "bank_transfer", "reference": "SYNTHETIC-REAL-PAY-1", "confirmed": True}
    async def fail_payment(db, session, actor, event, **metadata):
        if event == "partner_payout_confirmed":
            raise RuntimeError("Injected payment audit failure")
        return await original(db, session, actor, event, **metadata)
    monkeypatch.setattr(finance, "audit", fail_payment)
    with pytest.raises(RuntimeError, match="Injected payment audit failure"):
        await client.post(f"/api/v1/referral-partners/portal/ledger/{entry['_id']}/payments", headers=owner_headers, json=body)
    assert await db.commission_entries.find_one({"_id": entry["_id"]}) == entry
    assert await db.partner_payment_receipts.count_documents({}) == 0
    monkeypatch.setattr(finance, "audit", original)
    assert (await client.post(f"/api/v1/referral-partners/portal/ledger/{entry['_id']}/payments", headers=owner_headers, json=body)).status_code == 200
    entry = await db.commission_entries.find_one({"_id": entry["_id"]})
    path = f"/api/v1/referral-partners/portal/ledger/{entry['_id']}/payments"
    requests = [{**body, "request_key": str(uuid4()), "version": entry["version"], "amount": "4000", "reference": f"SYNTHETIC-RACE-{index}"} for index in range(2)]
    raced = await asyncio.gather(*(client.post(path, headers=owner_headers, json=item) for item in requests))
    assert sum(result.status_code == 200 for result in raced) == 1, [result.text for result in raced]
    assert all(result.status_code in {200, 409, 422} for result in raced)
    after = await db.commission_entries.find_one({"_id": entry["_id"]})
    assert after["paid_minor"] == 900000 and len(after["payments"]) == 2
    assert after["postings"] == entry["postings"]
    # A single confirmed transfer may allocate to several of this Partner's
    # case ledgers. A failure in the second allocation must undo the first too.
    second_app, _ = await manual_draft(client, partner_headers, product, mobile="9700058808", full_name="Second Synthetic Customer")
    await upload_pan(client, partner_headers, product, second_app["id"])
    second_detail = (await client.get(f"/api/v1/referral-partners/me/referrals/{second_app['id']}", headers=partner_headers)).json()["data"]
    reviewed = (await client.post(f"/api/v1/referral-partners/me/referrals/{second_app['id']}/action", headers=partner_headers, json={"version": second_detail["version"], "action": "review"})).json()["data"]
    assert (await client.post(f"/api/v1/referral-partners/me/referrals/{second_app['id']}/action", headers=partner_headers, json={"version": reviewed["version"], "action": "submit_to_afs"})).status_code == 200
    second_case = await db.application_workflows.find_one({"application_id": second_app["id"]})
    await db.application_workflows.update_one({"_id": second_case["_id"]}, {"$set": {"current_status": "send_for_disbursement", "moved_to_loan_management_at": utc_now()}})
    assert (await disburse(client, owner_headers, str(second_case["_id"]), reference="SYNTHETIC-SECOND-CASE")).status_code == 200
    second_entry = await db.commission_entries.find_one({"case_id": str(second_case["_id"])})
    approved = await client.post(f"/api/v1/referral-partners/portal/ledger/{second_entry['_id']}/action", headers=owner_headers, json={"request_key": str(uuid4()), "version": second_entry["version"], "action": "approve", "reason": "Synthetic second-case approval"})
    assert approved.status_code == 200, approved.text
    first_before = await db.commission_entries.find_one({"_id": entry["_id"]})
    second_before = await db.commission_entries.find_one({"_id": second_entry["_id"]})
    batch = {"request_key": str(uuid4()), "amount": "5500", "payment_date": utc_now().isoformat(), "method": "bank_transfer", "reference": "SYNTHETIC-BATCH-PAY", "confirmed": True, "allocations": [{"entry_id": str(first_before["_id"]), "version": first_before["version"], "amount": "500"}, {"entry_id": str(second_before["_id"]), "version": second_before["version"], "amount": "5000"}]}
    receipt_count = await db.partner_payment_receipts.count_documents({})
    async def fail_second(db, session, actor, event, **metadata):
        if event == "partner_payout_confirmed" and metadata.get("entry_id") == str(second_entry["_id"]):
            raise RuntimeError("Injected second allocation failure")
        return await original(db, session, actor, event, **metadata)
    monkeypatch.setattr(finance, "audit", fail_second)
    with pytest.raises(RuntimeError, match="Injected second allocation failure"):
        await client.post("/api/v1/referral-partners/portal/payments", headers=owner_headers, json=batch)
    assert await db.commission_entries.find_one({"_id": first_before["_id"]}) == first_before
    assert await db.commission_entries.find_one({"_id": second_before["_id"]}) == second_before
    assert await db.partner_payment_receipts.count_documents({}) == receipt_count
    monkeypatch.setattr(finance, "audit", original)
    paid = await client.post("/api/v1/referral-partners/portal/payments", headers=owner_headers, json=batch)
    assert paid.status_code == 200, paid.text
    assert (await client.post("/api/v1/referral-partners/portal/payments", headers=owner_headers, json=batch)).status_code == 200
    assert (await db.commission_entries.find_one({"_id": first_before["_id"]}))["paid_minor"] == 950000
    assert (await db.commission_entries.find_one({"_id": second_before["_id"]}))["paid_minor"] == 500000
    assert await db.partner_payment_receipts.count_documents({}) == receipt_count + 1
    groups = await client.get("/api/v1/referral-partners/portal/referral-groups?group_by=partner", headers=owner_headers)
    assert groups.status_code == 200, groups.text
    assert groups.json()["data"][0]["referrals"] == 2
    assert groups.json()["data"][0]["eligible_disbursed_minor"] == 100000000
