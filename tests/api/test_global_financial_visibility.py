"""Global policies on four real Partner/customer identities and eight applications."""

import asyncio
import copy
import csv
import io

import pytest
from app.features.customer.financial_visibility import normalized_policy
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.utils.datetime import to_ist, utc_now
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_daily_simple_entry import follow
from test_partner_finance import rule
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_portal_sync_visibility import loan_progress, request
from test_portal_sync_visibility import mock_db as mongo_fixture
from test_portal_sync_visibility import partner_replica_db as replica_fixture
from test_portal_sync_visibility import private_store as store_fixture
from test_referral_partner_management import _create_and_approve_partner
from test_unified_operations import seed_team
from test_workflow import _login, _seed_workflow_definitions

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
ENDPOINT = "/company-settings/financial-visibility"


@pytest.fixture
async def global_world(client, mock_db, owner_headers, private_store, monkeypatch):
    first, first_headers, personal = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    business = await _seed_product_and_form(mock_db)
    partners = [(first, first_headers)]
    for index in range(1, 4):
        partners.append(
            await _create_and_approve_partner(
                client, mock_db, owner_headers, mobile=f"97000992{index:02}"
            )
        )
    await mock_db.workflow_definitions.delete_many({})
    await _seed_workflow_definitions(mock_db)
    owner, team = await seed_team(mock_db)
    await AutoAssignment(mock_db).save(
        AssignmentSettings(enabled=True, employee_ids=[team[0][0].require_id()]), owner
    )
    employee = await _login(client, team[0][1].mobile, "InitialPass1!")
    bank = await request(
        client,
        "post",
        "/daily-operations/bank-options",
        employee,
        {"name": "Synthetic Global Bank"},
    )
    apps = []
    for index, (partner, headers) in enumerate(partners):
        await mock_db.referral_partners.update_one(
            {"_id": ObjectId(partner["id"])},
            {"$set": {"full_name": f"Global Partner {chr(65 + index)}"}},
        )
        terms = await request(client, "get", "/referral-partners/me/kyc/terms", headers)
        for document in terms["agreement_ids"]:
            assert (
                await client.get(
                    f"/api/v1/referral-partners/me/kyc/documents/{document}/content",
                    headers=headers,
                )
            ).status_code == 200
        await request(
            client,
            "post",
            "/referral-partners/me/kyc/terms",
            headers,
            {
                "form_version_id": terms["form_version_id"],
                "agreement_ids": terms["agreement_ids"],
            },
        )
        for product_index, product in enumerate([personal, business]):
            response, _ = await rule(
                client,
                owner_headers,
                partner_id=partner["id"],
                product_id=product["product_id"],
                label=f"Global {chr(65 + index)} product {product_index}",
                rate_or_amount=str(index + 1),
                amount_basis="approved_amount" if product_index else "disbursed_amount",
            )
            assert response.status_code == 200, response.text
            mobile = f"970004{index}601"
            name = f"Global Customer {chr(65 + index)}"
            app, _ = await manual_draft(
                client,
                headers,
                product,
                full_name=name,
                mobile=mobile,
                date_of_birth="1998-08-15",
            )
            document = await upload_pan(client, headers, product, app["id"])
            detail = await request(
                client, "get", f"/referral-partners/me/referrals/{app['id']}", headers
            )
            await request(
                client,
                "post",
                f"/referral-partners/me/referrals/{app['id']}/action",
                headers,
                {"action": "submit_to_afs", "version": detail["version"]},
            )
            await request(
                client,
                "patch",
                f"/applications/{app['id']}/documents/{document['id']}/verify",
                employee,
            )
            approved, disbursed = (
                210000 + index * 50000 + product_index * 10000,
                198000 + index * 40000 + product_index * 5000,
            )
            if index == 0 and product_index == 1:
                app["case_id"] = await loan_progress(
                    client, employee, app, approved=approved, disbursed=disbursed
                )
            else:
                row = await request(
                    client,
                    "post",
                    "/daily-operations/move-to-daily-update",
                    employee,
                    {"entity": "application", "record_id": app["id"]},
                )
                today = to_ist(utc_now()).date().isoformat()
                await request(
                    client,
                    "patch",
                    f"/daily-operations/follow-ups/{row['id']}",
                    employee,
                    follow(
                        date=today,
                        remarks_date=today,
                        customer_name=name,
                        customer_number=mobile,
                        version=row["version"],
                        due_date=None,
                        status="DISBURSE",
                        bank="",
                        banks=[{"option_id": bank["id"]}],
                        approved_amount=approved,
                        disbursed_amount=disbursed,
                        approved_bank_name="Synthetic Global Bank",
                        disbursed_at=today,
                        topup_enabled=False,
                        topup_period="no",
                    ),
                )
            app.update(
                mobile=mobile,
                name=name,
                partner=partner,
                partner_headers=headers,
                approved=approved,
                disbursed=disbursed,
            )
            apps.append(app)
    # Historical per-application settings are preserved but never authorize access.
    await mock_db.applications.update_many(
        {},
        {
            "$set": {
                "show_approved_amount_to_customer": True,
                "show_disbursed_amount_to_customer": False,
            }
        },
    )
    for index in range(4):
        auth = await request(
            client,
            "post",
            "/auth/pin/login",
            {},
            {"mobile": apps[index * 2]["mobile"], "pin": "1998"},
        )
        headers = {"Authorization": "Bearer " + auth["access_token"]}
        for app in apps[index * 2 : index * 2 + 2]:
            app["customer_headers"] = headers
            row = await mock_db.applications.find_one({"_id": ObjectId(app["id"])})
            app["customer_id"] = row["customer_id"]
        assert apps[index * 2]["customer_id"] == apps[index * 2 + 1]["customer_id"]
    for app in apps:
        app["amounts"] = {
            item["id"]: {"approved": item["approved"], "disbursed": item["disbursed"]}
            for item in apps
            if item["customer_id"] == app["customer_id"]
        }
    assert await mock_db.customers.count_documents({}) == 4
    assert await mock_db.commission_entries.count_documents({}) == 8
    return {"apps": apps, "partners": partners, "employee": employee}


async def save(client, owner_headers, state):
    current = await request(client, "get", ENDPOINT, owner_headers)
    return await request(
        client, "put", ENDPOINT, owner_headers, {**state, "version": current["version"]}
    )


async def customer_check(client, app, approved, disbursed):
    for path in [
        "/customers/me/dashboard",
        "/applications/me",
        f"/applications/{app['id']}",
    ]:
        data = await request(client, "get", path, app["customer_headers"])
        rows = data if isinstance(data, list) else [data]
        for row in rows:
            assert ("approved_amount" in row) is approved
            assert ("disbursed_amount" in row) is disbursed
            assert row["processing_status"] == "disbursed"
            assert row["disbursed_at"]
            amounts = app["amounts"][row.get("application_id") or row["id"]]
            if approved:
                assert row["approved_amount"] == amounts["approved"]
            if disbursed:
                assert row["disbursed_amount"] == amounts["disbursed"]
    if app.get("case_id"):
        detail = await request(
            client, "get", f"/loan-cases/mine/{app['case_id']}", app["customer_headers"]
        )
        assert ("offered_amount" in detail["loan_details"]) is approved
        assert ("disbursed_amount" in detail["loan_details"]) is disbursed
        offers = await request(
            client,
            "get",
            f"/loan-cases/mine/{app['case_id']}/bank-offers",
            app["customer_headers"],
        )
        assert all(("approved_amount" in offer) is approved for offer in offers)


async def partner_check(client, app, approved, disbursed):
    rows = await request(
        client, "get", "/referral-partners/me/ledger", app["partner_headers"]
    )
    assert len(rows) == 2
    for row in rows:
        assert row["partner_id"] == app["partner"]["id"]
        for post in row["postings"]:
            assert ("approved_amount_minor" in post) is approved
            assert ("eligible_amount_minor" in post) is disbursed
            amounts = app["amounts"][post["application_id"]]
            if approved:
                assert post["approved_amount_minor"] == amounts["approved"] * 100
            if disbursed:
                assert post["eligible_amount_minor"] == amounts["disbursed"] * 100
            basis_visible = (
                approved if post["amount_basis"] == "approved_amount" else disbursed
            )
            assert ("calculation_amount_minor" in post) is basis_visible
            assert "amount_minor" in post and post["customer_name"] == app["name"]
        statement = await client.get(
            f"/api/v1/referral-partners/me/ledger/{row['id']}/statement",
            headers=app["partner_headers"],
        )
        assert statement.status_code == 200, statement.text
        for csv_row in csv.DictReader(io.StringIO(statement.text)):
            if csv_row["Type"] != "Commission":
                continue
            assert (
                bool(csv_row["Approved Amount INR"] not in {"", "Not recorded"})
                is approved
            )
            assert bool(csv_row["Disbursed Amount INR"]) is disbursed
            basis_visible = (
                approved
                if csv_row["Calculation Basis"] == "Approved Amount"
                else disbursed
            )
            assert bool(csv_row["Calculation Amount INR"]) is basis_visible
    historical = await request(
        client,
        "get",
        "/referral-partners/me/commission-entries",
        app["partner_headers"],
    )
    assert len(historical) == 2
    assert all(("base_amount" in row) is (approved and disbursed) for row in historical)
    dashboard = await request(
        client, "get", "/referral-partners/me/dashboard", app["partner_headers"]
    )
    assert "commission_pending" in dashboard
    referrals = await request(
        client, "get", "/referral-partners/me/referrals", app["partner_headers"]
    )
    assert len(referrals) == 2
    return rows


async def test_global_defaults_combinations_exceptions_security_and_immutable_finance(
    client, mock_db, owner_headers, global_world
):
    apps = global_world["apps"]
    original = {
        name: await mock_db[name].find({}).to_list(None)
        for name in [
            "applications",
            "application_workflows",
            "daily_follow_ups",
            "commission_entries",
        ]
    }
    state = await request(client, "get", ENDPOINT, owner_headers)
    assert state == {
        "version": 0,
        "customer": normalized_policy(None),
        "partner": normalized_policy(None),
    }
    legacy = await request(
        client,
        "get",
        f"/applications/{apps[0]['id']}/customer-financial-visibility",
        owner_headers,
    )
    assert (
        legacy["show_approved_amount"] is False
        and legacy["show_disbursed_amount"] is True
    )
    assert (
        legacy["approved_amount"] == apps[0]["approved"]
        and legacy["disbursed_amount"] == apps[0]["disbursed"]
    )
    for app in apps[::2]:
        await customer_check(client, app, False, True)
        await partner_check(client, app, False, True)
    for approved, disbursed in [
        (False, True),
        (True, True),
        (True, False),
        (False, False),
    ]:
        state["customer"].update(
            show_approved_amount=approved, show_disbursed_amount=disbursed
        )
        state["partner"].update(
            show_approved_amount=not approved, show_disbursed_amount=not disbursed
        )
        state = await save(client, owner_headers, state)
        for app in apps[::2]:
            await customer_check(client, app, approved, disbursed)
            await partner_check(client, app, not approved, not disbursed)
        await customer_check(client, apps[1], approved, disbursed)
    # A then A+B then B, disable, re-enable: both portals independently.
    for kind, field in [("customer", "customer_id"), ("partner", "partner")]:
        ids = [
            apps[index][field] if kind == "customer" else apps[index][field]["id"]
            for index in [0, 2]
        ]
        state["customer"] = normalized_policy(None)
        state["partner"] = normalized_policy(None)
        for enabled, selected in [
            (True, ids[:1]),
            (True, ids),
            (True, ids[1:]),
            (False, ids[1:]),
            (True, ids[1:]),
        ]:
            state[kind].update(selected_enabled=enabled, selected_ids=selected)
            state = await save(client, owner_headers, state)
            assert state[kind]["selected_ids"] == selected
            for index in range(4):
                app = apps[index * 2]
                selected_id = (
                    app["customer_id"] if kind == "customer" else app["partner"]["id"]
                )
                allowed = enabled and selected_id in selected
                await customer_check(
                    client, app, allowed if kind == "customer" else False, True
                )
                await partner_check(
                    client, app, allowed if kind == "partner" else False, True
                )
    # Exceptions grant both even when both global switches are off.
    for kind in ["customer", "partner"]:
        state[kind].update(
            show_approved_amount=False,
            show_disbursed_amount=False,
            selected_enabled=True,
            selected_ids=[
                apps[0]["customer_id"]
                if kind == "customer"
                else apps[0]["partner"]["id"]
            ],
        )
    state = await save(client, owner_headers, state)
    for app in apps[:2]:
        await customer_check(client, app, True, True)
    for app in apps[::2]:
        await partner_check(client, app, app is apps[0], app is apps[0])
    for headers in [
        apps[0]["customer_headers"],
        apps[0]["partner_headers"],
        global_world["employee"],
    ]:
        assert (
            await client.get("/api/v1" + ENDPOINT, headers=headers)
        ).status_code == 403
        assert (
            await client.put("/api/v1" + ENDPOINT, headers=headers, json=state)
        ).status_code == 403
        assert (
            await client.get(
                "/api/v1" + ENDPOINT + "/options?kind=customer", headers=headers
            )
        ).status_code == 403
    for headers in [apps[2]["customer_headers"], apps[2]["partner_headers"]]:
        own = await request(
            client,
            "get",
            f"/portal-financial-visibility?customer_id={apps[0]['customer_id']}&partner_id={apps[0]['partner']['id']}",
            headers,
        )
        assert own == {"show_approved_amount": False, "show_disbursed_amount": False}
    foreign = await client.get(
        f"/api/v1/applications/{apps[2]['id']}", headers=apps[0]["customer_headers"]
    )
    assert foreign.status_code in {403, 404}
    foreign_ledger = (await partner_check(client, apps[2], False, False))[0]
    assert (
        await client.get(
            f"/api/v1/referral-partners/me/ledger/{foreign_ledger['id']}/statement",
            headers=apps[0]["partner_headers"],
        )
    ).status_code == 404
    invalid = copy.deepcopy(state)
    invalid["customer"]["selected_ids"] = [str(ObjectId())]
    assert (
        await client.put("/api/v1" + ENDPOINT, headers=owner_headers, json=invalid)
    ).status_code == 422
    # Two simultaneous Owner writes cannot both commit the same version.
    outcomes = await asyncio.gather(
        *(
            client.put("/api/v1" + ENDPOINT, headers=owner_headers, json=state)
            for _ in range(2)
        )
    )
    assert sorted(response.status_code for response in outcomes) == [200, 409]
    for kind, term in [
        ("customer", "Global Customer A"),
        ("customer", apps[0]["mobile"]),
        ("customer", apps[0]["application_code"]),
        ("partner", "Global Partner A"),
    ]:
        options = await request(
            client,
            "get",
            ENDPOINT + f"/options?kind={kind}&search={term}",
            owner_headers,
        )
        assert len(options) == 1
    # Obsolete application controls cannot override global policy.
    assert (
        await client.put(
            f"/api/v1/applications/{apps[0]['id']}/customer-financial-visibility",
            headers=owner_headers,
            json={
                "version": 1,
                "show_approved_amount": True,
                "show_disbursed_amount": True,
            },
        )
    ).status_code == 409
    session = await request(
        client,
        "post",
        "/auth/pin/login",
        {},
        {"mobile": apps[0]["mobile"], "pin": "1998"},
    )
    await request(
        client,
        "post",
        "/auth/logout",
        {"Authorization": "Bearer " + session["access_token"]},
        {"refresh_token": session["refresh_token"], "reason": "manual"},
    )
    fresh = await request(
        client,
        "post",
        "/auth/pin/login",
        {},
        {"mobile": apps[0]["mobile"], "pin": "1998"},
    )
    effective = await request(
        client,
        "get",
        "/portal-financial-visibility",
        {"Authorization": "Bearer " + fresh["access_token"]},
    )
    assert effective == {"show_approved_amount": True, "show_disbursed_amount": True}
    for name, rows in original.items():
        assert await mock_db[name].find({}).to_list(None) == rows


def test_malformed_settings_are_fail_closed_and_defaults_are_defined():
    assert normalized_policy(None) == {
        "show_approved_amount": False,
        "show_disbursed_amount": True,
        "selected_enabled": False,
        "selected_ids": [],
    }
    policy = normalized_policy(
        {
            "show_approved_amount": "true",
            "show_disbursed_amount": "true",
            "selected_enabled": 1,
            "selected_ids": [None, "broken", {}, str(ObjectId())],
        }
    )
    assert (
        not policy["show_approved_amount"]
        and not policy["show_disbursed_amount"]
        and not policy["selected_enabled"]
    )
    assert len(policy["selected_ids"]) == 1


async def test_malformed_legacy_settings_owner_repair_and_database_isolation(
    client, mock_db, owner_headers
):
    from app.features.customer.financial_visibility import configuration

    await mock_db.company_settings.insert_one(
        {
            "singleton_key": "default",
            "company_name": "Synthetic policy fixture",
            "is_deleted": False,
            "version": 1,
            "financial_visibility": "invalid legacy data",
            "financial_visibility_version": "invalid",
            "primary_color": "#FF7A00",
        }
    )
    state = await request(client, "get", ENDPOINT, owner_headers)
    assert state["version"] == 0 and state["customer"] == normalized_policy(None)
    state["customer"]["show_approved_amount"] = True
    saved = await request(client, "put", ENDPOINT, owner_headers, state)
    assert saved["version"] == 1 and saved["customer"]["show_approved_amount"] is True
    public = await request(client, "get", "/company-settings", owner_headers)
    assert (
        "financial_visibility" not in public
        and "financial_visibility_version" not in public
    )
    await request(
        client,
        "patch",
        "/company-settings",
        owner_headers,
        {"company_name": "Synthetic policy fixture"},
    )
    assert await request(client, "get", ENDPOINT, owner_headers) == saved
    attempt = await client.patch(
        "/api/v1/company-settings",
        headers=owner_headers,
        json={"financial_visibility": {"customer": {"show_approved_amount": False}}},
    )
    assert attempt.status_code in {200, 422}
    assert await request(client, "get", ENDPOINT, owner_headers) == saved
    row = await mock_db.company_settings.find_one({"singleton_key": "default"})
    assert (
        row["primary_color"] == "#FF7A00"
        and row["company_name"] == "Synthetic policy fixture"
    )
    audit = await mock_db.audit_logs.find_one(
        {"event_type": "global_financial_visibility_updated"}
    )
    assert audit["metadata"]["after"]["version"] == 1
    # The existing deployment boundary is a separate database per company.
    other = mock_db.client["afs_global_visibility_other_fixture"]
    assert (await configuration(other))["customer"] == normalized_policy(None)
    # A previously selected identity can later disappear or enter Bin. Its saved
    # ID must survive disabling, without granting access or blocking Partner edits.
    missing = str(ObjectId())
    await mock_db.company_settings.update_one(
        {"singleton_key": "default"},
        {
            "$set": {
                "financial_visibility.customer.selected_ids": [missing],
                "financial_visibility.customer.selected_enabled": True,
            }
        },
    )
    state = await request(client, "get", ENDPOINT, owner_headers)
    state["customer"].update(show_approved_amount=False, selected_enabled=False)
    state["partner"]["show_approved_amount"] = True
    saved = await request(client, "put", ENDPOINT, owner_headers, state)
    assert saved["customer"]["selected_ids"] == [missing]
    assert saved["partner"]["show_approved_amount"] is True
    saved["customer"]["selected_enabled"] = True
    await request(client, "put", ENDPOINT, owner_headers, saved)
    from app.features.customer.financial_visibility import effective_visibility

    assert await effective_visibility(mock_db, "customer", missing) == (False, True)


@pytest.mark.parametrize("kind", ["customer", "partner"])
@pytest.mark.parametrize(
    "approved,disbursed,enabled,selected,expected",
    [
        (False, False, False, False, (False, False)),
        (False, False, False, True, (False, False)),
        (False, False, True, False, (False, False)),
        (False, False, True, True, (True, True)),
        (False, True, False, False, (False, True)),
        (False, True, False, True, (False, True)),
        (False, True, True, False, (False, True)),
        (False, True, True, True, (True, True)),
        (True, False, False, False, (True, False)),
        (True, False, False, True, (True, False)),
        (True, False, True, False, (True, False)),
        (True, False, True, True, (True, True)),
        (True, True, False, False, (True, True)),
        (True, True, False, True, (True, True)),
        (True, True, True, False, (True, True)),
        (True, True, True, True, (True, True)),
    ],
)
async def test_complete_visibility_truth_table(
    kind, approved, disbursed, enabled, selected, expected
):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.features.customer.financial_visibility import effective_visibility

    identity = str(ObjectId())
    policy = {
        "show_approved_amount": approved,
        "show_disbursed_amount": disbursed,
        "selected_enabled": enabled,
        "selected_ids": [identity] if selected else [],
    }
    # Opposite policies in the other portal cannot influence this result.
    other_kind = "partner" if kind == "customer" else "customer"
    raw = {
        "financial_visibility": {
            kind: policy,
            other_kind: {
                "show_approved_amount": not approved,
                "show_disbursed_amount": not disbursed,
                "selected_enabled": True,
                "selected_ids": [identity],
            },
        }
    }
    db = SimpleNamespace(
        company_settings=SimpleNamespace(find_one=AsyncMock(return_value=raw)),
        customers=SimpleNamespace(
            find_one=AsyncMock(return_value={"_id": ObjectId(identity)})
        ),
        referral_partners=SimpleNamespace(
            find_one=AsyncMock(return_value={"_id": ObjectId(identity)})
        ),
    )
    assert await effective_visibility(db, kind, identity) == expected


@pytest.mark.parametrize("kind", ["customer", "partner"])
async def test_missing_or_deleted_selected_identity_never_grants_exception(kind):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from app.features.customer.financial_visibility import effective_visibility

    identity = str(ObjectId())
    raw = {
        "financial_visibility": {
            kind: {"selected_enabled": True, "selected_ids": [identity]}
        }
    }
    db = SimpleNamespace(
        company_settings=SimpleNamespace(find_one=AsyncMock(return_value=raw)),
        customers=SimpleNamespace(find_one=AsyncMock(return_value=None)),
        referral_partners=SimpleNamespace(find_one=AsyncMock(return_value=None)),
    )
    assert await effective_visibility(db, kind, identity) == (False, True)
