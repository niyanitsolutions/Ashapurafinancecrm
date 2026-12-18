"""Actual manual submission -> Employee Daily Follow-up -> existing ledger."""

import asyncio
import json
from uuid import uuid4

import pytest
from app.features.customer.indexes import ensure_customer_indexes
from app.features.daily_operations.catalog import install_catalog
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.features.referral_partner_management.indexes import (
    ensure_referral_partner_management_indexes,
)
from app.features.workflow_engine.indexes import ensure_workflow_engine_indexes
from app.security.encryption import encrypt
from app.security.pin import verify_pin
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_daily_simple_entry import follow
from test_partner_finance import rule
from test_partner_kyc import private_store as store_fixture
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_partner_shared_workflow import partner_replica_db as replica_fixture
from test_referral_partner_management import _create_and_approve_partner
from test_unified_operations import seed_team
from test_workflow import _login

private_store = store_fixture
partner_replica_db = replica_fixture


@pytest.fixture
async def mock_db(partner_replica_db):
    await ensure_customer_indexes(partner_replica_db)
    await ensure_referral_partner_management_indexes(partner_replica_db)
    await ensure_workflow_engine_indexes(partner_replica_db)
    await install_catalog(partner_replica_db)
    return partner_replica_db


async def test_nine_manual_referrals_use_actual_employee_daily_disbursement(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    p1, h1, personal = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    business = await _seed_product_and_form(mock_db)
    await mock_db.loan_products.update_one(
        {"_id": ObjectId(personal["product_id"])}, {"$set": {"name": "Personal Loan"}}
    )
    await mock_db.loan_products.update_one(
        {"_id": ObjectId(business["product_id"])}, {"$set": {"name": "Business Loan"}}
    )
    p2, h2 = await _create_and_approve_partner(
        client, mock_db, owner_headers, mobile="9700099002"
    )
    p3, h3 = await _create_and_approve_partner(
        client, mock_db, owner_headers, mobile="9700099003"
    )
    owner, employees = await seed_team(mock_db)
    await AutoAssignment(mock_db).save(
        AssignmentSettings(enabled=True, employee_ids=[employees[0][0].require_id()]),
        owner,
    )
    employee_headers = await _login(client, employees[0][1].mobile, "InitialPass1!")
    partners = [
        (p1, h1, [personal, personal, business], ["1", "2"], [1998, 2001, 1995]),
        (p2, h2, [personal, business, personal], ["1.5", "2.5"], [1999, 2000, 1997]),
        (p3, h3, [business, personal, business], ["1", "3"], [2002, 1996, 2003]),
    ]
    for _, headers, *_ in partners:
        terms = (
            await client.get("/api/v1/referral-partners/me/kyc/terms", headers=headers)
        ).json()["data"]
        for document in terms["agreement_ids"]:
            assert (
                await client.get(
                    f"/api/v1/referral-partners/me/kyc/documents/{document}/content",
                    headers=headers,
                )
            ).status_code == 200
        accepted = await client.post(
            "/api/v1/referral-partners/me/kyc/terms",
            headers=headers,
            json={
                "form_version_id": terms["form_version_id"],
                "agreement_ids": terms["agreement_ids"],
            },
        )
        assert accepted.status_code == 200, accepted.text
    apps = []
    for pi, (partner, headers, products, rates, years) in enumerate(partners):
        for product, rate in zip([personal, business], rates, strict=True):
            response, _ = await rule(
                client,
                owner_headers,
                partner_id=partner["id"],
                product_id=product["product_id"],
                rate_or_amount=rate,
                amount_basis="approved_amount" if pi == 1 else "disbursed_amount",
            )
            assert response.status_code == 200, response.text
        for ci, (product, year) in enumerate(zip(products, years, strict=True)):
            app, payload = await manual_draft(
                client,
                headers,
                product,
                full_name=f"P{pi + 1} Customer {ci + 1}",
                mobile=f"970007{pi + 1}{ci + 1}01",
                date_of_birth=f"{year}-04-20",
            )
            user = await mock_db.users.find_one({"mobile": payload["mobile"]})
            assert verify_pin(str(year), user["pin_hash"])
            aid = app["id"]
            if pi == ci == 0:
                premature = await client.post(
                    f"/api/v1/referral-partners/me/referrals/{aid}/action",
                    headers=headers,
                    json={"version": app["version"], "action": "submit_to_afs"},
                )
                assert premature.status_code == 422, premature.text
                stored = await mock_db.applications.find_one({"_id": ObjectId(aid)})
                assert (
                    stored["status"] == "draft"
                    and stored["partner_attribution"]["state"] == "draft"
                )
                assert stored["partner_attribution"]["released_at"] is None
                assert (
                    await mock_db.application_workflows.count_documents(
                        {"application_id": aid}
                    )
                    == 0
                )
            await upload_pan(client, headers, product, aid)
            reopened = (
                await client.get(
                    f"/api/v1/referral-partners/me/referrals/{aid}", headers=headers
                )
            ).json()["data"]
            released = await client.post(
                f"/api/v1/referral-partners/me/referrals/{aid}/action",
                headers=headers,
                json={"version": reopened["version"], "action": "submit_to_afs"},
            )
            assert released.status_code == 200, released.text
            assert released.json()["data"]["status"] == "submitted"
            apps.append((aid, partner, headers, product, rates, pi, payload))
    assert await mock_db.applications.count_documents({}) == 9

    bank = await client.post(
        "/api/v1/daily-operations/bank-options",
        headers=employee_headers,
        json={"name": "Synthetic Bank"},
    )
    assert bank.status_code == 200, bank.text
    follow_option = await client.post(
        "/api/v1/daily-operations/follow-up-status-options",
        headers=employee_headers,
        json={"name": "FOLLOW UP"},
    )
    assert follow_option.status_code == 200, follow_option.text
    for aid, partner, headers, product, rates, pi, payload in apps:
        moved = await client.post(
            "/api/v1/daily-operations/move-to-daily-update",
            headers=employee_headers,
            json={"entity": "application", "record_id": aid},
        )
        assert moved.status_code == 200, moved.text
        row = moved.json()["data"]
        for status, due, expected in [
            ("NEXT FOLLOW UP", "2026-12-14", "follow_up_pending"),
            ("NEXT FOLLOW UP", "2099-01-01", "next_follow_up"),
            (follow_option.json()["data"]["value"], "2099-01-01", "follow_up"),
        ]:
            updated = await client.patch(
                f"/api/v1/daily-operations/follow-ups/{row['id']}",
                headers=employee_headers,
                json=follow(
                    status=status,
                    customer_name=payload["full_name"],
                    customer_number=payload["mobile"],
                    loan_type="Personal Loan"
                    if product == personal
                    else "Business Loan",
                    due_date=due,
                    version=row["version"],
                ),
            )
            assert updated.status_code == 200, updated.text
            row = updated.json()["data"]
            listing = (
                await client.get(
                    "/api/v1/referral-partners/me/referrals", headers=headers
                )
            ).json()["data"]
            assert (
                next(item for item in listing if item["id"] == aid)[
                    "application_status"
                ]
                == expected
            )
        # The ordinary Employee endpoint validates banks, dates, amounts,
        # ownership and top-up selections. No workflow status is patched in DB.
        body = follow(
            customer_name=payload["full_name"],
            customer_number=payload["mobile"],
            loan_type="Personal Loan" if product == personal else "Business Loan",
            banks=[{"option_id": bank.json()["data"]["id"]}],
            bank="",
            status="DISBURSE",
            due_date=None,
            approved_bank_name="Synthetic Bank",
            approved_amount=500000,
            disbursed_amount=400000,
            disbursed_at="2026-12-14",
            topup_enabled=False,
            topup_period="no",
            version=row["version"],
        )
        if aid == apps[0][0]:
            from app.features.referral_partner_management import finance

            original = finance.audit
            before_row = await mock_db.daily_follow_ups.find_one(
                {"_id": ObjectId(row["id"])}
            )
            before_case = await mock_db.application_workflows.find_one(
                {"application_id": aid}
            )

            async def fail(db, session, actor, event, _audit=original, **metadata):
                if event == "partner_commission_posted":
                    raise RuntimeError("Injected Daily commission audit failure")
                return await _audit(db, session, actor, event, **metadata)

            with monkeypatch.context() as patch:
                patch.setattr(finance, "audit", fail)
                with pytest.raises(
                    RuntimeError, match="Injected Daily commission audit failure"
                ):
                    await client.patch(
                        f"/api/v1/daily-operations/follow-ups/{row['id']}",
                        headers=employee_headers,
                        json=body,
                    )
            assert (
                await mock_db.daily_follow_ups.find_one({"_id": before_row["_id"]})
                == before_row
            )
            assert (
                await mock_db.application_workflows.find_one(
                    {"_id": before_case["_id"]}
                )
                == before_case
            )
            assert await mock_db.commission_entries.count_documents({}) == 0
        paid = await client.patch(
            f"/api/v1/daily-operations/follow-ups/{row['id']}",
            headers=employee_headers,
            json=body,
        )
        assert paid.status_code == 200, paid.text
        entry = await mock_db.commission_entries.find_one(
            {"postings.application_id": aid}
        )
        rate = rates[0 if product == personal else 1]
        assert entry and entry["partner_id"] == partner["id"]
        assert entry["earned_minor"] == int(
            float(rate) * (500000 if pi == 1 else 400000)
        )
        statement = (
            await client.get("/api/v1/referral-partners/me/ledger", headers=headers)
        ).json()["data"]
        assert any(item["id"] == str(entry["_id"]) for item in statement)
        listing = (
            await client.get("/api/v1/referral-partners/me/referrals", headers=headers)
        ).json()["data"]
        assert (
            next(item for item in listing if item["id"] == aid)["application_status"]
            == "disbursed"
        )
        body["version"] = paid.json()["data"]["version"]
        assert (
            await client.patch(
                f"/api/v1/daily-operations/follow-ups/{row['id']}",
                headers=employee_headers,
                json=body,
            )
        ).status_code == 200
        if aid == apps[0][0]:
            latest = await mock_db.daily_follow_ups.find_one(
                {"_id": ObjectId(row["id"])}
            )
            body["version"] = latest["version"]
            responses = await asyncio.gather(
                *(
                    client.patch(
                        f"/api/v1/daily-operations/follow-ups/{row['id']}",
                        headers=employee_headers,
                        json=body,
                    )
                    for _ in range(2)
                )
            )
            assert any(response.status_code == 200 for response in responses)
            assert all(response.status_code in {200, 409} for response in responses)
        assert (
            len(
                (await mock_db.commission_entries.find_one({"_id": entry["_id"]}))[
                    "postings"
                ]
            )
            == 1
        )
    assert await mock_db.commission_entries.count_documents({}) == 9
    assert await mock_db.applications.count_documents({}) == 9
    for index, (partner, headers, *_) in enumerate(partners):
        own_ids = {
            app_id
            for app_id, app_partner, *_ in apps
            if app_partner["id"] == partner["id"]
        }
        listed = (
            await client.get("/api/v1/referral-partners/me/referrals", headers=headers)
        ).json()["data"]
        assert {item["id"] for item in listed} == own_ids
        ledger_rows = (
            await client.get("/api/v1/referral-partners/me/ledger", headers=headers)
        ).json()["data"]
        assert {item["application_id"] for item in ledger_rows} == own_ids
        foreign_id = apps[((index + 1) % 3) * 3][0]
        assert (
            await client.get(
                f"/api/v1/referral-partners/me/referrals/{foreign_id}", headers=headers
            )
        ).status_code == 404
        foreign_entry = await mock_db.commission_entries.find_one(
            {"postings.application_id": foreign_id}
        )
        assert (
            await client.get(
                f"/api/v1/referral-partners/me/ledger/{foreign_entry['_id']}/statement",
                headers=headers,
            )
        ).status_code == 404
    aid = apps[0][0]
    row = await mock_db.daily_follow_ups.find_one({"application_id": aid})
    ledger = await mock_db.commission_entries.find_one({"postings.application_id": aid})
    case = await mock_db.application_workflows.find_one({"application_id": aid})
    # Reproduce a pre-fix missing earning only in the disposable fixture.
    await mock_db.commission_entries.delete_one({"_id": ledger["_id"]})
    await mock_db.application_workflows.update_one(
        {"_id": case["_id"]}, {"$set": {"loan_details.partner_disbursements": []}}
    )
    endpoint = "/api/v1/referral-partners/portal/commission-reconciliation"
    preview = (
        await client.post(
            endpoint, headers=owner_headers, json={"records": [{"id": str(row["_id"])}]}
        )
    ).json()["data"]
    assert preview["dry_run"] and preview["counts"] == {"eligible": 1}
    assert await mock_db.commission_entries.count_documents({}) == 8
    request = {
        "records": [{"id": str(row["_id"]), "version": row["version"]}],
        "apply": True,
    }
    result = await client.post(endpoint, headers=owner_headers, json=request)
    assert result.json()["data"]["counts"] == {"posted": 1}, result.text
    assert (await client.post(endpoint, headers=owner_headers, json=request)).json()[
        "data"
    ]["counts"] == {"existing_financial_history_preserved": 1}
    assert await mock_db.commission_entries.count_documents({}) == 9
    assert (
        await mock_db.commission_entries.find_one({"postings.application_id": aid})
    )["earned_minor"] == ledger["earned_minor"]
    from app.features.auth import pin_service
    from app.features.integrations.airtel_iq import DEFAULTS

    await mock_db.integration_configs.insert_one(
        {
            "provider": "airtel_iq",
            "integration_type": "sms",
            "is_enabled": True,
            "is_active": True,
            "is_deleted": False,
            "config_encrypted": encrypt(json.dumps(DEFAULTS)),
        }
    )
    codes = {}

    async def accepted(db, config, mobile, otp, reference):
        codes[mobile] = otp
        return {"success": True, "status": "accepted"}

    monkeypatch.setattr(pin_service, "submit", accepted)
    for pi, (partner, headers, products, _, _) in enumerate(partners):
        product = products[0]
        link = await client.post(
            "/api/v1/referral-partners/me/customer-links",
            headers=headers,
            json={"product_id": product["product_id"]},
        )
        assert link.status_code == 200, link.text
        token = link.json()["data"]["path"].split("/")[-1]
        mobile = f"970008{pi}001"
        registration = {"mobile": mobile, "pin": "0472", "confirm_pin": "0472"}
        started = await client.post(
            "/api/v1/customer-registration/start", json=registration
        )
        assert started.status_code == 200, started.text
        proof = await client.post(
            "/api/v1/auth/pin/verify",
            json={
                "mobile": mobile,
                "purpose": "REGISTRATION",
                "challenge_id": started.json()["data"]["challenge_id"],
                "otp": codes[mobile],
            },
        )
        assert proof.status_code == 200, proof.text
        completed = await client.post(
            "/api/v1/customer-registration/complete",
            json=registration
            | {"authorization": proof.json()["data"]["authorization"]},
        )
        assert completed.status_code == 200, completed.text
        signed_in = await client.post(
            "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "0472"}
        )
        assert signed_in.status_code == 200, signed_in.text
        customer_headers = {
            "Authorization": "Bearer " + signed_in.json()["data"]["access_token"]
        }
        claim_body = {"request_key": str(uuid4()), "customer_consent": True}
        claimed = await client.post(
            f"/api/v1/partner-links/{token}/claim",
            headers=customer_headers,
            json=claim_body,
        )
        assert claimed.status_code == 200, claimed.text
        aid = claimed.json()["data"]["application_id"]
        assert (
            await client.post(
                f"/api/v1/partner-links/{token}/claim",
                headers=customer_headers,
                json=claim_body,
            )
        ).json()["data"]["application_id"] == aid
        assert (
            await client.patch(
                f"/api/v1/applications/{aid}",
                headers=customer_headers,
                json={"form_data": {"loan_amount": 100000}},
            )
        ).status_code == 200
        await upload_pan(client, headers, product, aid)
        submitted = await client.post(
            f"/api/v1/applications/{aid}/submit",
            headers=customer_headers,
            json={
                "profile": {"full_name": f"P{pi + 1} Fresh Link Customer"},
                "referral_consent": True,
            },
        )
        assert submitted.status_code == 200, submitted.text
        detail = (
            await client.get(
                f"/api/v1/referral-partners/me/referrals/{aid}", headers=headers
            )
        ).json()["data"]
        assert detail["partner_attribution"]["state"] == "partner_review"
        assert (
            await client.post(
                f"/api/v1/referral-partners/me/referrals/{aid}/action",
                headers=headers,
                json={"version": detail["version"], "action": "submit_to_afs"},
            )
        ).status_code == 200
        assert (await mock_db.applications.find_one({"_id": ObjectId(aid)}))[
            "partner_attribution"
        ]["partner_id"] == partner["id"]
    assert await mock_db.applications.count_documents({}) == 12
    assert await mock_db.commission_entries.count_documents({}) == 9


async def test_assisted_pin_login_recovery_and_safe_backfill(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    from app.features.auth import pin_service
    from app.features.integrations.airtel_iq import DEFAULTS

    _, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    app, payload = await manual_draft(
        client, headers, product, date_of_birth="2001-04-20"
    )
    mobile = payload["mobile"]
    login = await client.post(
        "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "2001"}
    )
    assert login.status_code == 200, login.text
    user = await mock_db.users.find_one({"mobile": mobile})
    original = user["pin_hash"]
    endpoint = "/api/v1/referral-partners/portal/assisted-pin-initialization"
    preview = await client.post(
        endpoint, headers=owner_headers, json={"records": [{"id": app["id"]}]}
    )
    assert preview.json()["data"]["counts"] == {"existing_pin_preserved": 1}
    assert (await mock_db.users.find_one({"_id": user["_id"]}))["pin_hash"] == original
    # Simulate an eligible pre-fix account only in this disposable database.
    await mock_db.users.update_one({"_id": user["_id"]}, {"$unset": {"pin_hash": ""}})
    preview = (
        await client.post(
            endpoint, headers=owner_headers, json={"records": [{"id": app["id"]}]}
        )
    ).json()["data"]
    assert preview["counts"] == {"eligible": 1}
    assert preview["account_summary"]["eligible_partner_accounts"] == 1
    assert preview["account_summary"]["eligible_employee_accounts"] == 0
    assert not (await mock_db.users.find_one({"_id": user["_id"]})).get("pin_hash")
    request = {
        "records": [{"id": app["id"], "version": preview["records"][0]["version"]}],
        "apply": True,
    }
    assert (await client.post(endpoint, headers=owner_headers, json=request)).json()[
        "data"
    ]["counts"] == {"initialized": 1}
    assert (await client.post(endpoint, headers=owner_headers, json=request)).json()[
        "data"
    ]["counts"] == {"existing_pin_preserved": 1}
    assert (
        await client.post(endpoint, headers=headers, json=request)
    ).status_code == 403
    await mock_db.integration_configs.insert_one(
        {
            "provider": "airtel_iq",
            "integration_type": "sms",
            "is_enabled": True,
            "is_active": True,
            "is_deleted": False,
            "config_encrypted": encrypt(json.dumps(DEFAULTS)),
        }
    )
    sent = []

    async def send(db, config, number, otp, reference):
        sent.append(otp)
        return {"success": True, "status": "accepted"}

    monkeypatch.setattr(pin_service, "submit", send)
    started = await client.post(
        "/api/v1/auth/pin/start", json={"mobile": mobile, "purpose": "FORGOT_PIN"}
    )
    assert started.status_code == 200, started.text
    body = {
        "mobile": mobile,
        "purpose": "FORGOT_PIN",
        "challenge_id": started.json()["data"]["challenge_id"],
        "otp": sent[0],
    }
    verified = await client.post("/api/v1/auth/pin/verify", json=body)
    assert verified.status_code == 200, verified.text
    assert (await client.post("/api/v1/auth/pin/verify", json=body)).status_code == 422
    completed = await client.post(
        "/api/v1/auth/pin/complete",
        json={
            "authorization": verified.json()["data"]["authorization"],
            "pin": "5826",
            "confirm_pin": "5826",
        },
    )
    assert completed.status_code == 200, completed.text
    assert (
        await client.post(
            "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "2001"}
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "5826"}
        )
    ).status_code == 200
    configured = (await mock_db.users.find_one({"_id": user["_id"]}))["pin_hash"]
    assert (await client.post(endpoint, headers=owner_headers, json=request)).json()[
        "data"
    ]["counts"] == {"existing_pin_preserved": 1}
    assert (await mock_db.users.find_one({"_id": user["_id"]}))[
        "pin_hash"
    ] == configured
    assert verify_pin("5826", configured)


async def test_employee_intake_initializes_dob_pin_without_application_workflow_changes(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    _, _, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    _, employees = await seed_team(mock_db)
    headers = await _login(client, employees[0][1].mobile, "InitialPass1!")
    response = await client.post(
        "/api/v1/staff-customer-intake",
        headers=headers,
        json={
            "mobile": "9700079999",
            "product_id": product["product_id"],
            "request_key": str(uuid4()),
            "assign_to_self": True,
            "form_data": {"loan_amount": 100000},
            "profile": {
                "full_name": "Employee Created Customer",
                "date_of_birth": "1998-08-15",
            },
        },
    )
    assert response.status_code == 200, response.text
    user = await mock_db.users.find_one({"mobile": "9700079999"})
    assert verify_pin("1998", user["pin_hash"])
    assert (
        await client.post(
            "/api/v1/auth/pin/login", json={"mobile": user["mobile"], "pin": "1998"}
        )
    ).status_code == 200
    assert (
        await mock_db.applications.count_documents(
            {"user_id": str(user["_id"]), "status": "draft"}
        )
        == 1
    )
    await mock_db.users.update_one({"_id": user["_id"]}, {"$unset": {"pin_hash": ""}})
    endpoint = "/api/v1/referral-partners/portal/assisted-pin-initialization"
    record_id = response.json()["data"]["id"]
    preview = (
        await client.post(
            endpoint, headers=owner_headers, json={"records": [{"id": record_id}]}
        )
    ).json()["data"]
    assert preview["account_summary"]["eligible_employee_accounts"] == 1
    assert preview["account_summary"]["eligible_partner_accounts"] == 0
    initialized = await client.post(
        endpoint,
        headers=owner_headers,
        json={
            "records": [{"id": record_id, "version": preview["records"][0]["version"]}],
            "apply": True,
        },
    )
    assert initialized.json()["data"]["counts"] == {"initialized": 1}
    assert verify_pin(
        "1998", (await mock_db.users.find_one({"_id": user["_id"]}))["pin_hash"]
    )


async def test_six_direct_sources_use_employee_daily_disbursement_without_partner_rules(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    from app.features.referral_partner_management.finance import PartnerFinance

    _, partner_headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    await mock_db.commission_rules.delete_many({"label": "Referral test intake contract"})
    assert (await rule(client, owner_headers, rate_or_amount="9"))[0].status_code == 200
    _, employees = await seed_team(mock_db)
    headers = await _login(client, employees[0][1].mobile, "InitialPass1!")
    bank = (
        await client.post(
            "/api/v1/daily-operations/bank-options",
            headers=headers,
            json={"name": "Synthetic Bank"},
        )
    ).json()["data"]

    async def no_partner_rules(*args):
        pytest.fail("Direct customers must never consult Partner commission rules")

    monkeypatch.setattr(PartnerFinance, "matching_rule", no_partner_rules)
    for index, source in enumerate(
        ["walk_in", "manual", "customer_portal", "meta_ads", "self_assisted", "website"]
    ):
        mobile, name = f"970006{index}001", f"Direct Customer {index}"
        created = await client.post(
            "/api/v1/staff-customer-intake",
            headers=headers,
            json={
                "mobile": mobile,
                "product_id": product["product_id"],
                "request_key": str(uuid4()),
                "assign_to_self": True,
                "form_data": {"loan_amount": 100000},
                "profile": {"full_name": name, "date_of_birth": "1998-08-15"},
            },
        )
        assert created.status_code == 200, created.text
        aid = created.json()["data"]["id"]
        # Only acquisition labels vary in the fixture; no ownership, application
        # state, document or disbursement stage is bypassed.
        await mock_db.applications.update_one(
            {"_id": ObjectId(aid)}, {"$set": {"submission_source": source}}
        )
        upload = await client.post(
            f"/api/v1/applications/{aid}/documents/upload-url",
            headers=headers,
            json={
                "document_type_id": product["document_type_id"],
                "file_name": "direct.png",
                "content_type": "image/png",
            },
        )
        assert upload.status_code == 200, upload.text
        confirmed = await client.post(
            f"/api/v1/applications/{aid}/documents",
            headers=headers,
            json={
                "document_type_id": product["document_type_id"],
                "file_name": "direct.png",
                "s3_key": upload.json()["data"]["s3_key"],
                "content_type": "image/png",
            },
        )
        assert confirmed.status_code == 200, confirmed.text
        submitted = await client.post(
            f"/api/v1/applications/{aid}/staff-submit", headers=headers
        )
        assert submitted.status_code == 200, submitted.text
        moved = await client.post(
            "/api/v1/daily-operations/move-to-daily-update",
            headers=headers,
            json={"entity": "application", "record_id": aid},
        )
        assert moved.status_code == 200, moved.text
        row = moved.json()["data"]
        saved = await client.patch(
            f"/api/v1/daily-operations/follow-ups/{row['id']}",
            headers=headers,
            json=follow(
                customer_name=name,
                customer_number=mobile,
                version=row["version"],
                due_date=None,
                status="DISBURSE",
                banks=[{"option_id": bank["id"]}],
                bank="",
                approved_bank_name="Synthetic Bank",
                approved_amount=500000,
                disbursed_amount=400000,
                disbursed_at="2026-12-14",
                topup_enabled=False,
                topup_period="no",
            ),
        )
        assert saved.status_code == 200, saved.text
        assert not (await mock_db.applications.find_one({"_id": ObjectId(aid)})).get(
            "partner_attribution"
        )
        assert await mock_db.commission_entries.count_documents({}) == 0
    assert (
        await client.get("/api/v1/referral-partners/me/ledger", headers=partner_headers)
    ).json()["data"] == []
    assert (
        await client.get(
            "/api/v1/referral-partners/me/referrals", headers=partner_headers
        )
    ).json()["data"] == []


async def test_pin_backfill_skips_uncertain_missing_invalid_and_handles_concurrent_retries(
    client, mock_db, owner_headers, private_store, monkeypatch
):
    _, headers, product = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    endpoint = "/api/v1/referral-partners/portal/assisted-pin-initialization"
    missing, _ = await manual_draft(client, headers, product)
    preview = await client.post(
        endpoint, headers=owner_headers, json={"records": [{"id": missing["id"]}]}
    )
    assert preview.json()["data"]["counts"] == {"missing_dob": 1}
    before = await mock_db.users.count_documents({})
    invalid = await client.post(
        "/api/v1/referral-partners/me/referrals",
        headers=headers,
        json={
            "request_key": str(uuid4()),
            "full_name": "Invalid DOB",
            "mobile": "9700078888",
            "date_of_birth": "2999-01-01",
            "product_id": product["product_id"],
            "customer_consent": True,
        },
    )
    assert invalid.status_code == 422
    assert await mock_db.users.count_documents({}) == before
    cases = []
    for index, reason in enumerate(
        ["uncertain_origin", "missing_account_linkage", "invalid_dob", "eligible"]
    ):
        app, body = await manual_draft(
            client,
            headers,
            product,
            mobile=f"970004{index}001",
            date_of_birth="2002-04-20",
        )
        user = await mock_db.users.find_one({"mobile": body["mobile"]})
        await mock_db.users.update_one(
            {"_id": user["_id"]}, {"$unset": {"pin_hash": "", "pin_epoch": ""}}
        )
        if reason == "uncertain_origin":
            await mock_db.applications.update_one(
                {"_id": ObjectId(app["id"])}, {"$unset": {"partner_attribution": ""}}
            )
        elif reason == "missing_account_linkage":
            await mock_db.applications.update_one(
                {"_id": ObjectId(app["id"])}, {"$set": {"customer_id": None}}
            )
        elif reason == "invalid_dob":
            await mock_db.customers.update_one(
                {"_id": ObjectId(app["customer_id"])},
                {"$set": {"date_of_birth": "invalid-test-date"}},
            )
        cases.append((app, user, reason))
    preview = (
        await client.post(
            endpoint,
            headers=owner_headers,
            json={"records": [{"id": app["id"]} for app, _, _ in cases]},
        )
    ).json()["data"]
    assert preview["counts"] == {reason: 1 for _, _, reason in cases}
    for _, user, _ in cases:
        assert not (await mock_db.users.find_one({"_id": user["_id"]})).get("pin_hash")
    app, user, _ = cases[-1]
    payload = {"records": [{"id": app["id"], "version": app["version"]}], "apply": True}
    responses = await asyncio.gather(
        *(client.post(endpoint, headers=owner_headers, json=payload) for _ in range(2))
    )
    assert any(response.status_code == 200 for response in responses)
    assert all(response.status_code in {200, 409} for response in responses)
    updated = await mock_db.users.find_one({"_id": user["_id"]})
    assert verify_pin("2002", updated["pin_hash"]) and updated["pin_epoch"] == 1
    assert not updated["must_change_password"]
    assert (
        await mock_db.audit_logs.count_documents(
            {
                "event_type": "assisted_customer_pin_initialized",
                "metadata.application_id": app["id"],
            }
        )
        == 2
    )
