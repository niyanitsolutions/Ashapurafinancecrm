"""End-to-end tests for Module 7 (Referral Partner Portal): Owner-creates ->
initial-password login -> Owner-approval-gate lifecycle, Add Lead / View Submitted
Leads with the external (never-internal) status mapping and the "editable until
processing starts" edit cutoff (docs/decisions/DECISIONS.md), Commission Rules (Owner,
percentage/flat, product+partner scoping), and the Commission Ledger — including the
"snapshot, never recompute" guarantee: editing a CommissionRule after an entry exists
must never change that entry's stored amount.
"""

import pytest
from bson import ObjectId
from test_partner_kyc import approve_existing_partner_kyc, private_store  # noqa: F401

from app.features.auth.models import ACCOUNT_STATUS_ACTIVE
from app.features.customer.models import Application
from app.features.leads.models import Lead
from app.features.referral_partner_management.models import ReferralLead
from app.features.system_settings.models import LeadSource, LoanProduct
from app.features.workflow_engine.constants import CaseType, LoanStatus
from app.features.workflow_engine.models import ApplicationWorkflow, LoanCaseDetails
from app.security.password import verify_password
from app.worker.tasks.referral_partner import check_commission_triggers


@pytest.fixture(autouse=True)
def partner_kyc_storage(private_store):
    return private_store


def _account_payload(**updates):
    return {
        "full_name": "New Partner", "mobile": "9700000200", "email": "partner@example.com",
        "initial_password": "PartnerPass1!", "confirm_password": "PartnerPass1!", **updates,
    }


async def test_owner_creates_password_account_without_otp(client, mock_db, owner_headers, monkeypatch):
    from app.features.auth.service import AuthService

    async def no_otp(*args, **kwargs):
        raise AssertionError("Partner creation must not issue an OTP")

    monkeypatch.setattr(AuthService, "send_otp", no_otp)
    response = await client.post("/api/v1/referral-partners", json=_account_payload(), headers=owner_headers)
    assert response.status_code == 200, response.text
    partner = response.json()["data"]
    assert partner["approval_status"] == "pending_approval"
    user = await mock_db.users.find_one({"mobile": "9700000200"})
    assert verify_password("PartnerPass1!", user["password_hash"])
    assert user["status"] == ACCOUNT_STATUS_ACTIVE
    assert user["role"] == "referral_partner"
    assert not user["is_mobile_verified"]
    assert not user["must_change_password"]
    assert "PartnerPass1!" not in repr(await mock_db.audit_logs.find({}).to_list(None))
    assert "PartnerPass1!" not in response.text
    assert "password_hash" not in response.text
    assert await mock_db.audit_logs.count_documents({"metadata.partner_id": partner["id"]}) == 1
    headers = await _login(client, "9700000200", "PartnerPass1!")
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 200


async def test_temporary_password_change_and_partner_recovery(client, mock_db, owner_headers):
    response = await client.post("/api/v1/referral-partners", json=_account_payload(temporary_password=True), headers=owner_headers)
    assert response.status_code == 200, response.text
    login = await client.post("/api/v1/auth/login", json={"mobile": "9700000200", "password": "PartnerPass1!"})
    assert login.status_code == 200, login.text
    assert login.json()["data"]["must_change_password"] is True
    headers = {"Authorization": f"Bearer {login.json()['data']['access_token']}"}
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 403
    before = await mock_db.users.find_one({"mobile": "9700000200"})
    rejected = await client.post("/api/v1/auth/change-password", json={"current_password": "PartnerPass1!", "new_password": "PartnerPass1!"}, headers=headers)
    assert rejected.status_code == 422, rejected.text
    assert rejected.json()["error"]["code"] == "validation_error"
    assert rejected.json()["error"]["message"] == "New password must differ from your current password."
    assert await mock_db.users.find_one({"mobile": "9700000200"}) == before
    assert before["must_change_password"] is True
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 403
    change = await client.post("/api/v1/auth/change-password", json={"current_password": "PartnerPass1!", "new_password": "ChangedPass2!"}, headers=headers)
    assert change.status_code == 200, change.text
    user = await mock_db.users.find_one({"mobile": "9700000200"})
    assert user["password_hash"] != before["password_hash"]
    assert verify_password("ChangedPass2!", user["password_hash"])
    assert not verify_password("PartnerPass1!", user["password_hash"])
    assert not user["must_change_password"]
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 200
    forgot = await client.post("/api/v1/auth/forgot-password", json={"mobile": "9700000200"})
    assert forgot.status_code == 200, forgot.text
    otp = forgot.json()["data"]["dev_otp"]
    verified = await client.post("/api/v1/auth/verify-otp", json={"mobile": "9700000200", "otp": otp, "purpose": "forgot_password"})
    assert verified.status_code == 200, verified.text
    reset = await client.post("/api/v1/auth/reset-password", json={"otp_verified_token": verified.json()["data"]["otp_verified_token"], "new_password": "RecoveredPass3!"})
    assert reset.status_code == 200, reset.text
    await _login(client, "9700000200", "RecoveredPass3!")


@pytest.mark.parametrize("updates", [
    {"initial_password": "weak", "confirm_password": "weak"},
    {"confirm_password": "Mismatch1!"},
    {"mobile": "12345"}, {"full_name": "   "},
    {"initial_password": "Aa1!" + "é" * 35, "confirm_password": "Aa1!" + "é" * 35},
])
async def test_invalid_account_details_leave_no_identity(client, mock_db, owner_headers, updates):
    response = await client.post("/api/v1/referral-partners", json=_account_payload(**updates), headers=owner_headers)
    assert response.status_code == 422, response.text
    assert "PartnerPass1!" not in response.text
    assert await mock_db.users.count_documents({"role": "referral_partner"}) == 0
    assert await mock_db.referral_partners.count_documents({}) == 0


@pytest.mark.parametrize("role,deleted,formatted", [
    ("customer", False, False), ("employee", False, False),
    ("referral_partner", False, False), ("customer", True, False),
    ("customer", False, True),
])
async def test_existing_identity_is_never_replaced(client, mock_db, owner_headers, role, deleted, formatted):
    from app.features.auth.models import User

    user = User(mobile="9700000200", role=role, password_hash="existing-hash", is_deleted=deleted)
    doc = user.model_dump(by_alias=True, exclude={"id"})
    if formatted:
        doc["mobile"] = "+91 97000 00200"
    result = await mock_db.users.insert_one(doc)
    before = await mock_db.users.find_one({"_id": result.inserted_id})
    response = await client.post("/api/v1/referral-partners", json=_account_payload(), headers=owner_headers)
    assert response.status_code == 409, response.text
    assert await mock_db.users.find_one({"_id": result.inserted_id}) == before
    assert await mock_db.referral_partners.count_documents({}) == 0


async def test_retry_does_not_duplicate_partner_or_reset_password(client, mock_db, owner_headers):
    first = await client.post("/api/v1/referral-partners", json=_account_payload(), headers=owner_headers)
    assert first.status_code == 200, first.text
    second = await client.post("/api/v1/referral-partners", json=_account_payload(initial_password="DifferentPass2!", confirm_password="DifferentPass2!"), headers=owner_headers)
    assert second.status_code == 409, second.text
    assert await mock_db.referral_partners.count_documents({}) == 1
    await _login(client, "9700000200", "PartnerPass1!")


async def test_unauthenticated_partner_creation_denied(client):
    response = await client.post("/api/v1/referral-partners", json=_account_payload())
    assert response.status_code == 401, response.text


async def test_old_creation_payload_cannot_issue_an_invitation(client, mock_db, owner_headers):
    response = await client.post(
        "/api/v1/referral-partners", json={"full_name": "Old Invite", "mobile": "9700000800"}, headers=owner_headers,
    )
    assert response.status_code == 422, response.text
    assert await mock_db.users.count_documents({"mobile": "9700000800"}) == 0
    assert await mock_db.referral_partners.count_documents({}) == 0


async def test_existing_partner_account_and_profile_remain_unchanged(client, mock_db, owner_headers):
    from app.features.auth.models import User
    from app.features.referral_partner_management.models import ReferralPartner
    from app.security.password import hash_password

    user = User(mobile="9700000600", role="referral_partner", password_hash=hash_password("LegacyPass1!"))
    result = await mock_db.users.insert_one(user.model_dump(by_alias=True, exclude={"id"}))
    partner = ReferralPartner(
        user_id=str(result.inserted_id), mobile=user.mobile,
        full_name="Existing Partner", partner_code="AFS-REF-EXISTING", approval_status="active",
    )
    result = await mock_db.referral_partners.insert_one(partner.model_dump(by_alias=True, exclude={"id"}))
    before = await mock_db.referral_partners.find_one({"_id": result.inserted_id})
    headers = await _login(client, user.mobile, "LegacyPass1!")
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 200
    denied = await client.post("/api/v1/referral-partners", json=_account_payload(), headers=headers)
    assert denied.status_code == 403, denied.text
    conflict = await client.post("/api/v1/referral-partners", json=_account_payload(mobile=user.mobile), headers=owner_headers)
    assert conflict.status_code == 409, conflict.text
    assert await mock_db.referral_partners.find_one({"_id": result.inserted_id}) == before


async def test_creation_service_rejects_non_owner_even_without_router(mock_db):
    from app.core.exceptions import ForbiddenError
    from app.features.auth.models import User
    from app.features.referral_partner_management.schemas import CreateReferralPartnerRequest
    from app.features.referral_partner_management.service import ReferralPartnerManagementService

    actor = User(id=str(ObjectId()), mobile="9700000700", role="employee")
    with pytest.raises(ForbiddenError):
        await ReferralPartnerManagementService(mock_db).create_partner(CreateReferralPartnerRequest(**_account_payload()), actor)
    assert await mock_db.users.count_documents({}) == 0


async def _seed_referral_source_and_loan_product(mock_db) -> dict:
    source = LeadSource(name="Referral")
    source_id = (await mock_db["lead_sources"].insert_one(source.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    product = LoanProduct(name="Personal Loan")
    product_id = (await mock_db["loan_products"].insert_one(product.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    return {"source_id": str(source_id), "product_category": "loan", "product_id": str(product_id)}


async def _seed_historical_referral(mock_db, partner_id, refs, *, full_name, mobile, remarks=None):
    """Preserve legacy-history coverage without invoking the retired creation API.

    Authorized by the user on 2026-12-03; all existing read/edit/status/commission
    assertions below remain. New creation is exercised by test_partner_referrals.
    """
    lead = Lead(lead_code=f"AFS-LEAD-HIST-{mobile}", full_name=full_name, mobile=mobile,
                source_id=refs["source_id"], product_category=refs["product_category"],
                product_id=refs["product_id"], remarks=remarks)
    lead_id = (await mock_db.leads.insert_one(lead.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    mapping = ReferralLead(partner_id=partner_id, lead_id=str(lead_id))
    await mock_db.referral_leads.insert_one(mapping.model_dump(by_alias=True, exclude={"id"}))
    return str(lead_id)


async def _create_employee(client, owner_headers, master_data, mobile, email):
    payload = {
        "mobile": mobile, "initial_password": "InitialPass1!", "first_name": "Staff", "last_name": "Member", "email": email,
        "department_id": master_data["department_id"], "designation_id": master_data["designation_id"], "branch_id": master_data["branch_id"],
        "joining_date": "2026-01-15", "employment_type": "full_time",
    }
    r = await client.post("/api/v1/employees", json=payload, headers=owner_headers)
    assert r.status_code == 200, r.text
    return r.json()["data"]


async def _login(client, mobile, password):
    r = await client.post("/api/v1/auth/login", json={"mobile": mobile, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}


async def _create_and_approve_partner(client, mock_db, owner_headers, *, mobile="9700000001", password="PartnerPass1!") -> tuple[dict, dict]:
    """Create through the real Owner API, approve and log in without editing identity data."""
    r = await client.post(
        "/api/v1/referral-partners", json={"full_name": "Referral Co", "mobile": mobile, "business_name": "Referral Co Pvt Ltd", "initial_password": password, "confirm_password": password}, headers=owner_headers
    )
    assert r.status_code == 200, r.text
    partner = r.json()["data"]
    assert partner["approval_status"] == "pending_approval"
    assert partner["partner_code"].startswith("AFS-REF-")

    await approve_existing_partner_kyc(client, owner_headers, partner, password)

    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", json={}, headers=owner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["approval_status"] == "active"

    partner_headers = await _login(client, mobile, password)
    return partner, partner_headers


# ---------------------------------------------------------------------- approval lifecycle


async def test_partner_approval_lifecycle_and_pre_approval_restrictions(client, mock_db, owner_headers, employee_headers):
    r = await client.post("/api/v1/referral-partners", json={"full_name": "New Partner", "mobile": "9700000002", "initial_password": "PartnerPass1!", "confirm_password": "PartnerPass1!"}, headers=owner_headers)
    assert r.status_code == 200, r.text
    partner = r.json()["data"]

    partner_headers = await _login(client, "9700000002", "PartnerPass1!")

    # Login works before approval; portal actions don't.
    r = await client.get("/api/v1/referral-partners/me", headers=partner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["approval_status"] == "pending_approval"

    r = await client.post(
        "/api/v1/referral-partners/me/leads",
        json={"full_name": "Some Lead", "mobile": "9800000001", "product_category": "loan", "product_id": "000000000000000000000001"},
        headers=partner_headers,
    )
    assert r.status_code == 403, r.text

    # Creation and lifecycle actions stay Owner-only, irrespective of matrix grants.
    r = await client.post("/api/v1/referral-partners", json={"full_name": "X", "mobile": "9700000099"}, headers=employee_headers)
    assert r.status_code == 403, r.text
    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", json={}, headers=employee_headers)
    assert r.status_code == 403, r.text

    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", json={}, headers=owner_headers)
    assert r.status_code == 422, r.text  # Account creation is not document KYC.
    await approve_existing_partner_kyc(client, owner_headers, partner)
    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", json={}, headers=owner_headers)
    assert r.status_code == 200, r.text
    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", json={}, headers=owner_headers)
    assert r.status_code == 422, r.text  # already active

    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/deactivate", json={}, headers=owner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["approval_status"] == "deactivated"

    r = await client.post(
        "/api/v1/referral-partners/me/leads",
        json={"full_name": "Some Lead", "mobile": "9800000001", "product_category": "loan", "product_id": "000000000000000000000001"},
        headers=partner_headers,
    )
    assert r.status_code == 403, r.text  # deactivated — same as never-approved


# ---------------------------------------------------------------------- add lead / view / edit cutoff


async def test_add_lead_view_and_edit_until_processing_starts(client, mock_db, owner_headers, master_data):
    refs = await _seed_referral_source_and_loan_product(mock_db)
    _partner, partner_headers = await _create_and_approve_partner(client, mock_db, owner_headers)

    await _seed_historical_referral(mock_db, _partner["id"], refs, full_name="Prospect One", mobile="9800000001", remarks="hot lead")
    r = await client.get("/api/v1/referral-partners/me/leads", headers=partner_headers)
    assert r.status_code == 200, r.text
    added = r.json()["data"][0]
    assert added["external_status"] == "submitted"
    assert added["editable"] is True
    lead_id = added["lead_id"]

    lead_doc = await mock_db["leads"].find_one({"_id": ObjectId(lead_id)})
    assert lead_doc["source_id"] == refs["source_id"]

    r = await client.get("/api/v1/referral-partners/me/leads", headers=partner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["meta"]["pagination"]["total"] == 1
    items = r.json()["data"]
    assert len(items) == 1
    assert items[0]["lead_id"] == lead_id

    r = await client.patch(f"/api/v1/referral-partners/me/leads/{lead_id}", json={"full_name": "Prospect One Updated"}, headers=partner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["full_name"] == "Prospect One Updated"

    employee = await _create_employee(client, owner_headers, master_data, mobile="9611111111", email="ref.officer@example.com")
    r = await client.post(f"/api/v1/leads/{lead_id}/assign", json={"employee_id": employee["id"]}, headers=owner_headers)
    assert r.status_code == 200, r.text

    r = await client.get("/api/v1/referral-partners/me/leads", headers=partner_headers)
    assert r.status_code == 200, r.text
    item = r.json()["data"][0]
    assert item["external_status"] == "in_progress"
    assert item["editable"] is False

    r = await client.patch(f"/api/v1/referral-partners/me/leads/{lead_id}", json={"full_name": "Should Fail"}, headers=partner_headers)
    assert r.status_code == 403, r.text

    r = await client.get("/api/v1/referral-partners/me/dashboard", headers=partner_headers)
    assert r.status_code == 200, r.text
    dashboard = r.json()["data"]
    assert dashboard["total_leads"] == 1
    assert dashboard["approved_leads"] == 0
    assert dashboard["rejected_leads"] == 0
    assert len(dashboard["recent_leads"]) == 1


# ---------------------------------------------------------------------- external status: approved / rejected


async def test_external_status_approved_and_rejected_never_expose_internal_status(client, mock_db, owner_headers):
    refs = await _seed_referral_source_and_loan_product(mock_db)
    _partner, partner_headers = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700000003")

    async def _add_and_wire_case(mobile: str, current_status: str) -> str:
        lead_id = await _seed_historical_referral(mock_db, _partner["id"], refs, full_name="Prospect", mobile=mobile)

        application = Application(
            application_code="AFS-APP-TEST", user_id="000000000000000000000001", lead_id=lead_id,
            product_category=refs["product_category"], product_id=refs["product_id"], form_definition_id="000000000000000000000002",
        )
        app_result = await mock_db["applications"].insert_one(application.model_dump(by_alias=True, exclude={"id"}))

        case = ApplicationWorkflow(
            case_code=f"AFS-LOAN-{mobile}", case_type=CaseType.LOAN, application_id=str(app_result.inserted_id), customer_id="000000000000000000000003",
            product_id=refs["product_id"], product_category=refs["product_category"], current_status=current_status,
            loan_details=LoanCaseDetails(disbursed_amount=100000.0) if current_status == LoanStatus.DISBURSED else None,
        )
        await mock_db["application_workflows"].insert_one(case.model_dump(by_alias=True, exclude={"id"}))
        return lead_id

    await _add_and_wire_case("9800000002", LoanStatus.DISBURSED)
    await _add_and_wire_case("9800000003", LoanStatus.REJECTED)

    r = await client.get("/api/v1/referral-partners/me/leads", headers=partner_headers)
    assert r.status_code == 200, r.text
    by_mobile = {item["mobile"]: item for item in r.json()["data"]}
    assert by_mobile["9800000002"]["external_status"] == "approved"
    assert by_mobile["9800000002"]["editable"] is False
    assert by_mobile["9800000003"]["external_status"] == "rejected"
    assert by_mobile["9800000003"]["editable"] is False
    for item in r.json()["data"]:
        assert item["external_status"] not in ("disbursed", "credit_evaluation", "documents_pending", "new_customer")

    r = await client.get("/api/v1/referral-partners/me/dashboard", headers=partner_headers)
    dashboard = r.json()["data"]
    assert dashboard["total_leads"] == 2
    assert dashboard["approved_leads"] == 1
    assert dashboard["rejected_leads"] == 1


# ---------------------------------------------------------------------- commission rules + ledger + snapshot


async def test_commission_rule_crud_entry_creation_and_snapshot_is_immutable(client, mock_db, owner_headers, monkeypatch):
    monkeypatch.setattr("app.worker.tasks.referral_partner.get_database", lambda: mock_db)
    refs = await _seed_referral_source_and_loan_product(mock_db)
    partner, partner_headers = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700000004")

    r = await client.post(
        "/api/v1/commission-rules",
        json={"label": "Personal Loan default", "product_category": "loan", "calculation_type": "percentage", "rate_or_amount": 2.0, "trigger_event": "loan_disbursed"},
        headers=owner_headers,
    )
    assert r.status_code == 200, r.text
    rule = r.json()["data"]
    assert rule["status"] == "active"

    r = await client.get("/api/v1/commission-rules", headers=owner_headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["data"]) == 1

    lead_id = await _seed_historical_referral(mock_db, partner["id"], refs, full_name="Big Ticket", mobile="9800000004")

    application = Application(
        application_code="AFS-APP-COMM", user_id="000000000000000000000001", lead_id=lead_id,
        product_category="loan", product_id=refs["product_id"], form_definition_id="000000000000000000000002",
    )
    app_result = await mock_db["applications"].insert_one(application.model_dump(by_alias=True, exclude={"id"}))
    case = ApplicationWorkflow(
        case_code="AFS-LOAN-COMM", case_type=CaseType.LOAN, application_id=str(app_result.inserted_id), customer_id="000000000000000000000003",
        product_id=refs["product_id"], product_category="loan", current_status=LoanStatus.DISBURSED,
        loan_details=LoanCaseDetails(disbursed_amount=100000.0),
    )
    await mock_db["application_workflows"].insert_one(case.model_dump(by_alias=True, exclude={"id"}))

    await check_commission_triggers({})
    r = await client.get("/api/v1/commission-entries", headers=owner_headers)
    assert r.status_code == 200, r.text
    entries = r.json()["data"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["base_amount"] == 100000.0
    assert entry["commission_amount"] == 2000.0
    assert entry["status"] == "pending"
    assert entry["partner_name"] == "Referral Co"
    entry_id = entry["id"]

    await check_commission_triggers({})  # idempotent
    r = await client.get("/api/v1/commission-entries", headers=owner_headers)
    assert len(r.json()["data"]) == 1

    # Snapshot guarantee: editing the rule's rate afterward must never change the entry.
    r = await client.patch(f"/api/v1/commission-rules/{rule['id']}", json={"rate_or_amount": 5.0}, headers=owner_headers)
    assert r.status_code == 200, r.text
    r = await client.get("/api/v1/commission-entries", headers=owner_headers)
    assert r.json()["data"][0]["commission_amount"] == 2000.0  # unchanged, not recomputed at 5%

    r = await client.post(f"/api/v1/commission-entries/{entry_id}/settle", json={"payment_reference": "REF1"}, headers=owner_headers)
    assert r.status_code == 422, r.text  # pending, not approved yet

    r = await client.post(f"/api/v1/commission-entries/{entry_id}/approve", json={}, headers=owner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "approved"

    r = await client.post(f"/api/v1/commission-entries/{entry_id}/settle", json={"payment_reference": "REF1"}, headers=owner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "paid"
    assert r.json()["data"]["payment_reference"] == "REF1"

    r = await client.get("/api/v1/referral-partners/me/commission-entries", headers=partner_headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"][0]["status"] == "paid"

    r = await client.get("/api/v1/referral-partners/me/dashboard", headers=partner_headers)
    dashboard = r.json()["data"]
    assert dashboard["commission_paid"] == 2000.0
    assert dashboard["commission_pending"] == 0.0
    assert dashboard["commission_balance"] == 0.0


# ---------------------------------------------------------------------- Employee Permission Matrix: partner access


async def _grant_partner_permission(client, owner_headers, employee_id, actions, role_name="Partner Access"):
    r = await client.post(
        "/api/v1/permissions", json={"module": "referral_partner_management", "resource": "partners", "actions": ["view", "create", "edit"]},
        headers=owner_headers,
    )
    if r.status_code == 200:
        permission_id = r.json()["data"]["id"]
    else:
        existing = await client.get("/api/v1/permissions", headers=owner_headers)
        permission_id = next(
            p["id"] for p in existing.json()["data"] if p["module"] == "referral_partner_management" and p["resource"] == "partners"
        )
    role = await client.post("/api/v1/roles", json={"name": role_name}, headers=owner_headers)
    role_id = role.json()["data"]["id"]
    await client.put(
        f"/api/v1/roles/{role_id}/permissions",
        json={"grants": [{"permission_id": permission_id, "granted_actions": actions}]},
        headers=owner_headers,
    )
    await client.post(f"/api/v1/roles/{role_id}/assign", json={"employee_id": employee_id}, headers=owner_headers)


async def test_employee_denied_partner_list_without_permission(client, mock_db, owner_headers, master_data):
    await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700000101")
    employee = await _create_employee(client, owner_headers, master_data, "9500000101", "noperm.partner@example.com")
    headers = await _login(client, "9500000101", "InitialPass1!")

    r = await client.get("/api/v1/referral-partners", headers=headers)
    assert r.status_code == 403, r.text


async def test_employee_granted_partner_view_via_role(client, mock_db, owner_headers, master_data):
    partner, _ = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700000102")
    employee = await _create_employee(client, owner_headers, master_data, "9500000102", "view.partner@example.com")
    headers = await _login(client, "9500000102", "InitialPass1!")
    await _grant_partner_permission(client, owner_headers, employee["id"], ["view"])

    r = await client.get("/api/v1/referral-partners", headers=headers)
    assert r.status_code == 200, r.text
    assert any(p["id"] == partner["id"] for p in r.json()["data"])

    r = await client.get(f"/api/v1/referral-partners/{partner['id']}", headers=headers)
    assert r.status_code == 200, r.text


async def test_employee_granted_partner_create_permission_still_blocked_by_owner_gate(client, mock_db, owner_headers, master_data):
    """Historical view/create grants retain read access but cannot provision accounts."""
    employee = await _create_employee(client, owner_headers, master_data, "9500000103", "create.partner@example.com")
    headers = await _login(client, "9500000103", "InitialPass1!")
    await _grant_partner_permission(client, owner_headers, employee["id"], ["view", "create"])

    r = await client.post(
        "/api/v1/referral-partners", json={"full_name": "Employee-Created Partner", "mobile": "9700000103", "initial_password": "PartnerPass1!", "confirm_password": "PartnerPass1!"}, headers=headers
    )
    assert r.status_code == 403, r.text
    assert "Owner" in r.json()["error"]["message"]
    assert await mock_db.users.count_documents({"mobile": "9700000103"}) == 0
    assert await mock_db.referral_partners.count_documents({}) == 0
    assert (await client.get("/api/v1/referral-partners", headers=headers)).status_code == 200


async def test_employee_cannot_approve_or_deactivate_partner_via_basic_grant(client, mock_db, owner_headers, master_data):
    partner, _ = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700000104")
    employee = await _create_employee(client, owner_headers, master_data, "9500000104", "fullgrant.partner@example.com")
    headers = await _login(client, "9500000104", "InitialPass1!")
    await _grant_partner_permission(client, owner_headers, employee["id"], ["view", "create", "edit"])

    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/approve", json={}, headers=headers)
    assert r.status_code == 403, r.text
    r = await client.post(f"/api/v1/referral-partners/{partner['id']}/deactivate", json={}, headers=headers)
    assert r.status_code == 403, r.text


async def test_owner_partner_management_unaffected_by_new_permission_dependency(client, mock_db, owner_headers):
    # Owner holds zero explicit grants — PermissionEngine's unconditional Owner bypass
    # means the OwnerDep -> require_permission swap on list/get/create changes nothing
    # for Owner.
    r = await client.get("/api/v1/referral-partners", headers=owner_headers)
    assert r.status_code == 200, r.text
    r = await client.post("/api/v1/referral-partners", json={"full_name": "Owner Direct", "mobile": "9700000105", "initial_password": "PartnerPass1!", "confirm_password": "PartnerPass1!"}, headers=owner_headers)
    assert r.status_code == 200, r.text
