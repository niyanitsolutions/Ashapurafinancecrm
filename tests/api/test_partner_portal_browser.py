"""Opt-in real Mongo/API/browser Partner integration with synthetic private storage."""

import asyncio
import base64
import json
import os
import socket
from pathlib import Path

import pytest
from test_customer import _seed_product_and_form
from test_partner_account_creation_mongo import partner_replica_db as replica_fixture
from test_partner_kyc import configured_kyc, image_bytes
from test_partner_kyc import private_store as store_fixture
from test_workflow import _seed_workflow_definitions

partner_replica_db = replica_fixture
private_store = store_fixture


@pytest.mark.skipif(os.environ.get("AFS_PARTNER_BROWSER_CHECK") != "1", reason="Opt-in local Partner browser integration")
@pytest.mark.parametrize("width", [390, 768, 1366, 1920])
async def test_kyc_owner_review_referral_and_financial_browser_journey(partner_replica_db, client, mock_db, mock_redis, owner_headers, private_store, monkeypatch, width):
    import uvicorn
    from app.config.database import get_database
    from app.features.referral_partner_management import portal_service
    from app.features.referral_partner_management.indexes import (
        ensure_referral_partner_management_indexes,
    )

    db = partner_replica_db
    from app.features.auth import pin_service
    from app.features.integrations.airtel_iq import DEFAULTS
    from app.security.encryption import encrypt

    await db.integration_configs.insert_one({"provider": "airtel_iq", "integration_type": "sms", "is_enabled": True, "is_active": True, "is_deleted": False, "config_encrypted": encrypt(json.dumps(DEFAULTS))})
    monkeypatch.setattr(pin_service.secrets, "randbelow", lambda n: 8621)

    async def accepted_sms(*args):
        return {"success": True, "status": "accepted"}

    monkeypatch.setattr(pin_service, "submit", accepted_sms)
    await ensure_referral_partner_management_indexes(db)
    for name in await mock_db.list_collection_names():
        rows = await mock_db[name].find({}).to_list(None)
        if rows:
            await db[name].insert_many(rows)
    app = client._transport.app
    app.dependency_overrides[get_database] = lambda: db
    monkeypatch.setattr(portal_service, "get_s3_client", lambda: private_store)
    rejected, rejected_headers, _, rejected_payload = await configured_kyc(client, owner_headers, mobile="9700030002")
    submitted = await client.post("/api/v1/referral-partners/me/kyc/submit", headers=rejected_headers, json=rejected_payload)
    assert submitted.status_code == 200, submitted.text
    rejected_response = await client.post(f"/api/v1/referral-partners/kyc/review/{rejected['id']}", headers=owner_headers, json={"version": submitted.json()["data"]["version"], "action": "reject", "reason": "Synthetic PAN mismatch"})
    assert rejected_response.status_code == 200, rejected_response.text
    partner, headers, _, payload = await configured_kyc(client, owner_headers)
    saved = await client.put("/api/v1/referral-partners/me/kyc", headers=headers, json=payload)
    assert saved.status_code == 200, saved.text
    product = await _seed_product_and_form(db)
    await _seed_workflow_definitions(db)
    from test_unified_operations import seed_team

    await seed_team(db)
    from app.features.auth.models import User
    from app.features.customer.schemas import CompleteProfileRequest
    from app.features.customer.service import CustomerService
    from app.security.pin import hash_pin
    from app.utils.datetime import utc_now

    customer = User(mobile="9700059901", role="customer", pin_hash=hash_pin("2468"), is_mobile_verified=True, mobile_verified_at=utc_now())
    customer.id = str((await db.users.insert_one(customer.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    await CustomerService(db, None)._create_customer_from_profile(CompleteProfileRequest(full_name="Browser Link Customer"), customer, converted_from_lead_id=None)
    # Isolate the browser's eight real password logins from fixture-seeding
    # logins. The production 10/minute limit remains active throughout the journey.
    await mock_redis.delete("rate_limit:/api/v1/auth/login:127.0.0.1")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        api_port = listener.getsockname()[1]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        ui_port = listener.getsockname()[1]
    root = Path(__file__).resolve().parents[2]
    frontend = Path(os.environ.get("AFS_FRONTEND_VALIDATION_ROOT", str(root / "frontend"))).resolve()
    assert frontend.is_relative_to(root.resolve())
    vite_command = ["preview"] if os.environ.get("AFS_FRONTEND_VALIDATION_ROOT") else []
    if vite_command:
        assert (frontend / "dist/index.html").is_file(), "Build the clean release frontend before browser validation"
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="error", lifespan="off"))
    server_task = asyncio.create_task(server.serve())
    ui = await asyncio.create_subprocess_exec(str(node), "node_modules/vite/bin/vite.js", *vite_command, "--host", "127.0.0.1", "--port", str(ui_port), "--strictPort", cwd=frontend, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
    browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        assert server.started
        environment = dict(os.environ, AFS_PARTNER_UI_PORT=str(ui_port), AFS_PARTNER_API_PORT=str(api_port), AFS_PARTNER_WIDTH=str(width), AFS_PARTNER_ID=partner["id"], AFS_PARTNER_PRODUCT=product["product_id"], AFS_PARTNER_IMAGE=base64.b64encode(image_bytes()).decode())
        browser = await asyncio.create_subprocess_exec(str(node), str(root / "scripts/partner-portal-ui-check.mjs"), cwd=root, env=environment, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output, _ = await asyncio.wait_for(browser.communicate(), 300)
        assert browser.returncode == 0, output.decode(errors="replace")
        result = json.loads(output)
        assert result["kyc_approved"] and result["manual_review_enforced"] and result["partial_payment_recorded"]
        assert await db.commission_entries.count_documents({"portal_ledger": True}) == 1
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        ui.terminate()
        await ui.wait()
        server.should_exit = True
        await server_task
