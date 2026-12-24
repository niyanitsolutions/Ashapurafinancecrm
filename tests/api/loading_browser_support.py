"""Serve the real application and production UI over disposable fixture data."""

import asyncio
import json
import os
import socket
from pathlib import Path

import uvicorn


async def measure_browser(client, size, employee_mobile):
    root = Path(__file__).resolve().parents[2]
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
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
        browser = await asyncio.create_subprocess_exec(
            str(node),
            str(root / "scripts/loading-scale-ui-check.mjs"),
            cwd=root,
            env=dict(
                os.environ,
                AFS_LOADING_API_PORT=str(api_port),
                AFS_LOADING_UI_PORT=str(ui_port),
                AFS_LOADING_SIZE=str(size),
                AFS_LOADING_EMPLOYEE_MOBILE=employee_mobile,
            ),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(browser.communicate(), 900)
        assert browser.returncode == 0, output.decode(errors="replace")
        return json.loads(output)
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        ui.terminate()
        await ui.wait()
        server.should_exit = True
        await task
