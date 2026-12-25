# ruff: noqa: F811
"""Real dashboard HTTP/browser checks on an owned MongoDB replica set."""
import asyncio
import os
import socket
from pathlib import Path

import pytest
import uvicorn
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles
from test_dashboard_finance import (  # noqa: F401
    global_world,
    mock_db,
    partner_replica_db,
    private_store,
)


@pytest.mark.skipif(os.environ.get("AFS_DASHBOARD_SIMPLE_BROWSER") != "1", reason="Disposable browser test opt-in")
async def test_simplified_dashboard_all_widths_and_roles(client, mock_db, owner_headers, global_world, mock_redis):
    from datetime import timedelta

    from app.features.auth.models import User
    from app.features.dashboard.analytics import analytics
    from app.features.dashboard.filters import resolve_dashboard_filters
    from app.features.dashboard.models import NavItem
    from app.features.dashboard.overview import overview
    from app.features.owner.models import OwnerProfile
    from app.utils.datetime import to_ist, utc_now
    from bson import ObjectId
    from test_invoices import create, sample

    owner_user=await mock_db.users.find_one({"mobile":"9000000001"})
    profile=OwnerProfile(user_id=str(owner_user["_id"]),full_name="Synthetic Primary Owner",mobile="9000000001",email="owner@example.test")
    await mock_db.owner_profiles.update_one({"user_id":profile.user_id},{"$set":profile.model_dump(exclude={"id"})},upsert=True)
    today = to_ist(utc_now()).date()
    for days in (0, 1, 100):
        day = (today - timedelta(days=days)).isoformat()
        await create(client, owner_headers, {**sample(), "invoice_date": day, "due_date": day})
    for key, label, route in (("dashboard", "Dashboard", "/dashboard"), ("leads", "Leads", "/leads"), ("daily_operations", "Daily Update", "/daily-operations/follow-ups")):
        await mock_db.nav_items.update_one({"key": key}, {"$set": NavItem(key=key, label=label, route=route).model_dump(exclude={"id"})}, upsert=True)
    employees = await mock_db.employees.find({"employee_code": "TEST-0"}).to_list(1)
    employee = employees[0]
    from test_daily_simple_entry import follow

    option_response=await client.post("/api/v1/daily-operations/follow-up-status-options",headers=owner_headers,json={"name":"Documents Pending"})
    assert option_response.status_code==200,option_response.text
    document_status=option_response.json()["data"]["value"]
    for index,status in enumerate(("FOLLOW UP PENDING","NEXT FOLLOW UP",document_status)):
        day=(today-timedelta(days=1 if index!=1 else 0)).isoformat()
        due=(today-timedelta(days=1 if index==0 else 0)).isoformat() if index<2 else None
        result=await client.post("/api/v1/daily-operations/follow-ups",headers=global_world["employee"],json=follow(date=day,remarks_date=day,due_date=due,status=status,bank="Synthetic Global Bank",customer_name=f"Dashboard Follow-up {index}",customer_number=f"970088009{index}"))
        assert result.status_code==200,result.text
    actor = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    criteria = resolve_dashboard_filters(date_range="this_month", start_date=None, end_date=None, product_category=None, source_id=None)
    cohorts = await overview(mock_db, actor, criteria)
    for name, range_name in (("selected", "this_month"), ("total", "all_time"), ("today", "today")):
        scope = resolve_dashboard_filters(date_range=range_name, start_date=None, end_date=None, product_category=None, source_id=None)
        old = await analytics(mock_db, actor, scope)
        new = cohorts["sections"] if name == "selected" else cohorts["periods"][name]
        for section in ("commission", "invoices", "partners"):
            assert {row["key"]: row["value"] for row in new[section]["cards"]} == {row["key"]: row["value"] for row in old["sections"][section]["cards"]}
    assert next(row["value"] for row in cohorts["periods"]["total"]["invoices"]["cards"] if row["key"] == "invoices_total") == 3
    collections = ("commission_entries", "application_workflows", "partner_exceptions", "invoices", "applications", "customers", "referral_partners", "daily_follow_ups", "leads")
    before = {name: await mock_db[name].find({}).to_list(None) for name in collections}
    await mock_redis.delete("rate_limit:/api/v1/auth/login:127.0.0.1")
    root = Path(__file__).resolve().parents[2]
    builds = {"after": root / "frontend/node_modules/.cache/dashboard-simplify/after-dist", "before": root / "frontend/node_modules/.cache/dashboard-simplify/baseline/frontend/dist"}
    static = {name: StaticFiles(directory=directory) for name, directory in builds.items()}

    async def application(scope, receive, send):
        if scope["path"].startswith("/api/v1/"):
            return await client._transport.app(scope, receive, send)
        phase = "before" if scope.get("query_string") == b"baseline=1" or "dashboard_baseline=1" in dict(scope.get("headers", [])).get(b"cookie", b"").decode() else "after"
        try:
            response = await static[phase].get_response(scope["path"].lstrip("/"), scope)
        except HTTPException as exc:
            if exc.status_code != 404:
                raise
            response = FileResponse(builds[phase] / "index.html")
        response.headers["Content-Security-Policy"] = "default-src 'self' data: blob:; connect-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; font-src 'self' data:"
        await response(scope, receive, send)

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0)); port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(application, host="127.0.0.1", port=port, lifespan="off", log_level="error"))
    task = asyncio.create_task(server.serve()); process = None
    try:
        for _ in range(100):
            if server.started: break
            await asyncio.sleep(.05)
        assert server.started
        process = await asyncio.create_subprocess_exec(str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            "frontend/scripts/dashboard-simplification-browser.mjs", cwd=root,
            env={**os.environ, "AFS_DASH_SIMPLE_PORT": str(port), "AFS_DASH_SIMPLE_EMPLOYEE": employee["mobile"], "AFS_DASH_SIMPLE_EID": str(employee["_id"])},
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        output, _ = await asyncio.wait_for(process.communicate(), 900)
        assert process.returncode == 0, output.decode(errors="replace")
        for name, documents in before.items():
            assert await mock_db[name].find({}).to_list(None) == documents
    finally:
        if process and process.returncode is None:
            process.kill(); await process.wait()
        server.should_exit = True
        await task
