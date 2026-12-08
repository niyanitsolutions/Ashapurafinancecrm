"""Opt-in real authenticated browser journey for KYC correction versions."""

import asyncio
import base64
import json
import os
import socket
from pathlib import Path

import pytest
import test_partner_account_creation_mongo
import test_partner_kyc

private_store = test_partner_kyc.private_store
partner_replica_db = test_partner_account_creation_mongo.partner_replica_db


@pytest.mark.skipif(
    os.environ.get("AFS_KYC_REVIEW_BROWSER") != "1",
    reason="Opt-in isolated KYC browser journey",
)
@pytest.mark.parametrize("width", [390, 768, 1366])
async def test_document_review_reupload_and_version_history(
    partner_replica_db, client, mock_db, owner_headers, private_store, width
):
    import uvicorn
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
    app = client._transport.app
    app.dependency_overrides[get_database] = lambda: db
    partner, headers, form, payload = await test_partner_kyc.configured_kyc(
        client, owner_headers
    )
    submitted = await client.post(
        "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=payload
    )
    assert submitted.status_code == 200, submitted.text
    snapshot = await db.partner_kyc_submissions.find_one({})

    def port():
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            return listener.getsockname()[1]

    api_port, ui_port = port(), port()
    root = Path(__file__).resolve().parents[2]
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=api_port, log_level="error", lifespan="off"
        )
    )
    api_task = asyncio.create_task(server.serve())
    ui = await asyncio.create_subprocess_exec(
        str(node),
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
    browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        environment = dict(
            os.environ,
            AFS_KYC_UI_PORT=str(ui_port),
            AFS_KYC_API_PORT=str(api_port),
            AFS_KYC_WIDTH=str(width),
            AFS_KYC_PARTNER_ID=partner["id"],
            AFS_KYC_FIELDS=json.dumps(form["fields"]),
            AFS_KYC_IMAGE=base64.b64encode(test_partner_kyc.image_bytes()).decode(),
        )
        browser = await asyncio.create_subprocess_exec(
            str(node),
            str(root / "scripts/partner-kyc-review-ui-check.mjs"),
            cwd=root,
            env=environment,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(browser.communicate(), 240)
        assert browser.returncode == 0, output.decode(errors="replace")
        assert json.loads(output)["version2_approved"]
        assert await db.partner_kyc_submissions.count_documents({}) == 2
        assert (
            await db.partner_kyc_submissions.find_one({"_id": snapshot["_id"]})
            == snapshot
        )
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        ui.terminate()
        await ui.wait()
        server.should_exit = True
        await api_task
