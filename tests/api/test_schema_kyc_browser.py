"""All four consumers and KYC publication through local API/production UI only."""

import asyncio
import json
import os
import socket
from pathlib import Path

import httpx
import pytest
import uvicorn
from app.features.auth import pin_service
from app.features.auth.models import User
from app.features.auth.service import AuthService, RequestContext
from bson import ObjectId
from test_customer_pin_registration import registration as registration_fixture
from test_partner_kyc import image_bytes, pdf_bytes
from test_partner_referrals import setup_referral
from test_product_schema_consumers_sync import mock_db as db_fixture
from test_product_schema_consumers_sync import partner_replica_db as replica_fixture
from test_product_schema_consumers_sync import private_store as store_fixture
from test_product_schema_consumers_sync import products as products_fixture
from test_unified_operations import seed_team

mock_db = db_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
products = products_fixture
registration = registration_fixture


@pytest.fixture
async def pin_mongo(mock_db):
    return mock_db


@pytest.mark.skipif(
    os.environ.get("AFS_SCHEMA_KYC_BROWSER") != "1",
    reason="Opt-in owned local browser integration",
)
async def test_four_forms_and_publish_browse_and_submit_new_kyc(
    client,
    mock_db,
    mock_redis,
    owner_headers,
    products,
    registration,
    private_store,
    monkeypatch,
):
    monkeypatch.setattr(pin_service.secrets, "randbelow", lambda n: 8621)
    partner, _, _ = await setup_referral(
        client, mock_db, owner_headers, private_store, monkeypatch
    )
    _, employees = await seed_team(mock_db)
    employee_user = employees[0][1]
    owner_user = User.model_validate(
        await mock_db.users.find_one({"mobile": "9000000001"})
    )
    partner_user = User.model_validate(
        await mock_db.users.find_one({"mobile": partner["mobile"]})
    )
    fresh = await client.post(
        "/api/v1/referral-partners",
        headers=owner_headers,
        json={
            "full_name": "Fresh Schema Partner",
            "mobile": "9874000010",
            "initial_password": "PartnerPass1!",
            "confirm_password": "PartnerPass1!",
        },
    )
    assert fresh.status_code == 200, fresh.text
    fresh_partner = fresh.json()["data"]
    fresh_user = User.model_validate(
        await mock_db.users.find_one({"mobile": "9874000010"})
    )
    tokens = []
    for user in (owner_user, employee_user, partner_user, fresh_user):
        session = await AuthService(mock_db, mock_redis).issue_session(
            user=user,
            ctx=RequestContext(
                ip_address="127.0.0.1", user_agent="schema-browser-test"
            ),
            login_method="password",
        )
        tokens.append(session.refresh_token)
    existing = (
        await client.get(
            "/api/v1/referral-partners/kyc/configuration", headers=owner_headers
        )
    ).json()["data"]
    original_submissions = await mock_db.partner_kyc_submissions.find({}).to_list(None)
    # Create another disposable immutable version for the reported ordering case.
    fields = [dict(f) for f in existing["fields"]]
    upi = next(f for f in fields if f["key"] == "upi_id")
    fields.remove(upi)
    fields.append(upi)
    from uuid import uuid4

    body = {
        **existing,
        "fields": fields,
        "request_key": str(uuid4()),
        "base_form_version_id": existing["id"],
    }
    response = await client.post(
        "/api/v1/referral-partners/kyc/configuration", headers=owner_headers, json=body
    )
    assert response.status_code == 200, response.text
    baseline = response.json()["data"]
    root = Path(__file__).resolve().parents[2]
    assert (root / "frontend/dist/index.html").exists()

    def port():
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]

    api_port, ui_port = port(), port()
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=api_port,
            lifespan="off",
            log_level="error",
        )
    )
    serving = asyncio.create_task(server.serve())
    node = str(root / "frontend/node_modules/.cache/voice-node22/node.exe")
    preview = browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        preview = await asyncio.create_subprocess_exec(
            node,
            "node_modules/vite/bin/vite.js",
            "preview",
            "--host",
            "127.0.0.1",
            "--port",
            str(ui_port),
            "--strictPort",
            cwd=root / "frontend",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        async with httpx.AsyncClient() as local:
            for _ in range(100):
                try:
                    if (
                        await local.get(f"http://127.0.0.1:{ui_port}")
                    ).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                await asyncio.sleep(0.1)
        world = {
            "owner_refresh": tokens[0],
            "employee_refresh": tokens[1],
            "partner_refresh": tokens[2],
            "fresh_partner_refresh": tokens[3],
            "kyc_version": baseline["form_version"],
            "products": [
                {k: v for k, v in p.items() if k != "original"}
                | {
                    "name": p["original"].get("product_name")
                    or (
                        await mock_db.loan_products.find_one({"_id": ObjectId(p["id"])})
                    )["name"]
                }
                for p in products
            ],
        }
        env = dict(
            os.environ,
            AFS_SCHEMA_WORLD=json.dumps(world),
            AFS_SCHEMA_API_PORT=str(api_port),
            AFS_SCHEMA_UI_PORT=str(ui_port),
        )
        browser = await asyncio.create_subprocess_exec(
            node,
            str(root / "scripts/schema-kyc-browser-check.mjs"),
            cwd=root,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(browser.communicate(), 360)
        assert browser.returncode == 0, output.decode(errors="replace")
        result = json.loads(output)
        assert result["consumer_scenarios"] == 12
        assert (
            await mock_db.partner_kyc_submissions.find({}).to_list(None)
            == original_submissions
        )
        active = (
            await client.get(
                "/api/v1/referral-partners/kyc/configuration", headers=owner_headers
            )
        ).json()["data"]
        assert active["id"] == result["kyc_published_id"]
        assert {f["key"]: f for f in active["fields"]} == {
            f["key"]: f for f in baseline["fields"]
        }
        for p in products:
            assert (
                await mock_db.application_form_definitions.find_one(
                    {"_id": ObjectId(p["schema_id"])}
                )
                == p["original"]
            )
        # Complete the newly opened Partner session via real upload/submit APIs.
        session = await AuthService(mock_db, mock_redis).issue_session(
            user=fresh_user,
            ctx=RequestContext(
                ip_address="127.0.0.1", user_agent="schema-browser-submit"
            ),
            login_method="password",
        )
        auth = {"Authorization": "Bearer " + session.access_token}
        document_ids = {}
        for key in (
            "passbook",
            "aadhaar_pdf",
            "pan_document",
            "own_proof",
            "selfie",
            "signature",
        ):
            pdf = key == "aadhaar_pdf"
            upload = await client.post(
                "/api/v1/referral-partners/me/kyc/documents",
                headers=auth,
                data={
                    "field_key": key,
                    "form_version_id": active["id"],
                    "consent": "true",
                },
                files={
                    "file": (
                        "dummy.pdf" if pdf else "dummy.png",
                        pdf_bytes() if pdf else image_bytes(),
                        "application/pdf" if pdf else "image/png",
                    )
                },
            )
            assert upload.status_code == 200, upload.text
            document_ids[key] = upload.json()["data"]["id"]
        for agreement in active["agreement_ids"]:
            assert (
                await client.get(
                    f"/api/v1/referral-partners/me/kyc/documents/{agreement}/content",
                    headers=auth,
                )
            ).status_code == 200
        answers = {
            "full_name": fresh_partner["full_name"],
            "mobile": fresh_user.mobile,
            "date_of_birth": "1990-01-01",
            "pan_number": "ABCDE1234F",
            "account_holder": fresh_partner["full_name"],
            "bank_name": "Dummy Bank",
            "account_number": "123456789012",
            "confirm_account_number": "123456789012",
            "ifsc": "SBIN0000001",
            "upi_id": "dummy.partner@upi",
            "bank_mobile": fresh_user.mobile,
            "aadhaar_type": "pdf",
            "current_address": "Dummy address",
            "permanent_address": "Dummy address",
            "residence_type": "own",
            "own_proof_type": "Electricity Bill",
            "consent": True,
        }
        current = (
            await client.get("/api/v1/referral-partners/me/kyc", headers=auth)
        ).json()["data"]
        submitted = await client.post(
            "/api/v1/referral-partners/me/kyc/submit",
            headers=auth,
            json={
                "version": current["version"],
                "form_version_id": active["id"],
                "answers": answers,
                "document_ids": document_ids,
                "accepted_agreement_ids": active["agreement_ids"],
            },
        )
        assert submitted.status_code == 200, submitted.text
        row = await mock_db.partner_kyc_submissions.find_one(
            {"partner_id": fresh_partner["id"]}
        )
        assert row["form_version_id"] == active["id"]
        result["new_version_submission"] = True
        (
            root
            / "frontend/node_modules/.cache/schema-kyc-validation/browser/results.json"
        ).write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result))
    finally:
        for process in (browser, preview):
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
        server.should_exit = True
        await serving
