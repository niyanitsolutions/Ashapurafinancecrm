"""Targeted upload, immutable publish and configuration-change regression tests."""
import asyncio
import io
from uuid import uuid4

import fitz
import pytest
from bson import ObjectId
from PIL import Image
from test_partner_account_creation_mongo import (
    partner_replica_db as partner_replica_db,  # noqa: PLC0414 - pytest fixture re-export
)
from test_partner_kyc import configured_kyc
from test_partner_kyc import (
    private_store as private_store,  # noqa: PLC0414 - pytest fixture re-export
)

from app.core.exceptions import ValidationError
from app.features.referral_partner_management.kyc import validate_file

PATH = "/api/v1/referral-partners/kyc/configuration"


def configuration(**changes):
    return {"agreement_required": False, "retention_days": 365,
            "retention_policy": "Synthetic private retention policy", "retention_policy_approved": True,
            "request_key": str(uuid4()), "base_form_version_id": None, **changes}


def pdf(kind="ordinary"):
    with fitz.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Synthetic scanned identity")
        document.set_metadata({"title": "Ordinary metadata /JS /Launch /OpenAction"})
        page.add_text_annot((72, 90), "Scanner annotation")
        if kind == "ordinary":
            page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(72, 72, 200, 85), "uri": "https://example.com"})
            document.xref_set_key(document.pdf_catalog(), "OpenAction", f"[{page.xref} 0 R /Fit]")
        elif kind == "javascript":
            document.xref_set_key(document.pdf_catalog(), "OpenAction", "<< /S /JavaScript /JS (app.alert\\(1\\)) >>")
        elif kind == "launch":
            document.xref_set_key(document.pdf_catalog(), "OpenAction", "<< /S /Launch /F (evil.exe) >>")
        elif kind == "embedded":
            document.embfile_add("payload.exe", b"MZexecutable")
        return document.tobytes(deflate=True, use_objstms=1)


def test_scanner_pdf_metadata_annotations_and_navigation_are_safe():
    content, mime = validate_file(pdf(), "application/pdf", None)
    assert mime == "application/pdf"
    with fitz.open(stream=content, filetype="pdf") as document:
        assert document.page_count == 1
        assert not document[0].get_links()
        assert not list(document[0].annots() or [])
        assert "Synthetic scanned identity" in document[0].get_text()
        assert document.xref_get_key(document.pdf_catalog(), "OpenAction")[0] == "null"


@pytest.mark.parametrize("kind", ["javascript", "launch", "embedded"])
def test_active_pdf_objects_are_rejected(kind):
    with pytest.raises(ValidationError):
        validate_file(pdf(kind), "application/pdf", None)


def test_password_protected_scanner_pdf_keeps_password_handling():
    with fitz.open(stream=pdf(), filetype="pdf") as document:
        encrypted = document.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="owner-password", user_pw="user-password")
    with pytest.raises(ValidationError, match="password"):
        validate_file(encrypted, "application/pdf", None)
    content, _ = validate_file(encrypted, "application/pdf", "user-password")
    with fitz.open(stream=content, filetype="pdf") as document:
        assert not document.needs_pass


@pytest.mark.parametrize("data,mime", [(b"MZexecutable", "application/pdf"), (b"%PDF-broken", "application/pdf"), (b"#!/bin/sh", "image/jpeg"), (pdf(), "image/png")])
def test_malformed_executable_and_mismatched_content_rejected(data, mime):
    with pytest.raises(ValidationError):
        validate_file(data, mime, None)


@pytest.mark.parametrize("fmt,mime", [("JPEG", "image/jpeg"), ("PNG", "image/png")])
def test_images_decode_and_strip_metadata(fmt, mime):
    output = io.BytesIO()
    Image.new("RGB", (24, 24)).save(output, format=fmt)
    data, detected = validate_file(output.getvalue(), mime, None)
    assert detected == mime
    with Image.open(io.BytesIO(data)) as image:
        assert image.size == (24, 24)


async def test_publish_sequential_idempotent_keys_and_counter_recovery(client, mock_db, owner_headers):
    payload = configuration()
    first = await client.post(PATH, headers=owner_headers, json=payload)
    assert first.status_code == 200, first.text
    form = first.json()["data"]
    stored = await mock_db.partner_kyc_forms.find_one({"_id": ObjectId(form["id"])})
    retry = await client.post(PATH, headers=owner_headers, json=payload)
    assert retry.status_code == 200 and retry.json()["data"]["id"] == form["id"]
    changed_key = await client.post(PATH, headers=owner_headers, json={**payload, "retention_days": 100})
    assert changed_key.status_code == 409
    # Reproduce the old allocator's sequential duplicate-version failure.
    await mock_db.counters.delete_one({"_id": "partner_kyc_form"})
    second_payload = configuration(base_form_version_id=form["id"], retention_days=100)
    second = await client.post(PATH, headers=owner_headers, json=second_payload)
    assert second.status_code == 200, second.text
    assert second.json()["data"]["form_version"] == form["form_version"] + 1
    stale = await client.post(PATH, headers=owner_headers, json=configuration(base_form_version_id=form["id"]))
    assert stale.status_code == 409
    assert await mock_db.partner_kyc_forms.count_documents({}) == 2
    assert await mock_db.partner_kyc_forms.find_one({"_id": stored["_id"]}) == stored
    late_retry = await client.post(PATH, headers=owner_headers, json=payload)
    assert late_retry.status_code == 200 and late_retry.json()["data"]["id"] == form["id"]
    assert await mock_db.partner_kyc_forms.count_documents({}) == 2


async def test_changed_configuration_preserves_compatible_uploads_and_revalidates(client, mock_db, owner_headers, private_store):
    partner, headers, first, payload = await configured_kyc(client, owner_headers, agreement_required=False)
    next_config = configuration(base_form_version_id=first["id"], fields=first["fields"] + [{"key": "custom_required", "label": "New required field", "field_type": "text", "required": True}])
    second = await client.post(PATH, headers=owner_headers, json=next_config)
    assert second.status_code == 200, second.text
    stale = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert stale.status_code == 409
    payload["form_version_id"] = second.json()["data"]["id"]
    missing = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert missing.status_code == 422, missing.text
    assert "custom_required" in missing.json()["error"]["details"]["field_errors"]
    payload["answers"]["custom_required"] = "Reviewed new requirement"
    saved = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    assert saved.json()["data"]["document_ids"] == payload["document_ids"]
    historical = await mock_db.partner_kyc_submissions.find_one({"partner_id": partner["id"]})
    assert historical["form_version_id"] == payload["form_version_id"]
    assert historical["accepted_agreement_ids"] == []


async def test_upload_content_fallback_limits_and_field_requirements(client, owner_headers, private_store):
    _, headers, form, _ = await configured_kyc(client, owner_headers, agreement_required=False)
    url = "/api/v1/referral-partners/me/kyc/documents"
    data = {"field_key": "pan_document", "form_version_id": form["id"], "consent": "true"}
    for filename, content, mime in [("scan.pdf", pdf(), "application/pdf"), ("scan.pdf", pdf(), "application/octet-stream")]:
        response = await client.post(url, headers=headers, data=data, files={"file": (filename, content, mime)})
        assert response.status_code == 200, response.text
        assert "s3_key" not in response.json()["data"]
    for fmt, mime in [("JPEG", "image/jpeg"), ("PNG", "image/png")]:
        image = io.BytesIO()
        Image.new("RGB", (24, 24)).save(image, format=fmt)
        response = await client.post(url, headers=headers, data=data, files={"file": ("photo.jpg" if fmt == "JPEG" else "photo.png", image.getvalue(), mime)})
        assert response.status_code == 200, response.text
        assert response.json()["data"]["content_type"] == mime
    for content, mime in [(b"", "application/pdf"), (b"MZfake", "application/pdf"), (b"x" * (5 * 1024 * 1024 + 1), "application/pdf"), (pdf(), "image/png")]:
        response = await client.post(url, headers=headers, data=data, files={"file": ("bad.pdf", content, mime)})
        assert response.status_code == 422, response.text
    response = await client.post(url, headers=headers, data={**data, "field_key": "selfie"}, files={"file": ("scan.pdf", pdf(), "application/pdf")})
    assert response.status_code == 422, response.text


async def test_real_simultaneous_publish_is_idempotent_and_conflicts_are_controlled(partner_replica_db, client, mock_db, owner_headers):
    from app.config.database import get_database
    from app.features.referral_partner_management.indexes import (
        ensure_referral_partner_management_indexes,
    )

    db = partner_replica_db
    await ensure_referral_partner_management_indexes(db)
    for name in await mock_db.list_collection_names():
        rows = await mock_db[name].find({}).to_list(None)
        if rows:
            await db[name].insert_many(rows)
    # Precreate the receipt collection outside transactions, as startup is not under test.
    await db.create_collection("partner_kyc_publish_requests")
    client._transport.app.dependency_overrides[get_database] = lambda: db
    payload = configuration()
    results = await asyncio.gather(*(client.post(PATH, headers=owner_headers, json=payload) for _ in range(2)))
    assert [result.status_code for result in results] == [200, 200]
    assert results[0].json()["data"]["id"] == results[1].json()["data"]["id"]
    base = results[0].json()["data"]["id"]
    results = await asyncio.gather(*(client.post(PATH, headers=owner_headers, json=configuration(base_form_version_id=base, retention_days=days)) for days in (100, 200)))
    assert sorted(result.status_code for result in results) == [200, 409]
    assert await db.partner_kyc_forms.count_documents({}) == 2
