"""Read-only payment aids using current encrypted KYC, never payment confirmation."""

import asyncio
import base64
import io
import json
from urllib.parse import urlencode

import qrcode
from pydantic import BaseModel, Field, field_validator

from app.core.exceptions import ConflictError, ValidationError
from app.features.referral_partner_management.kyc import PartnerKycService, audit
from app.features.referral_partner_management.upi import normalize_upi
from app.security.encryption import decrypt, encrypt
from app.utils.datetime import ensure_utc, utc_now


class UpiUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    version: int = Field(ge=1)
    upi_id: str

    @field_validator("upi_id")
    @classmethod
    def normalize(cls, value):
        return normalize_upi(value)


async def update_own_upi(db, actor, payload):
    service = PartnerKycService(db)
    async with await db.client.start_session() as session, session.start_transaction():
        partner = await service.partner(actor, session=session)
        row = await db.partner_kyc.find_one(
            {"partner_id": str(partner["_id"]), "version": payload.version}, session=session
        )
        if not row or row["status"] != "approved":
            raise ConflictError(
                "Use the existing KYC form for pending submissions, or reload approved KYC before updating UPI."
            )
        if row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now():
            raise ConflictError("Expired KYC requires the existing renewal process.")
        answers = json.loads(decrypt(row["answers_encrypted"]))
        if answers.get("upi_id") == payload.upi_id:
            return await beneficiary(db, actor)
        await service.archive_approved(row, actor, session)
        baseline = {key: value for key, value in row.items() if key not in {"_id", "approved_baseline"}}
        answers["upi_id"] = payload.upi_id
        result = await db.partner_kyc.update_one(
            {"_id": row["_id"], "version": payload.version},
            {
                "$set": {
                    "answers_encrypted": encrypt(json.dumps(answers)),
                    "approved_baseline": baseline,
                    "status": "pending",
                    "has_draft_changes": True,
                    "updated_at": utc_now(),
                    "upi_verified_at": None,
                    "upi_verified_value_digest": None,
                },
                "$inc": {"version": 1},
                "$pull": {"verified_fields": "upi_id"},
            },
            session=session,
        )
        if result.modified_count != 1:
            raise ConflictError("KYC changed. Reload before updating UPI.")
        await audit(
            db,
            session,
            actor,
            "partner_kyc_update_started",
            partner_id=str(partner["_id"]),
            ownership_verified=False,
        )
    return await beneficiary(db, actor)


async def beneficiary(db, actor, partner_id=None, *, amount=None, reference="", method=None):
    partner = await PartnerKycService(db).partner(actor, partner_id)
    row = await db.partner_kyc.find_one({"partner_id": str(partner["_id"])})
    revision = (row or {}).get("version", 1)
    pending_update = bool((row or {}).get("approved_baseline"))
    row = (row or {}).get("approved_baseline") or row
    expired = row and row.get("retention_until") and ensure_utc(row["retention_until"]) <= utc_now()
    answers = (
        json.loads(decrypt(row["answers_encrypted"]))
        if row and row.get("answers_encrypted") and not expired
        else {}
    )
    upi = None
    try:
        upi = normalize_upi(answers.get("upi_id"))
    except ValidationError:
        pass
    # No live VPA verification provider exists. Saved/structurally valid is not
    # verified; never invent verification from an Owner KYC checkbox.
    result = {
        "partner_id": str(partner["_id"]),
        "version": revision,
        "pending_update": pending_update,
        "account_holder": answers.get("account_holder"),
        "bank_name": answers.get("bank_name"),
        "masked_account_number": "****" + str(answers["account_number"])[-4:]
        if answers.get("account_number")
        else None,
        "ifsc": answers.get("ifsc"),
        "upi_id": upi,
        "upi_format_valid": bool(upi),
        "upi_verified": False,
        "upi_qr": None,
        "bank_qr": None,
    }
    result["bank_qr_unavailable_reason"] = (
        "QR unavailable – verification/provider integration required. Use the saved bank details and verify the beneficiary in your banking app."
    )
    result["upi_qr_unavailable_reason"] = (
        "QR unavailable – verification/provider integration required."
        if upi
        else "UPI ID missing. QR unavailable – verification/provider integration required."
    )
    from datetime import timedelta

    from app.features.referral_partner_management.payment_provider import (
        PaymentProviderUnavailable,
        get_payment_qr_provider,
    )

    provider = get_payment_qr_provider()
    if provider is not None:
        try:
            if upi and method in {None, "upi"}:
                verified = await asyncio.wait_for(provider.verify_upi(upi), timeout=3)
                if (
                    verified
                    and normalize_upi(verified.upi_id) == upi
                    and verified.verified_at.tzinfo
                    and utc_now() - timedelta(minutes=5)
                    <= ensure_utc(verified.verified_at)
                    <= utc_now()
                    and verified.display_name.strip()
                ):
                    result["upi_verified"] = True
                    if amount is not None:
                        result["upi_qr"] = qr_png(
                            upi_payment_uri(upi, verified.display_name, amount, reference)
                        )
                    else:
                        result["upi_qr"] = qr_png(
                            "upi://pay?"
                            + urlencode({"pa": upi, "pn": verified.display_name[:99], "cu": "INR"})
                        )
                    result["upi_qr_unavailable_reason"] = ""
            if method in {None, "bank_transfer"} and all(
                answers.get(key)
                for key in ("account_holder", "bank_name", "account_number", "ifsc")
            ):
                from app.features.referral_partner_management.finance import minor

                bank_payload = await asyncio.wait_for(
                    provider.bank_transfer_qr(
                        {
                            key: answers[key]
                            for key in ("account_holder", "bank_name", "account_number", "ifsc")
                        },
                        minor(amount) if amount is not None else None,
                        reference,
                    ),
                    timeout=3,
                )
                if bank_payload and len(bank_payload) <= 4096:
                    result["bank_qr"] = qr_png(bank_payload)
                    result["bank_qr_unavailable_reason"] = ""
        except (PaymentProviderUnavailable, TimeoutError, OSError, ValidationError, ValueError):
            # Verification/provider outages cannot block manual confirmation or
            # disclose provider credentials, full bank numbers or error payloads.
            result.update(
                upi_verified=False,
                upi_qr=None,
                bank_qr=None,
                upi_qr_unavailable_reason="QR unavailable – verification/provider integration required.",
                bank_qr_unavailable_reason="QR unavailable – verification/provider integration required.",
            )
    return result


def upi_payment_uri(upi_id, payee_name, amount, reference):
    """Only for use after supported beneficiary verification is integrated."""
    from decimal import Decimal

    from app.features.referral_partner_management.finance import minor

    paise = minor(amount)
    if (
        paise <= 0
        or Decimal(str(amount)) != Decimal(paise) / 100
        or not str(payee_name or "").strip()
    ):
        raise ValidationError("A positive payment and beneficiary display name are required.")
    return "upi://pay?" + urlencode(
        {
            "pa": normalize_upi(upi_id),
            "pn": str(payee_name).strip()[:99],
            "am": f"{paise // 100}.{paise % 100:02d}",
            "cu": "INR",
            "tn": str(reference)[:100],
        }
    )


def qr_png(payload):
    buffer = io.BytesIO()
    qrcode.make(payload).save(buffer, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
