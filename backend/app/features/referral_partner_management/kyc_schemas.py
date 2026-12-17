"""Partner-only KYC contracts; customer product schemas remain authoritative for referrals."""

from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.features.customer.models import FieldCondition, FieldValidation

KycState = Literal["pending", "submitted", "under_review", "reupload_required", "approved", "rejected", "suspended"]


class KycField(BaseModel):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    label: str = Field(min_length=1, max_length=150)
    field_type: Literal["text", "number", "email", "mobile", "date", "dropdown", "radio", "checkbox", "address", "file", "image", "pdf", "signature"] = "text"
    required: bool = True
    hidden: bool = False
    help_text: str = Field(default="", max_length=500)
    options: list[str] = Field(default_factory=list, max_length=100)
    visible_when: FieldCondition | None = None
    validation: FieldValidation | None = None
    allowed_types: list[Literal["application/pdf", "image/jpeg", "image/png"]] = Field(default_factory=lambda: ["application/pdf", "image/jpeg", "image/png"])
    max_size_mb: int = Field(default=5, ge=1, le=10)


def default_fields() -> list[KycField]:
    def field(key, label, kind="text", **kwargs):
        return KycField(key=key, label=label, field_type=kind, **kwargs)

    def condition(key, value):
        return FieldCondition(field_key=key, value=value)

    return [
        field("full_name", "Full Name"), field("mobile", "Mobile Number", "mobile"),
        field("email", "Email Address", "email", required=False),
        field("date_of_birth", "Date of Birth", "date"),
        field("gender", "Gender", "dropdown", required=False, options=["Male", "Female", "Other"]),
        field("pan_number", "PAN Number", validation=FieldValidation(format="pan", auto_uppercase=True, trim=True)),
        field("account_holder", "Account Holder Name"), field("bank_name", "Bank Name"),
        field("account_number", "Bank Account Number"), field("confirm_account_number", "Confirm Account Number"),
        field("ifsc", "IFSC Code", validation=FieldValidation(format="ifsc", auto_uppercase=True, trim=True)),
        field("bank_mobile", "Bank-linked Mobile", "mobile"), field("passbook", "Bank Passbook", "file"),
        field("upi_id", "UPI ID", help_text="Name or mobile-based UPI ID. Format validation does not verify ownership."),
        field("aadhaar_type", "Aadhaar Document Type", "dropdown", options=["pdf", "images"]),
        field("aadhaar_pdf", "Masked e-Aadhaar PDF", "pdf", visible_when=condition("aadhaar_type", "pdf"), allowed_types=["application/pdf"]),
        field("aadhaar_front", "Masked Aadhaar Front", "image", visible_when=condition("aadhaar_type", "images"), allowed_types=["image/jpeg", "image/png"]),
        field("aadhaar_back", "Masked Aadhaar Back", "image", visible_when=condition("aadhaar_type", "images"), allowed_types=["image/jpeg", "image/png"]),
        field("pan_document", "PAN Front", "file"),
        field("current_address", "Current Address", "address"),
        field("same_address", "Permanent Address Same as Current", "checkbox", required=False),
        field("permanent_address", "Permanent Address", "address"),
        field("residence_type", "House Ownership Type", "radio", options=["own", "rented"]),
        field("own_proof_type", "Address Proof Type", "dropdown", visible_when=condition("residence_type", "own"), options=["Electricity Bill", "Voter ID", "Other Government Address Proof"]),
        field("own_proof", "Own House Address Proof", "file", visible_when=condition("residence_type", "own")),
        field("rental_agreement", "Rental Agreement", "file", visible_when=condition("residence_type", "rented")),
        field("selfie", "Recent Photograph", "image", allowed_types=["image/jpeg", "image/png"]),
        field("signature", "Signature", "signature", allowed_types=["image/jpeg", "image/png"]),
        field("consent", "I consent to private KYC collection and reviewer access", "checkbox"),
    ]


class KycConfiguration(BaseModel):
    fields: list[KycField] = Field(default_factory=default_fields, min_length=1, max_length=100)
    agreement_required: bool = True
    agreement_ids: list[str] = Field(default_factory=list, max_length=20)
    aadhaar_format: Literal["either", "pdf", "images"] = "either"
    retention_days: int = Field(ge=1, le=3650)
    retention_policy: str = Field(min_length=10, max_length=3000)
    retention_policy_approved: bool = False

    @model_validator(mode="after")
    def protect_controls(self):
        keys = [field.key for field in self.fields]
        if len(set(keys)) != len(keys):
            raise ValueError("KYC field keys must be unique.")
        by_key = {field.key: field for field in self.fields}
        for protected in default_fields():
            current = by_key.get(protected.key)
            if current is None or current.field_type != protected.field_type or (protected.required and (not current.required or current.hidden)):
                raise ValueError(f"Protected KYC control cannot be removed or disabled: {protected.key}")
            if current.visible_when != protected.visible_when or current.validation != protected.validation:
                raise ValueError(f"Protected KYC validation/condition cannot be changed: {protected.key}")
            if protected.options and not set(current.options).issubset(protected.options):
                raise ValueError(f"Unsupported protected options: {protected.key}")
            if protected.options and not current.options:
                raise ValueError(f"Options are required: {protected.key}")
            if protected.field_type in {"file", "image", "pdf", "signature"} and (not current.allowed_types or not set(current.allowed_types).issubset(protected.allowed_types)):
                raise ValueError(f"Protected document formats cannot be widened: {protected.key}")
        for field in self.fields:
            if field.required and field.hidden:
                raise ValueError(f"Required fields cannot be hidden: {field.key}")
            if field.visible_when and field.visible_when.field_key not in by_key:
                raise ValueError("Conditional field references an unknown field.")
            if field.validation and field.validation.pattern:
                raise ValueError("Custom regexes are not enabled for Partner KYC; use validated format and length rules.")
            seen = {field.key}
            condition = field.visible_when
            while condition:
                if condition.field_key not in by_key:
                    raise ValueError("Conditional field references an unknown field.")
                if condition.field_key in seen:
                    raise ValueError("KYC field conditions cannot form a cycle.")
                seen.add(condition.field_key)
                condition = by_key[condition.field_key].visible_when
        return self


class KycPublish(KycConfiguration):
    request_key: UUID | None = None
    base_form_version_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")


class KycSubmit(BaseModel):
    form_version_id: str
    answers: dict[str, Any]
    document_ids: dict[str, str]
    accepted_agreement_ids: list[str]
    version: int = Field(ge=1)


class AcceptAgreements(BaseModel):
    form_version_id: str
    agreement_ids: list[str] = Field(min_length=1, max_length=20)


class KycReview(BaseModel):
    action: Literal["under_review", "approve", "reject", "reupload_required"]
    reason: str = Field(default="", max_length=1000)
    verified_fields: list[str] = Field(default_factory=list)
    version: int = Field(ge=1)


class DocumentReview(BaseModel):
    submission_id: str | None = None
    action: Literal["approve", "reject", "reupload_required"]
    reason: str = Field(default="", max_length=1000)
    version: int = Field(ge=1)
