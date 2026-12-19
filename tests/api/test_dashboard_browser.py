"""Production bundles against owned disposable MongoDB; never a deployed service."""

import asyncio
import json
import os
import socket
import time
from pathlib import Path

import pytest
from app.features.dashboard.models import DashboardWidget, NavItem
from app.features.leads.models import Lead
from app.utils.datetime import to_ist, utc_now
from bson import ObjectId
from pymongo.monitoring import CommandListener
from test_global_financial_visibility import global_world as world_fixture
from test_portal_sync_visibility import mock_db as db_fixture
from test_portal_sync_visibility import partner_replica_db as replica_fixture
from test_portal_sync_visibility import private_store as store_fixture

mock_db = db_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
global_world = world_fixture


class Commands(CommandListener):
    def __init__(self):
        self.reads = []

    def started(self, event):
        if event.command_name in {"find", "aggregate", "getMore", "count", "distinct"}:
            def stage_count(value):
                if isinstance(value, dict):
                    return max([len(value["pipeline"]) if isinstance(value.get("pipeline"), list) else 0, *[stage_count(item) for item in value.values()]])
                return max((stage_count(item) for item in value), default=0) if isinstance(value, list) else 0

            self.reads.append((time.time() * 1000, event.command_name, stage_count(event.command)))

    def succeeded(self, event):
        pass

    def failed(self, event):
        pass


@pytest.mark.skipif(os.environ.get("AFS_DASHBOARD_BROWSER_CHECK") != "1", reason="Opt-in disposable dashboard browser checks")
async def test_dashboard_four_widths_filters_navigation_and_baseline(client, mock_db, mock_redis, global_world):
    import uvicorn
    from app.config.database import get_database
    from motor.motor_asyncio import AsyncIOMotorClient

    root = Path(__file__).resolve().parents[2]
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    baseline = root / "frontend/node_modules/.cache/dashboard-baseline/36caaf9/frontend"
    assert (baseline / "dist/index.html").is_file()
    assert (root / "frontend/dist/index.html").is_file()
    assert mock_db.name == "afs_partner_creation_test"
    host, port = mock_db.client.address
    assert host in {"localhost", "127.0.0.1", "::1"}
    listener = Commands()
    measured = AsyncIOMotorClient(host, port, replicaSet=mock_db.client.options.replica_set_name,
        event_listeners=[listener], tz_aware=True)
    tracked_db = measured[mock_db.name]
    client._transport.app.dependency_overrides[get_database] = lambda: tracked_db
    employees = await mock_db.employees.find({"employee_code": {"$in": ["TEST-0", "TEST-1", "TEST-2"]}}).sort("employee_code", 1).to_list(3)
    assert len(employees) == 3
    source = str((await mock_db.lead_sources.insert_one({"name": "Dashboard synthetic source", "is_deleted": False})).inserted_id)
    product = global_world["apps"][0]
    application = await mock_db.applications.find_one({"_id": ObjectId(product["id"])}, {"product_id": 1})
    created = utc_now()
    rows = []
    for index in range(1000):
        row = Lead(lead_code=f"DASHBOARD-{index:04}", full_name=f"Synthetic dashboard lead {index}",
            mobile=f"9781{index:06}", source_id=source, product_category="loan", product_id=application["product_id"],
            assigned_to=str(employees[index % 2]["_id"]), stage="fresh" if index % 3 else "assigned", assignment_origin="automatic",
            created_at=created)
        rows.append(row.model_dump(by_alias=True, exclude={"id"}))
    await mock_db.leads.insert_many(rows)
    for key in ("total_leads", "assigned_leads", "customers_summary", "monthly_revenue", "policies_issued", "lead_source_chart", "loan_pipeline_chart", "insurance_pipeline_chart", "revenue_trend_chart", "recent_activities"):
        row = DashboardWidget(key=key, label=key, category="test", widget_type="metric")
        await mock_db.dashboard_widgets.insert_one(row.model_dump(by_alias=True, exclude={"id"}))
    for key, label, route, icon in (("dashboard", "Dashboard", "/dashboard", "dashboard"), ("leads", "Leads", "/leads", "leads"), ("daily_operations", "Daily Update", "/daily-operations/follow-ups", "reports")):
        row = NavItem(key=key, label=label, route=route, icon=icon)
        await mock_db.nav_items.insert_one(row.model_dump(by_alias=True, exclude={"id"}))
    expected = await mock_db.leads.count_documents({"is_deleted": False})
    from app.features.leads.repository import LeadRepository
    own_total = await LeadRepository(mock_db).count_filtered(assigned_to=str(employees[0]["_id"]))
    ports = []
    for _ in range(3):
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0)); ports.append(sock.getsockname()[1])
    api_port, ui_port, baseline_port = ports
    server = uvicorn.Server(uvicorn.Config(client._transport.app, host="127.0.0.1", port=api_port, lifespan="off", log_level="error"))
    task = asyncio.create_task(server.serve())
    processes = []
    browser = None
    try:
        for cwd, ui in ((root / "frontend", ui_port), (baseline, baseline_port)):
            processes.append(await asyncio.create_subprocess_exec(str(node), str(root / "frontend/node_modules/vite/bin/vite.js"), "preview", "--host", "127.0.0.1", "--port", str(ui), "--strictPort", cwd=cwd, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL))
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        payload = {"employee_id": str(employees[0]["_id"]), "other_employee_id": str(employees[1]["_id"]), "employee_mobile": employees[0]["mobile"], "total": expected, "own_total": own_total, "today": to_ist(created).date().isoformat()}
        output_path = root / "frontend/node_modules/.cache/dashboard-validation/browser"
        output_path.mkdir(parents=True, exist_ok=True)
        # Explain only synthetic fixture queries; never inspect configured data or
        # create indexes to make this benchmark look faster.
        explain_results = []
        for collection, query in (
            ("leads", {"is_deleted": False, "assigned_to": str(employees[0]["_id"])}),
            ("applications", {"is_deleted": False, "status": "submitted"}),
            ("application_workflows", {"is_deleted": False, "case_type": "loan", "current_status": "disbursed"}),
            ("daily_follow_ups", {"is_deleted": False}),
            ("commission_entries", {"is_deleted": False}),
        ):
            explanation = await tracked_db.command({"explain": {"find": collection, "filter": query, "projection": {"_id": 1}}, "verbosity": "executionStats"})
            stats = explanation.get("executionStats", {})
            plan = explanation.get("queryPlanner", {}).get("winningPlan", {})

            def indexes(node):
                if isinstance(node, dict):
                    return ([node["indexName"]] if "indexName" in node else []) + [name for value in node.values() for name in indexes(value)]
                return [name for value in node for name in indexes(value)] if isinstance(node, list) else []

            explain_results.append({"collection": collection, "indexes": sorted(set(indexes(plan))),
                **{key: stats.get(key) for key in ("nReturned", "totalDocsExamined", "totalKeysExamined", "executionTimeMillis")}})
        (output_path / "synthetic-query-plans.json").write_text(json.dumps(explain_results, indent=2), encoding="utf-8")
        for width in (390, 768, 1366, 1920):
            await mock_redis.delete("rate_limit:/api/v1/auth/login:127.0.0.1")
            await mock_db.auth_pin_limits.delete_many({})
            env = dict(os.environ, AFS_DASHBOARD_API_PORT=str(api_port), AFS_DASHBOARD_UI_PORT=str(ui_port), AFS_DASHBOARD_BASELINE_PORT=str(baseline_port), AFS_DASHBOARD_WIDTH=str(width), AFS_DASHBOARD_WORLD=json.dumps(payload))
            browser = await asyncio.create_subprocess_exec(str(node), str(root / "scripts/dashboard-browser-check.mjs"), cwd=root, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            output, _ = await asyncio.wait_for(browser.communicate(), 540)
            assert browser.returncode == 0, output.decode(errors="replace")
            result = json.loads(output)
            assert result["width"] == width and result["journeys"] == 8
            for phase in result["profiles"]:
                selected = [(name, count) for at, name, count in listener.reads if phase["start_ms"] <= at <= phase["end_ms"]]
                queries = [name for name, _ in selected]
                phase["database_read_commands"] = len(queries)
                phase["database_commands"] = {name: queries.count(name) for name in set(queries)}
                phase["largest_aggregate_pipeline"] = max((count for _, count in selected), default=0)
            (output_path / f"{width}-results.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    finally:
        if browser and browser.returncode is None:
            browser.kill(); await browser.wait()
        for process in processes:
            if process.returncode is None:
                process.terminate(); await process.wait()
        server.should_exit = True
        await task
        measured.close()
