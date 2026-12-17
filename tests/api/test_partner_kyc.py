"""Partner KYC integration uses real API/services and mock encrypted object storage."""

import io
from datetime import timedelta

import fitz
import pytest
from app.features.referral_partner_management.kyc_schemas import default_fields
from app.utils.datetime import utc_now
from bson import ObjectId
from PIL import Image
from test_partner_account_creation_mongo import partner_replica_db as replica_fixture

partner_replica_db = replica_fixture


def pdf_bytes():
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Synthetic Partner Agreement")
        return document.tobytes()


def image_bytes():
    output = io.BytesIO()
    Image.new("RGB", (120, 80), "white").save(output, format="PNG")
    return output.getvalue()


@pytest.fixture
def private_store(monkeypatch):
    from app.features.referral_partner_management import kyc

    class Store:
        def __init__(self):
            self.objects = {}

        def put_object(self, **kwargs):
            assert kwargs["ServerSideEncryption"] == "AES256"
            assert kwargs["ContentType"] in {"application/octet-stream", "image/png", "image/jpeg", "application/pdf"}
            self.objects[kwargs["Key"]] = kwargs["Body"]

        def get_object(self, **kwargs):
            return {"Body": io.BytesIO(self.objects[kwargs["Key"]])}

        def delete_object(self, **kwargs):
            self.objects.pop(kwargs["Key"], None)

    store = Store()
    monkeypatch.setattr(kyc, "get_s3_client", lambda: store)
    return store


async def configured_kyc(client, owner_headers, mobile="9700030001", existing_partner=None, password="PartnerPass1!", agreement_required=True):
    if existing_partner:
        partner = existing_partner
    else:
        created = await client.post("/api/v1/referral-partners", headers=owner_headers, json={
            "full_name": "Synthetic Partner", "mobile": mobile,
            "initial_password": password, "confirm_password": password,
        })
        assert created.status_code == 200, created.text
        partner = created.json()["data"]
    login = await client.post("/api/v1/auth/login", json={"mobile": mobile, "password": password})
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    agreement_id = None
    if agreement_required:
        agreement = await client.post("/api/v1/referral-partners/kyc/agreements", headers=owner_headers, files={"file": ("agreement.pdf", pdf_bytes(), "application/pdf")})
        assert agreement.status_code == 200, agreement.text
        agreement_id = agreement.json()["data"]["id"]
    config = {
        "fields": [field.model_dump() for field in default_fields()], "agreement_ids": [agreement_id] if agreement_id else [], "agreement_required": agreement_required,
        "retention_days": 365, "retention_policy": "Synthetic test retention policy. Owner review required before live use.",
        "retention_policy_approved": True,
    }
    published = await client.post("/api/v1/referral-partners/kyc/configuration", headers=owner_headers, json=config)
    assert published.status_code == 200, published.text
    form = published.json()["data"]
    if agreement_id:
        read = await client.get(f"/api/v1/referral-partners/me/kyc/documents/{agreement_id}/content", headers=headers)
        assert read.status_code == 200, read.text
        assert read.content.startswith(b"%PDF-")
    answers = {
        "full_name": partner["full_name"], "mobile": mobile, "date_of_birth": "1990-01-01",
        "pan_number": "ABCDE1234F", "account_holder": partner["full_name"], "bank_name": "Synthetic Bank",
        "account_number": "123456789012", "confirm_account_number": "123456789012", "ifsc": "SBIN0000001",
        "upi_id": "synthetic.partner@upi", "bank_mobile": mobile, "aadhaar_type": "pdf", "current_address": "Synthetic Current Address",
        "permanent_address": "Synthetic Permanent Address", "residence_type": "own", "own_proof_type": "Electricity Bill", "consent": True,
    }
    documents = {}
    for key in ("passbook", "aadhaar_pdf", "pan_document", "own_proof", "selfie", "signature"):
        is_pdf = key == "aadhaar_pdf"
        upload = await client.post("/api/v1/referral-partners/me/kyc/documents", headers=headers,
                                   data={"field_key": key, "form_version_id": form["id"], "consent": "true"},
                                   files={"file": ("test.pdf" if is_pdf else "test.png", pdf_bytes() if is_pdf else image_bytes(), "application/pdf" if is_pdf else "image/png")})
        assert upload.status_code == 200, upload.text
        documents[key] = upload.json()["data"]["id"]
    return partner, headers, form, {"form_version_id": form["id"], "answers": answers, "document_ids": documents, "accepted_agreement_ids": [agreement_id] if agreement_id else [], "version": 1}


async def test_upi_required_normalized_and_never_claimed_verified(client, mock_db, owner_headers, private_store):
    _partner, headers, _form, payload = await configured_kyc(client, owner_headers)
    payload["answers"].pop("upi_id")
    rejected = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert rejected.status_code == 422
    assert rejected.json()["error"]["details"]["field_errors"]["upi_id"]
    payload["answers"]["upi_id"] = "  Name.Test_1@FutureHandle  "
    saved = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["answers"]["upi_id"] == "name.test_1@futurehandle"
    details = await client.get("/api/v1/referral-partners/me/payment-details", headers=headers)
    assert details.status_code == 200
    assert details.json()["data"]["upi_verified"] is False
    assert details.json()["data"]["upi_qr"] is None
    assert "123456789012" not in details.text


async def approve_existing_partner_kyc(client, owner_headers, partner, password="PartnerPass1!"):
    _, headers, form, payload = await configured_kyc(client, owner_headers, partner["mobile"], partner, password)
    submitted = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert submitted.status_code == 200, submitted.text
    for document_id in payload["document_ids"].values():
        reviewed = await client.post(f"/api/v1/referral-partners/kyc/documents/{document_id}/review", headers=owner_headers, json={"action": "approve", "version": 1})
        assert reviewed.status_code == 200, reviewed.text
    result = await client.post(f"/api/v1/referral-partners/kyc/review/{partner['id']}", headers=owner_headers, json={"action": "approve", "version": 2, "verified_fields": [field["key"] for field in form["fields"]]})
    assert result.status_code == 200, result.text


async def test_kyc_submission_private_storage_and_review_gate(client, mock_db, owner_headers, employee_headers, private_store):
    partner, headers, form, payload = await configured_kyc(client, owner_headers)
    submitted = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["data"]["status"] == "submitted"
    stored = await mock_db.partner_kyc.find_one({"partner_id": partner["id"]})
    assert "123456789012" not in str(stored)
    assert "ABCDE1234F" not in str(stored)
    assert submitted.json()["data"]["answers"]["account_number"] == "****9012"
    assert all(not data.startswith((b"%PDF", b"\x89PNG")) for data in private_store.objects.values())
    assert await mock_db.partner_kyc_submissions.count_documents({"partner_id": partner["id"]}) == 1
    reviewed_fields = [field["key"] for field in form["fields"] if field["field_type"] not in {"file", "image", "pdf", "signature"}]
    approval = {"action": "approve", "version": 2, "verified_fields": reviewed_fields}
    premature = await client.post(f"/api/v1/referral-partners/kyc/review/{partner['id']}", headers=owner_headers, json=approval)
    assert premature.status_code == 422, premature.text
    for doc_id in payload["document_ids"].values():
        denied = await client.get(f"/api/v1/referral-partners/kyc/documents/{doc_id}/content", headers=employee_headers)
        assert denied.status_code == 403
        reviewed = await client.post(f"/api/v1/referral-partners/kyc/documents/{doc_id}/review", headers=owner_headers, json={"action": "approve", "version": 1})
        assert reviewed.status_code == 200, reviewed.text
    approved = await client.post(f"/api/v1/referral-partners/kyc/review/{partner['id']}", headers=owner_headers, json=approval)
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "approved"
    profile = await mock_db.referral_partners.find_one({"_id": ObjectId(partner["id"])})
    assert profile["kyc_status"] == "approved"
    assert profile["approval_status"] == "pending_approval"  # Approval is not activation.


async def test_kyc_protected_controls_identity_and_missing_consent(client, owner_headers, private_store):
    partner, headers, form, payload = await configured_kyc(client, owner_headers)
    payload["answers"]["mobile"] = "9700039999"
    bad = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert bad.status_code == 422, bad.text
    payload["answers"]["mobile"] = partner["mobile"]
    payload["answers"]["consent"] = False
    bad = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert bad.status_code == 422, bad.text
    config = {key: value for key, value in form.items() if key not in {"id", "created_at", "created_by", "form_version", "published"}}
    config["fields"] = [field for field in config["fields"] if field["key"] != "consent"]
    bad = await client.post("/api/v1/referral-partners/kyc/configuration", headers=owner_headers, json=config)
    assert bad.status_code == 422, bad.text


async def test_document_rejection_keeps_versions_and_cross_partner_denied(client, mock_db, owner_headers, private_store):
    _partner, headers, form, payload = await configured_kyc(client, owner_headers)
    submitted = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert submitted.status_code == 200, submitted.text
    doc_id = payload["document_ids"]["passbook"]
    path = f"/api/v1/referral-partners/kyc/documents/{doc_id}/review"
    no_reason = await client.post(path, headers=owner_headers, json={"action": "reject", "version": 1})
    assert no_reason.status_code == 422
    rejected = await client.post(path, headers=owner_headers, json={"action": "reupload_required", "reason": "Image unclear", "version": 1})
    assert rejected.status_code == 200, rejected.text
    replacement = await client.post("/api/v1/referral-partners/me/kyc/documents", headers=headers,
                                    data={"field_key": "passbook", "form_version_id": form["id"], "consent": "true"}, files={"file": ("new.png", image_bytes(), "image/png")})
    assert replacement.status_code == 200, replacement.text
    assert replacement.json()["data"]["id"] != doc_id
    assert await mock_db.partner_kyc_documents.find_one({"_id": ObjectId(doc_id)})
    _, second_headers, _, _ = await configured_kyc(client, owner_headers, "9700030002")
    denied = await client.get(f"/api/v1/referral-partners/me/kyc/documents/{doc_id}/content", headers=second_headers)
    assert denied.status_code == 404, denied.text
    assert await mock_db.audit_logs.count_documents({"event_type": "partner_kyc_document_reviewed", "metadata.document_id": doc_id}) == 1


async def test_kyc_rejects_content_type_spoofing(client, owner_headers, private_store):
    _, headers, form, _ = await configured_kyc(client, owner_headers)
    response = await client.post("/api/v1/referral-partners/me/kyc/documents", headers=headers,
                                data={"field_key": "passbook", "form_version_id": form["id"], "consent": "true"}, files={"file": ("fake.png", b"not an image", "image/png")})
    assert response.status_code == 422, response.text


async def test_document_upload_requires_prior_consent(client, owner_headers, private_store):
    _, headers, form, _ = await configured_kyc(client, owner_headers)
    response = await client.post("/api/v1/referral-partners/me/kyc/documents", headers=headers,
                                data={"field_key": "passbook", "form_version_id": form["id"]}, files={"file": ("valid.png", image_bytes(), "image/png")})
    assert response.status_code == 422, response.text
    assert "consent" in response.json()["error"]["message"]


async def test_real_kyc_audit_failure_rolls_back_submission_and_profile(
    partner_replica_db, client, mock_db, owner_headers, private_store, monkeypatch,
):
    from app.config.database import get_database
    from app.features.referral_partner_management import kyc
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
    partner, headers, _, payload = await configured_kyc(client, owner_headers)
    before = await db.referral_partners.find_one({"_id": ObjectId(partner["id"])})
    original = kyc.audit

    async def fail(db, session, actor, event, **metadata):
        if event == "partner_kyc_submitted":
            raise RuntimeError("Injected KYC audit failure")
        return await original(db, session, actor, event, **metadata)

    monkeypatch.setattr(kyc, "audit", fail)
    with pytest.raises(RuntimeError, match="Injected KYC audit failure"):
        await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert await db.referral_partners.find_one({"_id": before["_id"]}) == before
    assert await db.partner_kyc.count_documents({}) == 0
    assert await db.partner_kyc_submissions.count_documents({}) == 0
    assert await db.partner_agreement_acceptances.count_documents({}) == 0
    monkeypatch.setattr(kyc, "audit", original)
    success = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert success.status_code == 200, success.text
    assert await db.partner_kyc_submissions.count_documents({}) == 1


async def test_new_agreements_preserve_submitted_form_and_consent(client, mock_db, owner_headers, private_store):
    partner, headers, first, payload = await configured_kyc(client, owner_headers)
    submitted = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert submitted.status_code == 200, submitted.text
    original = await mock_db.partner_kyc_submissions.find_one({"partner_id": partner["id"]})
    second_document = await client.post("/api/v1/referral-partners/kyc/agreements", headers=owner_headers, files={"file": ("v2.pdf", pdf_bytes(), "application/pdf")})
    assert second_document.status_code == 200, second_document.text
    second_id = second_document.json()["data"]["id"]
    config = {**first, "agreement_ids": [second_id]}
    published = await client.post("/api/v1/referral-partners/kyc/configuration", headers=owner_headers, json=config)
    assert published.status_code == 200, published.text
    terms = await client.get("/api/v1/referral-partners/me/kyc/terms", headers=headers)
    assert terms.json()["data"]["accepted_agreement_ids"] == []
    acceptance = {"form_version_id": published.json()["data"]["id"], "agreement_ids": [second_id]}
    unread = await client.post("/api/v1/referral-partners/me/kyc/terms", headers=headers, json=acceptance)
    assert unread.status_code == 422, unread.text
    assert (await client.get(f"/api/v1/referral-partners/me/kyc/documents/{second_id}/content", headers=headers)).status_code == 200
    accepted = await client.post("/api/v1/referral-partners/me/kyc/terms", headers=headers, json=acceptance)
    assert accepted.status_code == 200, accepted.text
    assert await mock_db.partner_kyc_submissions.find_one({"_id": original["_id"]}) == original
    assert await mock_db.partner_agreement_acceptances.count_documents({"partner_id": partner["id"]}) == 2


async def test_expired_kyc_is_private_and_retention_deletion_is_retryable(client, mock_db, owner_headers, private_store, monkeypatch):
    from app.worker.tasks import partner_retention

    partner, headers, _, payload = await configured_kyc(client, owner_headers)
    assert (await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)).status_code == 200
    expired = utc_now() - timedelta(days=1)
    await mock_db.partner_kyc.update_many({}, {"$set": {"retention_until": expired}})
    await mock_db.partner_kyc_submissions.update_many({}, {"$set": {"retention_until": expired}})
    await mock_db.partner_kyc_documents.update_many({"kind": "kyc"}, {"$set": {"retention_until": expired}})
    document_id = next(iter(payload["document_ids"].values()))
    denied = await client.get(f"/api/v1/referral-partners/me/kyc/documents/{document_id}/content", headers=headers)
    assert denied.status_code == 404, denied.text
    monkeypatch.setattr(partner_retention, "get_database", lambda: mock_db)
    monkeypatch.setattr(partner_retention, "get_s3_client", lambda: private_store)
    result = await partner_retention.purge_expired_partner_kyc({})
    assert result["documents_purged"] == len(payload["document_ids"])
    assert result["retry_pending"] == 0
    assert len(private_store.objects) == 1  # published agreement retained
    assert await mock_db.partner_kyc_documents.count_documents({"purged_at": {"$exists": True}}) == len(payload["document_ids"])
    snapshot = await mock_db.partner_kyc_submissions.find_one({"partner_id": partner["id"]})
    assert "answers_encrypted" not in snapshot and snapshot["form_version_id"] == payload["form_version_id"]
    own = await client.get("/api/v1/referral-partners/me/kyc", headers=headers)
    assert own.status_code == 200 and own.json()["data"]["answers"] == {}
    assert (await partner_retention.purge_expired_partner_kyc({}))["documents_purged"] == 0
    # Retention removes the old document map. A fresh submission must still work
    # without restoring expired content or silently approving the renewed KYC.
    renewed_documents = {}
    for key in payload["document_ids"]:
        is_pdf = key == "aadhaar_pdf"
        upload = await client.post("/api/v1/referral-partners/me/kyc/documents", headers=headers,
            data={"field_key": key, "form_version_id": payload["form_version_id"], "consent": "true"},
            files={"file": ("renewed.pdf" if is_pdf else "renewed.png", pdf_bytes() if is_pdf else image_bytes(), "application/pdf" if is_pdf else "image/png")})
        assert upload.status_code == 200, upload.text
        renewed_documents[key] = upload.json()["data"]["id"]
    renewal = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers,
        json={**payload, "version": own.json()["data"]["version"], "document_ids": renewed_documents})
    assert renewal.status_code == 200, renewal.text
    assert renewal.json()["data"]["status"] == "submitted"
    assert await mock_db.partner_kyc_submissions.count_documents({"partner_id": partner["id"]}) == 2
    assert (await mock_db.partner_kyc_submissions.find_one({"_id": snapshot["_id"]})).get("answers_encrypted") is None


async def test_encrypted_aadhaar_password_is_transient_and_consent_is_explicit(client, mock_db, owner_headers, private_store):
    _, headers, form, payload = await configured_kyc(client, owner_headers)
    with fitz.open(stream=pdf_bytes(), filetype="pdf") as document:
        protected = document.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, user_pw="SyntheticPdfSecret", owner_pw="SyntheticOwnerSecret")
    path = "/api/v1/referral-partners/me/kyc/documents"
    fields = {"field_key": "aadhaar_pdf", "form_version_id": form["id"], "consent": "true"}
    wrong = await client.post(path, headers=headers, data={**fields, "pdf_password": "wrong"}, files={"file": ("masked.pdf", protected, "application/pdf")})
    assert wrong.status_code == 422, wrong.text
    response = await client.post(path, headers=headers, data={**fields, "pdf_password": "SyntheticPdfSecret"}, files={"file": ("masked.pdf", protected, "application/pdf")})
    assert response.status_code == 200, response.text
    doc_id = response.json()["data"]["id"]
    downloaded = await client.get(f"/api/v1/referral-partners/me/kyc/documents/{doc_id}/content", headers=headers)
    with fitz.open(stream=downloaded.content, filetype="pdf") as document:
        assert not document.needs_pass
    assert "SyntheticPdfSecret" not in repr(await mock_db.partner_kyc_documents.find({}).to_list(None))
    invalid = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json={**payload, "answers": {**payload["answers"], "consent": "true"}})
    assert invalid.status_code == 422, invalid.text


async def test_agreement_notifications_are_durable_and_scoped(client, mock_db, owner_headers, employee_headers, private_store, monkeypatch):
    from app.worker.tasks import partner_notifications

    _, headers, _, _ = await configured_kyc(client, owner_headers)
    monkeypatch.setattr(partner_notifications, "get_database", lambda: mock_db)
    assert await partner_notifications.deliver_partner_agreement_notifications({}) == 1
    assert await partner_notifications.deliver_partner_agreement_notifications({}) == 0
    response = await client.get("/api/v1/notifications", headers=headers)
    assert response.status_code == 200, response.text
    notification = next(item for item in response.json()["data"] if item["title"] == "Partner agreements require review")
    assert (await client.post(f"/api/v1/notifications/{notification['id']}/read", headers=employee_headers)).status_code == 404
    assert (await client.post(f"/api/v1/notifications/{notification['id']}/read", headers=headers)).status_code == 200
    history = await client.get("/api/v1/referral-partners/me/kyc/history?kind=documents&page_size=2", headers=headers)
    assert history.status_code == 200, history.text
    assert len(history.json()["data"]) == 2
    assert history.json()["meta"]["pagination"]["total"] == 6
    assert "s3_key" not in history.text and "answers_encrypted" not in history.text


async def test_optional_agreement_publication_and_later_version(client, mock_db, owner_headers, private_store):
    path = "/api/v1/referral-partners/kyc/configuration"
    config = {"agreement_required": False, "retention_days": 365,
              "retention_policy": "Synthetic private retention policy", "retention_policy_approved": True}
    first = await client.post(path, headers=owner_headers, json=config)
    assert first.status_code == 200, first.text
    form = first.json()["data"]
    original = await mock_db.partner_kyc_forms.find_one({"_id": ObjectId(form["id"])})
    assert form["agreement_ids"] == [] and form["agreement_required"] is False
    read = await client.get(path, headers=owner_headers)
    assert read.json()["data"]["agreement_required"] is False
    blocked = await client.post(path, headers=owner_headers, json={**config, "agreement_required": True})
    assert blocked.status_code == 422, blocked.text
    invalid = await client.post("/api/v1/referral-partners/kyc/agreements", headers=owner_headers,
                               files={"file": ("bad.pdf", b"not a PDF", "application/pdf")})
    assert invalid.status_code == 422
    assert (await client.get(path, headers=owner_headers)).json()["data"]["id"] == form["id"]
    upload = await client.post("/api/v1/referral-partners/kyc/agreements", headers=owner_headers,
                              files={"file": ("later.pdf", pdf_bytes(), "application/pdf")})
    assert upload.status_code == 200, upload.text
    document = upload.json()["data"]
    second = await client.post(path, headers=owner_headers,
                               json={**config, "agreement_required": True, "agreement_ids": [document["id"]]})
    assert second.status_code == 200, second.text
    assert second.json()["data"]["form_version"] == form["form_version"] + 1
    assert second.json()["data"]["agreement_filenames"][document["id"]] == "later.pdf"
    assert await mock_db.partner_kyc_forms.find_one({"_id": original["_id"]}) == original


async def test_optional_submission_history_and_failed_replacement(client, mock_db, owner_headers, private_store, monkeypatch):
    partner, headers, form, payload = await configured_kyc(client, owner_headers, agreement_required=False)
    response = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert response.status_code == 200, response.text
    original = await mock_db.partner_kyc_submissions.find_one({"partner_id": partner["id"]})
    acceptance = await mock_db.partner_agreement_acceptances.find_one({"partner_id": partner["id"]})
    assert original["accepted_agreement_ids"] == []
    agreement = await client.post("/api/v1/referral-partners/kyc/agreements", headers=owner_headers,
                                 files={"file": ("later.pdf", pdf_bytes(), "application/pdf")})
    published = await client.post("/api/v1/referral-partners/kyc/configuration", headers=owner_headers,
                                 json={**form, "agreement_required": True, "agreement_ids": [agreement.json()["data"]["id"]]})
    assert published.status_code == 200, published.text
    assert await mock_db.partner_kyc_submissions.find_one({"_id": original["_id"]}) == original
    assert await mock_db.partner_agreement_acceptances.find_one({"_id": acceptance["_id"]}) == acceptance
    current = await client.get("/api/v1/referral-partners/me/kyc", headers=headers)
    assert current.json()["data"]["form_version_id"] == form["id"]
    def fail_upload(**kwargs):
        raise RuntimeError("synthetic storage outage")
    monkeypatch.setattr(private_store, "put_object", fail_upload)
    with pytest.raises(RuntimeError, match="synthetic storage outage"):
        await client.post("/api/v1/referral-partners/kyc/agreements", headers=owner_headers,
                          files={"file": ("replacement.pdf", pdf_bytes(), "application/pdf")})
    latest = await client.get("/api/v1/referral-partners/kyc/configuration", headers=owner_headers)
    assert latest.json()["data"]["id"] == published.json()["data"]["id"]
