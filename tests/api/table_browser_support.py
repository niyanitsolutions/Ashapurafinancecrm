"""Run real-browser measurements against the already-owned test application/db."""

import asyncio
import json
import os
import socket
from pathlib import Path

import uvicorn
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles


async def measure_browser(client, size, team):
    root = Path(__file__).resolve().parents[2]
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    dist = root / ("frontend/node_modules/.cache/table-performance/ui-dist" if os.environ.get("AFS_TABLE_TEST_BUILD") == "1" else "frontend/dist")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        api_port = listener.getsockname()[1]
    static = StaticFiles(directory=dist)

    async def application(scope, receive, send):
        if scope["path"].startswith("/api/v1/"):
            return await client._transport.app(scope, receive, send)
        try:
            response = await static.get_response(scope["path"].lstrip("/"), scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            response = FileResponse(dist/"index.html")
        # Test-only network isolation without request interception (which disables
        # Chrome's HTTP cache). Real API requests remain native same-origin fetches.
        response.headers["Content-Security-Policy"] = "default-src 'self' data: blob:; connect-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; font-src 'self' data:"
        await response(scope, receive, send)

    server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=api_port, lifespan="off", log_level="error"))
    task = asyncio.create_task(server.serve())
    browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        assert server.started
        browser = await asyncio.create_subprocess_exec(str(node), "frontend/scripts/table-performance-browser.mjs", cwd=root, env={**os.environ, "AFS_TABLE_API_PORT": str(api_port), "AFS_TABLE_UI_PORT": str(api_port), "AFS_TABLE_SIZE": str(size), "AFS_TABLE_EMPLOYEES": json.dumps([user.mobile for _, user in team])}, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output, _ = await asyncio.wait_for(browser.communicate(), 1800)
        assert browser.returncode == 0, output.decode(errors="replace")
        return json.loads(output)
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        server.should_exit = True
        await task
