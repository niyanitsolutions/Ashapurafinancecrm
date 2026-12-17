"""Three real Partners, nine canonical applications and customer privacy boundaries."""

import csv
import io

import pytest
from app.features.customer.models import RequiredDocumentDefinition
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.features.system_settings.models import DocumentType
from app.utils.datetime import to_ist, utc_now
from bson import ObjectId
from test_customer import _seed_product_and_form
from test_daily_simple_entry import follow
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_finance import rule
from test_partner_kyc import private_store as store_fixture
from test_partner_referrals import manual_draft, setup_referral, upload_pan
from test_referral_partner_management import _create_and_approve_partner
from test_unified_operations import seed_team
from test_workflow import _login, _seed_workflow_definitions

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture


async def request(client, method, path, headers, body=None):
    response = await getattr(client, method)(
        "/api/v1" + path,
        headers=headers,
        **({"json": body} if body is not None else {}),
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def loan_progress(
    client, headers, app, *, approved, disbursed=None, reject=False, stop=False
):
    aid = app["id"]
    await request(
        client,
        "post",
        f"/leads/document-collection/applications/{aid}/move-to-loan-management",
        headers,
        {},
    )
    # The move response is not a second application; lookup uses the original ID.
    cases = await request(client, "get", "/loan-cases", headers)
    cid = next(item["id"] for item in cases if item["application_id"] == aid)
    await request(
        client, "post", f"/loan-cases/{cid}/new-customer-details", headers, {}
    )
    if reject:
        await request(
            client,
            "patch",
            f"/loan-cases/{cid}/status",
            headers,
            {"status": "rejected", "remarks": "Synthetic rejection"},
        )
        return cid
    offer = await request(
        client,
        "post",
        f"/loan-cases/{cid}/bank-offers",
        headers,
        {
            "bank_name": "Synthetic Bank",
            "decision": "approved",
            "approved_amount": approved,
            "emi_per_month": 5000,
        },
    )
    await request(
        client, "post", f"/loan-cases/{cid}/bank-offers/{offer['id']}/select", headers
    )
    await request(
        client, "post", f"/loan-cases/{cid}/offer-acceptance/confirm", headers
    )
    if stop:
        return cid
    await request(client, "post", f"/loan-cases/{cid}/documents/verify", headers)
    await request(
        client,
        "post",
        f"/loan-cases/{cid}/rv-ov-ref",
        headers,
        {
            "rv_ov_ref_type": "Residence Verification",
            "rv_ov_ref_status": "completed",
            "rv_ov_ref_date": utc_now().isoformat(),
            "rv_ov_ref_verified_by": "Synthetic Field Agent",
            "rv_ov_ref_result": "positive",
            "rv_ov_ref_remarks": "Synthetic verification",
        },
    )
    await request(
        client,
        "post",
        f"/loan-cases/{cid}/esign-nach-kyc",
        headers,
        {"esign_completed": True, "nach_completed": True, "kyc_completed": True},
    )
    await request(
        client,
        "post",
        f"/loan-cases/{cid}/final-evaluation",
        headers,
        {"remarks": "Synthetic approval", "decision": "approved"},
    )
    if disbursed:
        await request(
            client,
            "post",
            f"/loan-cases/{cid}/disburse",
            headers,
            {
                "disbursed_amount": disbursed,
                "disbursed_reference": "SYNC-" + app["application_code"],
            },
        )
    return cid


@pytest.fixture
async def sync_world(client, mock_db, owner_headers, private_store, monkeypatch):
    first, first_headers, personal = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    business = await _seed_product_and_form(mock_db)
    for product, name in [(personal, "Personal Loan"), (business, "Business Loan")]:
        await mock_db.loan_products.update_one(
            {"_id": ObjectId(product["product_id"])}, {"$set": {"name": name}}
        )
        optional = str(
            (
                await mock_db.document_types.insert_one(
                    DocumentType(name=f"Optional {name}").model_dump(exclude={"id"})
                )
            ).inserted_id
        )
        hidden = str(
            (
                await mock_db.document_types.insert_one(
                    DocumentType(name=f"Hidden {name}").model_dump(exclude={"id"})
                )
            ).inserted_id
        )
        await mock_db.application_form_definitions.update_one(
            {"product_id": product["product_id"]},
            {
                "$push": {
                    "required_documents": {
                        "$each": [
                            RequiredDocumentDefinition(
                                document_type_id=optional, required=False
                            ).model_dump(),
                            RequiredDocumentDefinition(
                                document_type_id=hidden, hidden=True
                            ).model_dump(),
                        ]
                    }
                }
            },
        )
    second, second_headers = await _create_and_approve_partner(
        client, mock_db, owner_headers, mobile="9700099102"
    )
    third, third_headers = await _create_and_approve_partner(
        client, mock_db, owner_headers, mobile="9700099103"
    )
    partners = [
        (first, first_headers),
        (second, second_headers),
        (third, third_headers),
    ]
    for index, (partner, headers) in enumerate(partners):
        await mock_db.referral_partners.update_one(
            {"_id": ObjectId(partner["id"])},
            {"$set": {"full_name": f"Sync Partner P{index + 1}"}},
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
        for product, rate in [(personal, str(index + 1)), (business, str(index + 2))]:
            response, _ = await rule(
                client,
                owner_headers,
                partner_id=partner["id"],
                product_id=product["product_id"],
                label=f"P{index + 1} {product['product_id'] == personal['product_id'] and 'Personal' or 'Business'} Loan contract",
                rate_or_amount=rate,
                amount_basis="approved_amount"
                if product == business
                else "disbursed_amount",
            )
            assert response.status_code == 200, response.text
    await mock_db.workflow_definitions.delete_many({})
    await _seed_workflow_definitions(mock_db)
    owner, team = await seed_team(mock_db)
    await AutoAssignment(mock_db).save(
        AssignmentSettings(enabled=True, employee_ids=[team[0][0].require_id()]), owner
    )
    employee = await _login(client, team[0][1].mobile, "InitialPass1!")
    apps = []
    for index in range(9):
        partner, headers = partners[index // 3]
        product = personal if index % 3 != 1 else business
        mobile = f"970003{index}501"
        name = f"Sync P{index // 3 + 1}-C{index % 3 + 1}"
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
        apps.append(
            {
                **app,
                "mobile": mobile,
                "name": name,
                "product": product,
                "partner": partner,
                "partner_headers": headers,
                "document_id": document["id"],
            }
        )
    collection = await request(
        client, "get", "/leads/document-collection/grouped?page_size=200", employee
    )
    assert collection["total"] == 9
    bank = await request(
        client,
        "post",
        "/daily-operations/bank-options",
        employee,
        {"name": "Synthetic Bank"},
    )
    for index in (0, 3, 7):
        app = apps[index]
        row = await request(
            client,
            "post",
            "/daily-operations/move-to-daily-update",
            employee,
            {"entity": "application", "record_id": app["id"]},
        )
        today = to_ist(utc_now()).date().isoformat()
        body = follow(
            date=today,
            remarks_date=today,
            customer_name=app["name"],
            customer_number=app["mobile"],
            loan_type="Personal Loan",
            bank="",
            banks=[{"option_id": bank["id"]}],
            version=row["version"],
            status="FOLLOW UP PENDING",
            due_date=today,
        )
        if index != 7:
            approved, disbursed = (200000, 198000) if index == 0 else (500000, 480000)
            body.update(
                status="DISBURSE",
                due_date=None,
                approved_amount=approved,
                disbursed_amount=disbursed,
                approved_bank_name="Synthetic Bank",
                disbursed_at=today,
                topup_enabled=False,
                topup_period="no",
            )
        await request(
            client, "patch", f"/daily-operations/follow-ups/{row['id']}", employee, body
        )
    apps[1]["case_id"] = await loan_progress(
        client, employee, apps[1], approved=300000, disbursed=275000
    )
    apps[4]["case_id"] = await loan_progress(client, employee, apps[4], approved=350000)
    apps[6]["case_id"] = await loan_progress(
        client, employee, apps[6], approved=400000, reject=True
    )
    apps[8]["case_id"] = await loan_progress(
        client, employee, apps[8], approved=600000, stop=True
    )
    return {
        "apps": apps,
        "partners": partners,
        "employee": employee,
        "personal": personal,
        "business": business,
    }


async def test_nine_portals_sync_and_four_independent_visibility_combinations(
    client, mock_db, owner_headers, sync_world
):
    apps = sync_world["apps"]
    statuses = [
        "disbursed",
        "disbursed",
        "document_collection",
        "disbursed",
        "approved",
        "document_collection",
        "rejected",
        "follow_up_pending",
        "additional_documents",
    ]
    original_ledgers = await mock_db.commission_entries.find({}).to_list(None)
    assert len(original_ledgers) == 3
    for index, earned, basis in [
        (0, 198000, "disbursed_amount"),
        (1, 600000, "approved_amount"),
        (3, 960000, "disbursed_amount"),
    ]:
        app = apps[index]
        case = await mock_db.application_workflows.find_one(
            {"application_id": app["id"]}
        )
        ledger = next(
            row for row in original_ledgers if row["case_id"] == str(case["_id"])
        )
        assert ledger["partner_id"] == app["partner"]["id"]
        assert ledger["earned_minor"] == earned
        assert len(ledger["postings"]) == 1
        assert ledger["postings"][0]["amount_basis"] == basis
    for app, expected in zip(apps, statuses, strict=True):
        auth = await request(
            client,
            "post",
            "/auth/pin/login",
            {},
            {"mobile": app["mobile"], "pin": "1998"},
        )
        headers = {"Authorization": "Bearer " + auth["access_token"]}
        app["customer_headers"] = headers
        dashboard = await request(client, "get", "/customers/me/dashboard", headers)
        detail = await request(client, "get", f"/applications/{app['id']}", headers)
        assert dashboard["processing_status"] == detail["processing_status"] == expected
        assert dashboard["pending_documents_count"] == 0
        assert "approved_amount" not in dashboard
        assert ("disbursed_amount" in detail) is (expected == "disbursed")
        listed = await request(client, "get", "/applications/me", headers)
        assert listed[0]["processing_status"] == expected
        refs = await request(
            client, "get", "/referral-partners/me/referrals", app["partner_headers"]
        )
        assert (
            next(item for item in refs if item["id"] == app["id"])["application_status"]
            == expected
        )
        timeline = await request(
            client, "get", f"/applications/{app['id']}/timeline", headers
        )
        assert timeline
    for index, expected in [
        (0, (200000, 198000)),
        (1, (300000, 275000)),
        (3, (500000, 480000)),
    ]:
        app = apps[index]
        endpoint = "/company-settings/financial-visibility"
        for approved_on, disbursed_on in [
            (True, True),
            (True, False),
            (False, True),
            (False, False),
        ]:
            state = await request(client, "get", endpoint, owner_headers)
            await request(
                client,
                "put",
                endpoint,
                owner_headers,
                {
                    "version": state["version"],
                    "customer": {
                        **state["customer"],
                        "show_approved_amount": approved_on,
                        "show_disbursed_amount": disbursed_on,
                    },
                    "partner": state["partner"],
                },
            )
            for path in [
                "/customers/me/dashboard",
                "/applications/me",
                f"/applications/{app['id']}",
            ]:
                result = await request(client, "get", path, app["customer_headers"])
                result = result[0] if isinstance(result, list) else result
                assert ("approved_amount" in result) is approved_on
                assert ("disbursed_amount" in result) is disbursed_on
                if approved_on:
                    assert result["approved_amount"] == expected[0]
                if disbursed_on:
                    assert result["disbursed_amount"] == expected[1]
                assert (
                    result["processing_status"] == "disbursed"
                    and result["disbursed_at"]
                )
            cases = await request(
                client, "get", "/loan-cases/mine", app["customer_headers"]
            )
            if app.get("case_id"):
                case = next(
                    item for item in cases if item["application_id"] == app["id"]
                )
                own_case = await request(
                    client,
                    "get",
                    f"/loan-cases/mine/{case['id']}",
                    app["customer_headers"],
                )
                assert ("approved_amount" in own_case) is approved_on
                assert ("disbursed_amount" in own_case["loan_details"]) is disbursed_on
                assert ("offered_amount" in own_case["loan_details"]) is approved_on
                offers = await request(
                    client,
                    "get",
                    f"/loan-cases/mine/{case['id']}/bank-offers",
                    app["customer_headers"],
                )
                assert all(
                    ("approved_amount" in offer) is approved_on for offer in offers
                )
            else:
                assert (
                    cases == []
                )  # Existing Loan Management visibility gate remains intact.
                hidden_case = await mock_db.application_workflows.find_one(
                    {"application_id": app["id"]}
                )
                assert (
                    await client.get(
                        f"/api/v1/loan-cases/mine/{hidden_case['_id']}",
                        headers=app["customer_headers"],
                    )
                ).status_code == 404
    assert await mock_db.commission_entries.find({}).to_list(None) == original_ledgers
    assert await mock_db.applications.count_documents({}) == 9
    for index, app in enumerate(apps):
        foreign = apps[(index + 3) % 9]
        assert (
            await client.get(
                f"/api/v1/applications/{foreign['id']}", headers=app["customer_headers"]
            )
        ).status_code in {403, 404}
        assert (
            await client.get(
                f"/api/v1/referral-partners/me/referrals/{foreign['id']}",
                headers=app["partner_headers"],
            )
        ).status_code == 404
        for headers in [
            app["customer_headers"],
            app["partner_headers"],
            sync_world["employee"],
        ]:
            endpoint = f"/api/v1/applications/{app['id']}/customer-financial-visibility"
            assert (
                await client.put(
                    endpoint,
                    headers=headers,
                    json={
                        "version": 1,
                        "show_approved_amount": True,
                        "show_disbursed_amount": True,
                    },
                )
            ).status_code == 403
    for partner, headers in sync_world["partners"]:
        ledger = await request(client, "get", "/referral-partners/me/ledger", headers)
        for entry in ledger:
            original = next(
                item for item in original_ledgers if str(item["_id"]) == entry["id"]
            )
            assert entry["application_code"].startswith("AFS-APP-") and entry[
                "partner_name"
            ].startswith("Sync Partner")
            statement = await client.get(
                f"/api/v1/referral-partners/me/ledger/{entry['id']}/statement",
                headers=headers,
            )
            assert statement.status_code == 200
            assert (
                str(original["_id"]) not in statement.text
                and original["case_id"] not in statement.text
            )
            assert next(iter(csv.reader(io.StringIO(statement.text))))[0] == "Customer"
    # A stale Owner form cannot overwrite a newer global policy or create an audit.
    endpoint = "/company-settings/financial-visibility"
    state = await request(client, "get", endpoint, owner_headers)
    audit_count = await mock_db.audit_logs.count_documents(
        {"event_type": "global_financial_visibility_updated"}
    )
    stale = await client.put(
        "/api/v1" + endpoint,
        headers=owner_headers,
        json={**state, "version": state["version"] - 1},
    )
    assert stale.status_code == 409
    assert (
        await mock_db.audit_logs.count_documents(
            {"event_type": "global_financial_visibility_updated"}
        )
        == audit_count
    )

    # Current required-document rejection and replacement use the real upload API.
    from test_customer_documents import _upload

    app = apps[2]
    await request(
        client,
        "patch",
        f"/applications/{app['id']}/documents/{app['document_id']}/reject",
        sync_world["employee"],
        {"reason": "Synthetic unreadable image"},
    )
    dash = await request(
        client, "get", "/customers/me/dashboard", app["customer_headers"]
    )
    assert dash["pending_documents_count"] == 1
    uploaded = await _upload(
        client,
        app["id"],
        app["product"]["document_type_id"],
        app["customer_headers"],
        file_name="replacement.png",
        content_type="image/png",
    )
    assert uploaded.status_code == 200, uploaded.text
    current = uploaded.json()["data"]
    assert current["replaces_document_id"] == app["document_id"]
    await request(
        client,
        "patch",
        f"/applications/{app['id']}/documents/{current['id']}/verify",
        sync_world["employee"],
    )
    dash = await request(
        client, "get", "/customers/me/dashboard", app["customer_headers"]
    )
    assert dash["pending_documents_count"] == 0

    # Named additional requests retain their existing dedicated upload workflow.
    app = apps[8]
    cid = app["case_id"]
    doc = await request(
        client,
        "post",
        f"/loan-cases/{cid}/additional-documents",
        sync_world["employee"],
        {"name": "Synthetic Salary Revision Letter"},
    )
    dash = await request(
        client, "get", "/customers/me/dashboard", app["customer_headers"]
    )
    assert dash["additional_documents_count"] == dash["pending_documents_count"] == 1
    assert dash["additional_documents_case_id"] == cid
    path = f"/loan-cases/mine/{cid}/additional-documents/{doc['id']}"
    upload = await request(
        client,
        "post",
        path + "/upload-url",
        app["customer_headers"],
        {"file_name": "letter.pdf"},
    )
    await request(
        client,
        "post",
        path + "/confirm",
        app["customer_headers"],
        {"file_name": "letter.pdf", "s3_key": upload["s3_key"]},
    )
    await request(
        client,
        "post",
        f"/loan-cases/{cid}/additional-documents/{doc['id']}/reject",
        sync_world["employee"],
        {"reason": "Synthetic unclear letter"},
    )
    assert (
        await request(client, "get", "/customers/me/dashboard", app["customer_headers"])
    )["pending_documents_count"] == 1
    await request(
        client,
        "post",
        f"/loan-cases/{cid}/additional-documents/{doc['id']}/verify",
        sync_world["employee"],
    )
    assert (
        await request(client, "get", "/customers/me/dashboard", app["customer_headers"])
    )["pending_documents_count"] == 0

    # Staff-requested optional and ad-hoc types appear in the effective checklist,
    # while the saved Product Schema remains unchanged.
    schema = await mock_db.application_form_definitions.find_one(
        {"product_id": app["product"]["product_id"]}
    )
    optional = next(
        item["document_type_id"]
        for item in schema["required_documents"]
        if not item["required"] and not item["hidden"]
    )
    adhoc = str(
        (
            await mock_db.document_types.insert_one(
                DocumentType(name="Synthetic Requested Address Proof").model_dump(
                    exclude={"id"}
                )
            )
        ).inserted_id
    )
    await request(
        client,
        "post",
        f"/loan-cases/{cid}/documents/request",
        sync_world["employee"],
        {"document_type_ids": [optional, adhoc]},
    )
    effective = await request(
        client,
        "get",
        f"/applications/{app['id']}/form-definition",
        app["customer_headers"],
    )
    by_type = {
        item["document_type_id"]: item for item in effective["required_documents"]
    }
    assert by_type[optional]["required"] and by_type[adhoc]["required"]
    assert (
        await request(client, "get", "/customers/me/dashboard", app["customer_headers"])
    )["pending_documents_count"] == 2
    for type_id in [optional, adhoc]:
        uploaded = await _upload(
            client,
            app["id"],
            type_id,
            app["customer_headers"],
            file_name="requested.png",
            content_type="image/png",
        )
        assert uploaded.status_code == 200, uploaded.text
        await request(
            client,
            "patch",
            f"/applications/{app['id']}/documents/{uploaded.json()['data']['id']}/verify",
            sync_world["employee"],
        )
    await request(
        client, "post", f"/loan-cases/{cid}/documents/verify", sync_world["employee"]
    )
    assert (
        await request(client, "get", "/customers/me/dashboard", app["customer_headers"])
    )["pending_documents_count"] == 0
    assert (
        await mock_db.application_form_definitions.find_one({"_id": schema["_id"]})
        == schema
    )

    # Historical reference lookup is read-only and never substitutes a new rule.
    from app.features.referral_partner_management.finance import PartnerFinance

    original = original_ledgers[0]
    case = await mock_db.application_workflows.find_one(
        {"_id": ObjectId(original["case_id"])}
    )
    application = await mock_db.applications.find_one(
        {"_id": ObjectId(case["application_id"])}
    )
    historical = {
        **original,
        "postings": [{**original["postings"][0], "rule_id": str(ObjectId())}],
    }
    unresolved = {**application, "customer_id": str(ObjectId())}
    display = await PartnerFinance(mock_db).display_context(historical, unresolved)
    assert display["customer_name"] == "Customer record unavailable"
    assert display["postings"][0]["rule_name"] == "Rule record unavailable"
    assert (
        display["postings"][0]["amount_minor"]
        == original["postings"][0]["amount_minor"]
    )
    assert await mock_db.commission_entries.find({}).to_list(None) == original_ledgers


def test_legacy_flags_and_partial_front_back_documents_are_safe():
    from types import SimpleNamespace

    from app.features.customer.models import Application
    from app.features.customer.portal_projection import document_state

    base = {
        "application_code": "AFS-APP-TEST",
        "user_id": str(ObjectId()),
        "customer_id": str(ObjectId()),
        "product_category": "loan",
        "product_id": str(ObjectId()),
        "form_definition_id": str(ObjectId()),
    }
    for value in [None, False, "true", "false", 1, 0]:
        model = Application.model_validate(
            {**base, "show_approved_amount_to_customer": value}
        )
        assert model.show_approved_amount_to_customer is False
    assert Application.model_validate(base).show_disbursed_amount_to_customer is False
    assert (
        Application.model_validate(
            {**base, "show_approved_amount_to_customer": True}
        ).show_approved_amount_to_customer
        is True
    )
    requirement = RequiredDocumentDefinition(
        document_type_id="frontback", front_back_upload=True
    )
    front = SimpleNamespace(
        document_type_id="frontback",
        side="front",
        document_status="uploaded",
        verification_status="verified",
    )
    assert document_state(requirement, [front]) == (False, "pending")
    back = SimpleNamespace(
        document_type_id="frontback",
        side="back",
        document_status="uploaded",
        verification_status="verified",
    )
    assert document_state(requirement, [front, back]) == (True, "verified")
