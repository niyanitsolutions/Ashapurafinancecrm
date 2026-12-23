"""Production bundle + actual local API + disposable MongoDB browser regression."""

import asyncio
import json
import os
import socket
from pathlib import Path

import pytest
from test_reassignment_visibility_fix import mock_db as mongo_fixture
from test_reassignment_visibility_fix import partner_replica_db as replica_fixture
from test_reassignment_visibility_fix import reassignment_world as world_fixture

mock_db = mongo_fixture
partner_replica_db = replica_fixture
reassignment_world = world_fixture


@pytest.mark.skipif(os.environ.get("AFS_REASSIGN_BROWSER_CHECK") != "1", reason="Opt-in disposable reassignment browser journey")
async def test_owner_and_three_employee_sessions(client, reassignment_world, mock_db, mock_redis):
    import uvicorn

    _, ids, _, _, apps, _ = reassignment_world
    # Only this disposable app exposes the fixture reset. Production's limiter
    # stays enabled; independent browser sessions must not share its test bucket.
    async def reset_login_bucket():
        await mock_redis.delete("rate_limit:/api/v1/auth/login:127.0.0.1")
        return {"reset": True}

    client._transport.app.add_api_route("/__test/reassignment-login-reset", reset_login_bucket, methods=["POST"])
    root = Path(__file__).resolve().parents[2]
    ports = []
    for _ in range(2):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            ports.append(listener.getsockname()[1])
    api_port, ui_port = ports
    server = uvicorn.Server(uvicorn.Config(client._transport.app, host="127.0.0.1", port=api_port, log_level="error", lifespan="off"))
    task = asyncio.create_task(server.serve())
    ui = browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        assert server.started
        node = str(root / "frontend/node_modules/.cache/voice-node22/node.exe")
        ui = await asyncio.create_subprocess_exec(node, "node_modules/vite/bin/vite.js", "preview", "--host", "127.0.0.1", "--port", str(ui_port), "--strictPort", cwd=root / "frontend", stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        env = dict(os.environ, AFS_REASSIGN_UI_PORT=str(ui_port), AFS_REASSIGN_API_PORT=str(api_port), AFS_REASSIGN_FIXTURE=json.dumps({"ids": ids, "app": apps[0]}))
        browser = await asyncio.create_subprocess_exec(node, str(root / "scripts/reassignment-visibility-ui-check.mjs"), cwd=root, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output, _ = await asyncio.wait_for(browser.communicate(), 300)
        assert browser.returncode == 0, output.decode(errors="replace")
        results = json.loads(output)
        assert len(results) == 2 and all(row["third_employee_visible"] for row in results)
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        if ui:
            ui.terminate()
            await ui.wait()
        server.should_exit = True
        await task
