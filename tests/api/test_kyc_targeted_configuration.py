"""Focused KYC configuration and agreement parser checks."""
import fitz
import pytest
from pydantic import ValidationError as SchemaError

from app.core.exceptions import ValidationError
from app.features.referral_partner_management.kyc import validate_file
from app.features.referral_partner_management.kyc_schemas import (
    KycConfiguration,
    KycField,
)


def config(**kwargs):
    return KycConfiguration(retention_days=365, retention_policy="Private retention policy", **kwargs)


def test_legacy_agreement_default_and_optional_persistence():
    assert config().agreement_required is True
    value = config(agreement_required=False)
    assert KycConfiguration.model_validate(value.model_dump()).agreement_required is False


@pytest.mark.parametrize("required,hidden", [(False, False), (True, False), (False, True)])
def test_custom_checkbox_roundtrip(required, hidden):
    value = config()
    value.fields.append(KycField(key="custom", label="Custom", required=required, hidden=hidden))
    saved = KycConfiguration.model_validate(value.model_dump())
    assert (saved.fields[-1].required, saved.fields[-1].hidden) == (required, hidden)


def test_hidden_required_rejected():
    value = config()
    value.fields.append(KycField(key="custom", label="Custom", required=True, hidden=True))
    with pytest.raises(SchemaError, match="cannot be hidden"):
        KycConfiguration.model_validate(value.model_dump())


def test_protected_identity_remains_required():
    value = config()
    value.fields[0].required = False
    with pytest.raises(SchemaError, match="Protected KYC"):
        KycConfiguration.model_validate(value.model_dump())


def pdf(uri=None):
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 72), "Synthetic agreement")
        if uri:
            page.insert_link({"kind": fitz.LINK_URI, "from": fitz.Rect(70, 70, 200, 90), "uri": uri})
        return doc.tobytes()


def test_agreement_pdf_allows_safe_web_annotation():
    content, mime = validate_file(pdf("https://example.com/terms"), "application/pdf", None, agreement=True)
    assert content.startswith(b"%PDF-") and mime == "application/pdf"
    with fitz.open(stream=content, filetype="pdf") as document:
        assert not document[0].get_links()
    content, _ = validate_file(pdf("https://example.com/terms"), "application/pdf", None)
    with fitz.open(stream=content, filetype="pdf") as document:
        assert not document[0].get_links()


@pytest.mark.parametrize("data,mime", [(b"%PDF-broken", "application/pdf"), (pdf(), "image/png"), (b"plain text", "application/pdf")])
def test_invalid_pdf_rejected(data, mime):
    with pytest.raises(ValidationError):
        validate_file(data, mime, None, agreement=True)


def test_unsafe_agreement_link_rejected():
    with pytest.raises(ValidationError):
        validate_file(pdf("file:///private.txt"), "application/pdf", None, agreement=True)
