"""Disposable confirmed-event recovery and full/partial accounting contracts."""

import asyncio
from uuid import uuid4

import pytest
from app.features.referral_partner_management.payment_beneficiary import upi_payment_uri
from app.features.referral_partner_management.upi import normalize_upi
from app.utils.datetime import utc_now
from test_global_financial_visibility import global_world as world_fixture
from test_global_financial_visibility import mock_db as mongo_fixture
from test_global_financial_visibility import partner_replica_db as replica_fixture
from test_global_financial_visibility import private_store as store_fixture
from test_portal_sync_visibility import request

global_world = world_fixture
mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture


@pytest.mark.parametrize(
    "value",
    [
        "9876543210@ybl",
        "9876543210@ibl",
        "9876543210@axl",
        "9876543210@paytm",
        "9876543210@oksbi",
        "viki@okhdfcbank",
        "rahul.sharma@okaxis",
        "user@upi",
        " A.Name_1-test@NewProvider ",
    ],
)
def test_upi_structural_examples(value):
    assert normalize_upi(value) == value.strip().lower()


@pytest.mark.parametrize(
    "value",
    [
        "",
        "@upi",
        "name@",
        "name",
        "name@@upi",
        "n ame@upi",
        "name@u pi",
        "*%$@upi",
        "a" * 256 + "@upi",
    ],
)
def test_invalid_upi(value):
    from app.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        normalize_upi(value)


def test_exact_uri_encoding_and_amount():
    from urllib.parse import parse_qs, urlparse

    uri = upi_payment_uri(
        " Viki@okhdfcbank ", "Name & Co", "1000.01", "Commission A & B"
    )
    parsed = urlparse(uri)
    assert parsed.scheme == "upi" and parsed.netloc == "pay"
    assert parse_qs(parsed.query) == {
        "pa": ["viki@okhdfcbank"],
        "pn": ["Name & Co"],
        "am": ["1000.01"],
        "cu": ["INR"],
        "tn": ["Commission A & B"],
    }


async def test_reconcile_stored_events_and_full_partial_payments(
    client, mock_db, owner_headers, global_world, monkeypatch
):
    apps = global_world["apps"]
    original = await mock_db.commission_entries.find({}).to_list(None)
    # Simulate missing historical postings only in this disposable test database.
    missing = []
    for app in apps[:2]:
        case = await mock_db.application_workflows.find_one(
            {"application_id": app["id"]}
        )
        ledger = next(row for row in original if row["case_id"] == str(case["_id"]))
        missing.append(ledger)
        await mock_db.commission_entries.delete_one({"_id": ledger["_id"]})
    endpoint = "/referral-partners/portal/commission-reconciliation"
    preview = await request(
        client,
        "post",
        endpoint,
        owner_headers,
        {
            "record_type": "application",
            "records": [{"id": app["id"]} for app in apps],
            "apply": False,
        },
    )
    assert preview["counts"]["eligible"] == 2
    assert preview["counts"]["existing_financial_history_preserved"] == 6
    payload = {
        "record_type": "application",
        "records": [
            {"id": row["id"], "version": row["version"]} for row in preview["records"]
        ],
        "apply": True,
    }
    raced_recovery = await asyncio.gather(
        *(
            client.post("/api/v1" + endpoint, headers=owner_headers, json=payload)
            for _ in range(2)
        )
    )
    assert any(response.status_code == 200 for response in raced_recovery)
    assert all(response.status_code in {200, 409} for response in raced_recovery)
    assert await mock_db.commission_entries.count_documents({}) == 8
    for prior in original[2:]:
        assert await mock_db.commission_entries.find_one({"_id": prior["_id"]}) == prior
    for old in missing:
        recovered = await mock_db.commission_entries.find_one(
            {"case_id": old["case_id"]}
        )
        assert recovered["earned_minor"] == old["earned_minor"]
        assert recovered["postings"][0]["rate"] == old["postings"][0]["rate"]
        assert recovered["postings"][0]["rule_id"] == old["postings"][0]["rule_id"]
    await request(client, "post", endpoint, owner_headers, payload)
    assert await mock_db.commission_entries.count_documents({}) == 8
    case = await mock_db.application_workflows.find_one(
        {"application_id": apps[0]["id"]}
    )
    ledger = await mock_db.commission_entries.find_one({"case_id": str(case["_id"])})
    base = f"/referral-partners/portal/ledger/{ledger['_id']}"
    approved = await request(
        client,
        "post",
        base + "/action",
        owner_headers,
        {
            "request_key": str(uuid4()),
            "version": ledger["version"],
            "action": "approve",
            "reason": "Synthetic confirmed evidence",
        },
    )
    preparation = await request(
        client, "get", base + "/payment-preparation", owner_headers
    )
    assert preparation["outstanding_minor"] == 198000
    assert preparation["beneficiary"]["bank_qr"] is None
    assert preparation["beneficiary"]["upi_qr"] is None
    assert "123456789012" not in str(preparation)
    assert (
        await client.get(
            "/api/v1" + base + "/payment-preparation",
            headers=apps[0]["partner_headers"],
        )
    ).status_code == 403
    payment = {
        "request_key": str(uuid4()),
        "version": approved["version"],
        "amount": "1000.00",
        "payment_type": "partial",
        "payment_date": utc_now().isoformat(),
        "method": "upi",
        "reference": "SYNTHETIC-PART-1",
        "confirmed": True,
    }
    result = await request(client, "post", base + "/payments", owner_headers, payment)
    assert result["paid_minor"] == 100000 and len(result["payments"]) == 1
    assert (await request(client, "post", base + "/payments", owner_headers, payment))[
        "paid_minor"
    ] == 100000
    prep = await request(client, "get", base + "/payment-preparation", owner_headers)
    assert prep["outstanding_minor"] == 98000
    stale = {
        **payment,
        "request_key": str(uuid4()),
        "amount": "980.00",
        "payment_type": "full",
        "reference": "SYNTHETIC-FULL-2",
    }
    assert (
        await client.post(
            "/api/v1" + base + "/payments", headers=owner_headers, json=stale
        )
    ).status_code == 409
    full = {**stale, "version": prep["version"]}
    results = await asyncio.gather(
        *(
            client.post(
                "/api/v1" + base + "/payments",
                headers=owner_headers,
                json={
                    **full,
                    "request_key": str(uuid4()),
                    "reference": f"SYNTHETIC-FINAL-{index}",
                },
            )
            for index in range(2)
        )
    )
    assert sum(response.status_code == 200 for response in results) == 1
    saved = await mock_db.commission_entries.find_one({"_id": ledger["_id"]})
    assert saved["paid_minor"] == 198000 and len(saved["payments"]) == 2
    assert saved["earned_minor"] == 198000
    assert (await request(client, "get", base + "/payment-preparation", owner_headers))[
        "outstanding_minor"
    ] == 0
    # UPI changes now require KYC review. Approved payment details remain effective.
    before = await mock_db.partner_kyc.find_one(
        {"partner_id": apps[0]["partner"]["id"]}
    )
    update = await request(
        client,
        "put",
        "/referral-partners/me/kyc/upi",
        apps[0]["partner_headers"],
        {"version": before["version"], "upi_id": " New.Name@NewHandle "},
    )
    assert update["pending_update"] is True and update["upi_verified"] is False
    after = await mock_db.partner_kyc.find_one({"_id": before["_id"]})
    assert after["status"] == "pending" and before["status"] == "approved"
    assert after["approved_baseline"]["status"] == "approved"
    assert after["document_ids"] == before["document_ids"]
    import json

    from app.security.encryption import decrypt

    old_answers = json.loads(decrypt(before["answers_encrypted"]))
    new_answers = json.loads(decrypt(after["answers_encrypted"]))
    assert update["upi_id"] == old_answers["upi_id"]
    assert new_answers["upi_id"] == "new.name@newhandle"
    assert json.loads(decrypt(after["approved_baseline"]["answers_encrypted"])) == old_answers
    assert {key: value for key, value in old_answers.items() if key != "upi_id"} == {
        key: value for key, value in new_answers.items() if key != "upi_id"
    }
    second_case = await mock_db.application_workflows.find_one(
        {"application_id": apps[1]["id"]}
    )
    second = await mock_db.commission_entries.find_one(
        {"case_id": str(second_case["_id"])}
    )
    second_base = f"/referral-partners/portal/ledger/{second['_id']}"
    await request(
        client,
        "post",
        second_base + "/action",
        owner_headers,
        {
            "request_key": str(uuid4()),
            "version": second["version"],
            "action": "approve",
            "reason": "Synthetic multiple partial payments",
        },
    )
    for index, amount in enumerate(["500.00", "700.00", "1000.00"]):
        prep = await request(
            client, "get", second_base + "/payment-preparation", owner_headers
        )
        body = {
            "request_key": str(uuid4()),
            "version": prep["version"],
            "amount": amount,
            "payment_type": "full" if index == 2 else "partial",
            "payment_date": utc_now().isoformat(),
            "method": "bank_transfer",
            "reference": f"SYNTHETIC-MULTIPLE-{index}",
            "confirmed": True,
        }
        result = await request(
            client, "post", second_base + "/payments", owner_headers, body
        )
        assert len(result["payments"]) == index + 1
    assert result["paid_minor"] == result["earned_minor"] == 220000
    assert (
        await client.post(
            "/api/v1" + endpoint, headers=apps[0]["partner_headers"], json=payload
        )
    ).status_code == 403
    # Future-provider adapter contract: fresh matched evidence can produce the
    # exact encoded URI; stale evidence/outage remains unavailable. No real
    # verification/payment service is contacted by this synthetic test adapter.
    import base64
    import io
    from datetime import timedelta
    from urllib.parse import parse_qs, urlparse

    from app.features.auth.models import User
    from app.features.referral_partner_management import (
        payment_beneficiary,
        payment_provider,
    )
    from PIL import Image

    class SyntheticProvider:
        stale = False
        unavailable = False

        async def verify_upi(self, address):
            if self.unavailable:
                raise payment_provider.PaymentProviderUnavailable()
            return payment_provider.VerifiedUpiPayee(
                address,
                "Synthetic & Beneficiary",
                utc_now() - timedelta(minutes=10) if self.stale else utc_now(),
            )

        async def bank_transfer_qr(self, bank_details, amount_minor, reference):
            return None  # No bank format is invented by the adapter contract.

    provider = SyntheticProvider()
    monkeypatch.setattr(payment_provider, "get_payment_qr_provider", lambda: provider)
    encoded = []
    original_qr = payment_beneficiary.qr_png

    def capture_uri(payload):
        encoded.append(payload)
        return original_qr(payload)

    monkeypatch.setattr(payment_beneficiary, "qr_png", capture_uri)
    actor = User.model_validate(await mock_db.users.find_one({"role": "owner"}))
    detail = await payment_beneficiary.beneficiary(
        mock_db,
        actor,
        apps[0]["partner"]["id"],
        amount="1000.01",
        reference="Synthetic A & B",
        method="upi",
    )
    assert detail["upi_verified"] and detail["upi_qr"].startswith(
        "data:image/png;base64,"
    )
    Image.open(io.BytesIO(base64.b64decode(detail["upi_qr"].split(",", 1)[1]))).verify()
    assert parse_qs(urlparse(encoded[-1]).query)["am"] == ["1000.01"]
    assert parse_qs(urlparse(encoded[-1]).query)["pn"] == ["Synthetic & Beneficiary"]
    provider.stale = True
    assert (
        await payment_beneficiary.beneficiary(
            mock_db, actor, apps[0]["partner"]["id"], amount="1000.01", method="upi"
        )
    )["upi_qr"] is None
    provider.stale = False
    provider.unavailable = True
    unavailable = await payment_beneficiary.beneficiary(
        mock_db, actor, apps[0]["partner"]["id"], amount="1000.01", method="upi"
    )
    assert (
        unavailable["upi_qr"] is None
        and "QR unavailable" in unavailable["upi_qr_unavailable_reason"]
    )
