# ruff: noqa: F811
"""Actual API/browser writes on the owned MongoDB fixture, never production."""
import asyncio
import os
import socket
from pathlib import Path

import pytest
import uvicorn
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles
from test_partner_daily_commission_workflow import (  # noqa: F401
    mock_db,
    partner_replica_db,
)
from test_table_performance import seed_matrix


@pytest.mark.skipif(os.environ.get("AFS_LOGIN_CACHE_BROWSER") != "1", reason="Owned local browser check is opt-in")
async def test_login_dates_save_and_cache_browser(client, mock_db, owner_headers):
    from app.features.dashboard.models import NavItem
    from app.security.pin import hash_pin
    from test_leads import _create_lead, _lead_master_data

    _, team = await seed_matrix(mock_db, 8)
    lead = await _create_lead(client, owner_headers, await _lead_master_data(mock_db))
    await mock_db.users.update_one({"mobile":"9700900000"},{"$set":{"pin_hash":hash_pin("4826")}})
    await mock_db.nav_items.insert_one(NavItem(key="leads", label="Leads", route="/leads").model_dump(exclude={"id"}))
    await mock_db.role_permissions.update_many({}, {"$addToSet": {"granted_actions": {"$each": ["create", "edit"]}}})
    await mock_db.users.update_many({"role": "employee"}, {"$set": {"must_change_password": False}})
    root = Path(__file__).resolve().parents[2]
    dist = root / "frontend/node_modules/.cache/login-cache-ui-dist"
    static = StaticFiles(directory=dist)
    async def application(scope, receive, send):
        if scope["path"].startswith("/api/v1/"):
            return await client._transport.app(scope, receive, send)
        try:
            response = await static.get_response(scope["path"].lstrip("/"), scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            response = FileResponse(dist / "index.html")
        response.headers["Content-Security-Policy"] = "default-src 'self' data: blob:; connect-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; font-src 'self' data:"
        await response(scope, receive, send)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port, lifespan="off", log_level="error"))
    task = asyncio.create_task(server.serve())
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        assert server.started
        process = await asyncio.create_subprocess_exec(str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            "frontend/scripts/login-cache-browser.mjs", cwd=root,
            env={**os.environ, "AFS_LOGIN_CACHE_PORT": str(port), "AFS_LOGIN_CACHE_EMPLOYEE": team[0][1].mobile, "AFS_LOGIN_CACHE_LEAD_NAME": lead["full_name"]},
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output, _ = await asyncio.wait_for(process.communicate(), 600)
        assert process.returncode == 0, output.decode(errors="replace")
        assert await mock_db.daily_follow_ups.count_documents({"history.after.remarks": {"$regex": "Browser saved"}}) >= 2
        assert await mock_db.daily_follow_ups.count_documents({"remarks": {"$regex": "External update"}}) >= 2
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task
