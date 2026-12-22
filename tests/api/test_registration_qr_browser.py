"""Real QR -> OTP/PIN -> product -> draft -> documents -> submission journey."""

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
from app.features.public_qr.service import PermanentQR
from test_customer import _seed_product_and_form, _seed_workflow_definitions
from test_registration_qr_onboarding import partner_replica_db as replica_fixture
from test_registration_qr_onboarding import pin_mongo as mongo_fixture
from test_registration_qr_onboarding import registration as registration_fixture

partner_replica_db = replica_fixture
pin_mongo = mongo_fixture
registration = registration_fixture


@pytest.mark.skipif(
    os.environ.get("AFS_QR_BROWSER_CHECK") != "1",
    reason="Opt-in isolated registration browser",
)
async def test_complete_new_and_existing_qr_registration_browser(
    registration, mock_redis, monkeypatch
):
    client, db, sent = registration
    monkeypatch.setattr(pin_service.secrets, "randbelow", lambda n: 8621)
    await _seed_product_and_form(db)
    await _seed_workflow_definitions(db)
    owner = User(mobile="9000000044", role="owner")
    owner.id = str(
        (await db.users.insert_one(owner.model_dump(exclude={"id"}))).inserted_id
    )
    session = await AuthService(db, mock_redis).issue_session(
        user=owner,
        ctx=RequestContext(ip_address="127.0.0.1", user_agent="isolated-qr-browser"),
        login_method="password",
    )

    def port():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            return listener.getsockname()[1]

    root = Path(__file__).resolve().parents[2]
    node = str(root / "frontend/node_modules/.cache/voice-node22/node.exe")
    api_port, ui_port = port(), port()
    from app.config.settings import get_settings

    monkeypatch.setattr(
        get_settings(), "frontend_base_url", f"http://127.0.0.1:{ui_port}"
    )
    qr = await PermanentQR(db).generate("registration", owner)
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
        env = dict(
            os.environ,
            AFS_QR_API_PORT=str(api_port),
            AFS_QR_UI_PORT=str(ui_port),
            AFS_QR_REGISTRATION_WORLD=json.dumps(
                {
                    "qr_id": qr["public_id"],
                    "qr_url": qr["url"],
                    "owner_refresh": session.refresh_token,
                    "mobile": "9000000088",
                }
            ),
        )
        browser = await asyncio.create_subprocess_exec(
            node,
            str(root / "scripts/registration-qr-browser-check.mjs"),
            env=env,
            cwd=root,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(browser.communicate(), 240)
        assert browser.returncode == 0, output.decode(errors="replace")
        assert len(sent) >= 1
        customer = await db.users.find_one({"mobile": "9000000088"})
        assert customer["registration_source"] == "qr_customer"
        apps = await db.applications.find({"user_id": str(customer["_id"])}).to_list(5)
        assert len(apps) == 2 and {a["status"] for a in apps} == {"draft", "submitted"}
        assert all(a["submission_source"] == "qr_customer" for a in apps)
        assert len({a["customer_id"] for a in apps}) == 1
        assert await db.application_documents.count_documents({}) == 1
        (
            root
            / "frontend/node_modules/.cache/common-qr-validation/registration/results.json"
        ).write_text(output.decode(), encoding="utf-8")
        print(output.decode())
    finally:
        for process in (browser, preview):
            if process and process.returncode is None:
                process.terminate()
                await process.wait()
        server.should_exit = True
        await serving
