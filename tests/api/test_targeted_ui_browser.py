"""Read-only production-bundle page loading against owned local data."""

import asyncio
import json
import os
import socket
from pathlib import Path

import pytest
from test_global_financial_visibility import global_world as world_fixture
from test_portal_sync_visibility import mock_db as mongo_fixture
from test_portal_sync_visibility import partner_replica_db as replica_fixture
from test_portal_sync_visibility import private_store as store_fixture

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
sync_world = world_fixture


@pytest.mark.skipif(
    os.environ.get("AFS_TARGETED_UI_BROWSER_CHECK") != "1",
    reason="Opt-in isolated synchronization browser journey",
)
async def test_targeted_five_module_journey_at_four_widths(
    client, sync_world, mock_redis, mock_db
):
    import uvicorn

    root = Path(__file__).resolve().parents[2]
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    assert (root / "frontend/dist/index.html").is_file()
    ports = []
    for _ in range(2):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            ports.append(listener.getsockname()[1])
    api_port, ui_port = ports
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=api_port,
            log_level="error",
            lifespan="off",
        )
    )
    task = asyncio.create_task(server.serve())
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
        from bson import ObjectId
        original = await mock_db.applications.find_one({"_id": ObjectId(sync_world["apps"][0]["id"])})
        for index in range(6):
            draft = {key: value for key, value in original.items() if key != "_id"}
            draft.update(application_code=f"TARGETED-DRAFT-{index}", creation_key=str(ObjectId()), status="draft", submitted_at=None)
            draft["partner_attribution"] = {**draft["partner_attribution"], "request_key": str(ObjectId())}
            await mock_db.applications.insert_one(draft)
        apps = [
            {
                key: app[key]
                for key in ("id", "application_code", "mobile", "name", "customer_id")
            }
            for app in sync_world["apps"]
        ]
        for index, width in enumerate([390, 768, 1366, 1920]):
            # Each viewport uses that Partner's own two existing ledgers.
            env_apps = apps[index * 2 : index * 2 + 2]
            # Only test-double rate-limit counters are reset between independent
            # viewport journeys; the production limiter remains enabled.
            await mock_redis.delete("rate_limit:/api/v1/auth/login:127.0.0.1")
            # Each width is an independent journey with four logins per mobile.
            # Avoid accumulating all four journeys in the same 15-minute bucket.
            # This collection belongs exclusively to the disposable fixture DB.
            await mock_db.auth_pin_limits.delete_many({})
            env = dict(
                os.environ,
                AFS_SYNC_API_PORT=str(api_port),
                AFS_SYNC_UI_PORT=str(ui_port),
                AFS_SYNC_WIDTH=str(width),
                AFS_SYNC_APPS=json.dumps(env_apps),
            )
            browser = await asyncio.create_subprocess_exec(
                str(node),
                str(root / "scripts/targeted-ui-workflows-check.mjs"),
                cwd=root,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            output, _ = await asyncio.wait_for(browser.communicate(), 540)
            assert browser.returncode == 0, output.decode(errors="replace")
            result = json.loads(output)
            assert result["pages_loaded"] == 5 and result["width"] == width
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        ui.terminate()
        await ui.wait()
        server.should_exit = True
        await task
