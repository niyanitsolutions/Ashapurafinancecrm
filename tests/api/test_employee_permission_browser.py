"""Real Chromium/API audit against a random loopback-only disposable Mongo database."""

import asyncio
import importlib.util
import json
import os
from pathlib import Path

import pytest
import uvicorn
from app.config.database import get_database
from app.features.access_control.models import EmployeeRole, Role, RolePermission
from app.features.daily_operations.catalog import install_catalog
from app.features.leads.indexes import ensure_lead_indexes
from app.utils.helpers import to_object_id
from test_daily_operations import seed_case
from test_invoice_mongo_integration import (
    real_invoice_db as real_invoice_db,  # noqa: PLC0414
)
from test_leads import _create_employee, _create_lead, _lead_master_data


@pytest.mark.skipif(
    os.environ.get("AFS_PERMISSION_BROWSER") != "1",
    reason="Opt-in isolated browser audit",
)
async def test_employee_permission_browser_matrix(
    client, mock_db, owner_headers, master_data, real_invoice_db, monkeypatch
):
    db = real_invoice_db
    root = Path(__file__).resolve().parents[2]
    frontend = Path(os.environ.get("AFS_FRONTEND_VALIDATION_ROOT", str(root / "frontend"))).resolve()
    assert frontend.is_relative_to(root.resolve())
    accounts = []
    for index, actions in enumerate(
        (["view"], ["view", "edit"], ["view", "create"], [])
    ):
        employee = await _create_employee(
            client,
            owner_headers,
            master_data,
            mobile=f"951222220{index}",
            email=f"audit{index}@example.com",
        )
        accounts.append(
            {"employee": employee, "mobile": f"951222220{index}", "actions": actions}
        )
    directory_employee = await _create_employee(
        client,
        owner_headers,
        master_data,
        mobile="9512222299",
        email="directory-audit@example.com",
    )
    for name in await mock_db.list_collection_names():
        docs = await mock_db[name].find({}).to_list(None)
        if docs:
            await db[name].insert_many(docs)
    await db.users.update_many(
        {"role": "employee"}, {"$set": {"must_change_password": False}}
    )
    monkeypatch.syspath_prepend(str(root / "scripts"))
    spec = importlib.util.spec_from_file_location(
        "audit_seed", root / "scripts/seed.py"
    )
    seed = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(seed)
    monkeypatch.setattr(seed, "get_database", lambda: db)
    for name in [
        "seed_permission_catalog",
        "seed_dashboard_catalog",
        "seed_leads_nav_item",
        "seed_workflow_nav_items",
        "seed_reminders_nav_items",
        "seed_referral_partner_management_nav_items",
        "seed_reporting_nav_items",
        "seed_integrations_nav_item",
        "seed_lead_capture_nav_item",
        "seed_communication_nav_item",
        "seed_ui_navigation_nav_items",
        "seed_support_and_messaging_nav_items",
        "seed_bin_nav_item",
    ]:
        await getattr(seed, name)()
    await install_catalog(db)
    await ensure_lead_indexes(db)
    catalog = await db.permissions.find({"is_deleted": False}).to_list(None)
    employee_modules = {
        "leads",
        "loan_management",
        "insurance_management",
        "customer",
        "reminders",
        "referral_partner_management",
        "reporting",
        "communication",
        "messaging",
        "support",
        "lead_capture",
        "invoices",
        "voice_assistant",
        "employee_hr",
        "integrations",
    }
    for account in accounts:
        role = Role(
            name="Audit " + account["mobile"],
            description="Created automatically from Add Employee",
        )
        rid = str(
            (await db.roles.insert_one(role.model_dump(exclude={"id"}))).inserted_id
        )
        assignment = EmployeeRole(employee_id=account["employee"]["id"], role_id=rid)
        await db.employee_roles.insert_one(assignment.model_dump(exclude={"id"}))
        for permission in catalog:
            if permission["module"] not in employee_modules:
                continue
            actions = [a for a in account["actions"] if a in permission["actions"]]
            if not actions:
                continue
            grant = RolePermission(
                role_id=rid,
                permission_id=str(permission["_id"]),
                granted_actions=actions,
            )
            await db.role_permissions.insert_one(grant.model_dump(exclude={"id"}))
    app = client._transport.app
    app.dependency_overrides[get_database] = lambda: db
    master = await _lead_master_data(db)
    for account in accounts:
        lead = await _create_lead(
            client,
            owner_headers,
            master,
            mobile="961" + account["mobile"][3:],
            full_name="Audit " + account["mobile"],
            assigned_to=account["employee"]["id"],
        )
        account["lead_id"] = lead["id"]
        await db.leads.update_one(
            {"_id": to_object_id(lead["id"])},
            {"$set": {"stage": "fresh", "created_by": account["employee"]["user_id"]}},
        )
    loan_lead = await _create_lead(
        client,
        owner_headers,
        master,
        mobile="9612222299",
        assigned_to=accounts[0]["employee"]["id"],
    )
    case_id = await seed_case(db, loan_lead["id"])
    dc_lead = await _create_lead(
        client,
        owner_headers,
        master,
        mobile="9612222298",
        assigned_to=accounts[1]["employee"]["id"],
    )
    await db.leads.update_one(
        {"_id": to_object_id(dc_lead["id"])}, {"$set": {"stage": "document_collection"}}
    )
    linked_response = await client.post(
        "/api/v1/daily-operations/linked-follow-up",
        headers=owner_headers,
        json={"entity": "lead", "record_id": accounts[0]["lead_id"]},
    )
    assert linked_response.status_code == 200, linked_response.text
    fixture = {
        "accounts": accounts,
        "linked_daily_id": linked_response.json()["data"]["id"],
        "case_id": case_id,
        "dc_lead_id": dc_lead["id"],
        "directory_employee": directory_employee,
    }
    node = os.environ.get(
        "AFS_NODE_BINARY",
        str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=18788, log_level="error", lifespan="off"
        )
    )
    # Build current source for this test with a local API base, keeping deployment
    # configuration and the normal production dist untouched.
    bundle = (root / ".pytest_cache/permission-browser-dist").resolve()
    assert bundle.is_relative_to(root.resolve())
    sources = [
        p
        for p in (frontend / "src").rglob("*")
        if p.suffix in {".ts", ".tsx", ".css"} and ".test." not in p.name
    ]
    index = bundle / "index.html"
    fresh = index.is_file() and index.stat().st_mtime >= max(
        p.stat().st_mtime for p in [*sources, frontend / "package-lock.json"]
    )
    if not fresh:
        build = await asyncio.create_subprocess_exec(
            node,
            str(frontend / "node_modules/vite/bin/vite.js"),
            "build",
            "--outDir",
            str(bundle),
            cwd=frontend,
            env={**os.environ, "VITE_API_BASE_URL": "/api/v1"},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        try:
            build_output, _ = await asyncio.wait_for(build.communicate(), 180)
            assert build.returncode == 0, build_output.decode(errors="replace")
        finally:
            if build.returncode is None:
                build.kill()
                await build.wait()
    task = asyncio.create_task(server.serve())
    vite = None
    browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        vite = await asyncio.create_subprocess_exec(
            node,
            str(frontend / "node_modules/vite/bin/vite.js"),
            "preview",
            "--outDir",
            str(bundle),
            "--host",
            "127.0.0.1",
            "--port",
            "5178",
            "--strictPort",
            cwd=frontend,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        browser = await asyncio.create_subprocess_exec(
            node,
            str(root / "scripts/employee-permission-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_PERMISSION_FIXTURE": json.dumps(fixture)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(browser.communicate(), 900)
        assert browser.returncode == 0, output.decode(errors="replace")
        print(output.decode(errors="replace"))
    finally:
        for process in [browser, vite]:
            if process and process.returncode is None:
                process.kill()
                await process.wait()
        server.should_exit = True
        await task
        app.dependency_overrides[get_database] = lambda: mock_db
