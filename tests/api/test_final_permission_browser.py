# ruff: noqa: F811
"""Final real-page employee matrix and configured worker acceptance checks."""

import asyncio
import json
import os
import subprocess
from pathlib import Path
from uuid import uuid4

import pytest
import uvicorn
from app.config.database import get_database
from app.features.auth.indexes import ensure_auth_indexes
from app.features.daily_operations.catalog import install_catalog
from app.features.leads.indexes import ensure_lead_indexes
from app.security.password import hash_password
from bson import ObjectId
from test_case_status_control import _seed_workflow_definitions
from test_invoice_mongo_integration import real_invoice_db  # noqa: F401
from test_leads import _lead_master_data, _lead_payload
from test_unified_operations import make_lead, seed_identity, seed_team


@pytest.mark.skipif(
    os.environ.get("AFS_FINAL_PERMISSION_BROWSER") != "1",
    reason="Opt-in loopback browser",
)
async def test_employee_matrix_and_real_worker(client, real_invoice_db):
    db = real_invoice_db
    root = Path(__file__).resolve().parents[2]
    output = root / "docs/screenshots/afs-final-permission"
    output.mkdir(parents=True, exist_ok=True)
    for marker in ("revoke-request", "revoke-complete"):
        (output / marker).unlink(missing_ok=True)
    await ensure_auth_indexes(db)
    await ensure_lead_indexes(db)
    await install_catalog(db)
    await _seed_workflow_definitions(db)
    owner, employees = await seed_team(db)
    await db.users.update_one(
        {"_id": ObjectId(owner.id)},
        {"$set": {"password_hash": hash_password("InitialPass1!")}},
    )
    master = await _lead_master_data(db)
    permission = await db.permissions.find_one({"module": "leads", "resource": "leads"})
    roles = [
        await db.employee_roles.find_one({"employee_id": e.id}) for e, _ in employees
    ]
    for index, grants in enumerate([["view", "edit"], ["view"], ["edit"]]):
        await db.role_permissions.update_one(
            {
                "role_id": roles[index]["role_id"],
                "permission_id": str(permission["_id"]),
            },
            {"$set": {"granted_actions": grants}},
        )
    # Customer Edit deliberately absent: Leads grants govern this update path.
    customer_permission = await db.permissions.find_one(
        {"module": "customer", "resource": "customers"}
    )
    await db.role_permissions.update_many(
        {"permission_id": str(customer_permission["_id"])},
        {"$set": {"granted_actions": ["view"]}},
    )
    daily = await db.permissions.find_one(
        {"module": "daily_operations", "resource": "follow-ups"}
    )
    for role in roles:
        await db.role_permissions.insert_one(
            {
                "role_id": role["role_id"],
                "permission_id": str(daily["_id"]),
                "granted_actions": ["view", "create", "edit"],
                "is_deleted": False,
            }
        )
    team = db, owner, employees, master
    records = []
    for index, (employee, user) in enumerate(employees):
        lead = await make_lead(team, 610 + index)
        await db.leads.update_one(
            {"_id": ObjectId(lead.id)},
            {"$set": {"assigned_to": employee.id, "stage": "document_collection"}},
        )
        customer, app = await seed_identity(db, f"Permission Customer {index}")
        # seed_identity's fixed synthetic codes must be unique in indexed real DBs.
        await db.applications.update_one(
            {"_id": ObjectId(app.id)},
            {
                "$set": {
                    "assigned_to": employee.id,
                    "application_code": f"MATRIX-{index}",
                }
            },
        )
        await db.customers.update_one(
            {"_id": ObjectId(customer.id)},
            {"$set": {"customer_code": f"MATRIX-C-{index}"}},
        )
        await db.users.update_one(
            {"_id": ObjectId(customer.user_id)},
            {"$set": {"mobile": f"900007010{index}"}},
        )
        await db.customers.update_one(
            {"_id": ObjectId(customer.id)}, {"$set": {"mobile": f"900007010{index}"}}
        )
        records.append(
            {
                "mobile": user.mobile,
                "lead": lead.id,
                "lead_code": lead.lead_code,
                "application": app.id,
                "code": f"MATRIX-{index}",
                "customer": customer.id,
            }
        )
        legacy = app.model_dump(exclude={"id"})
        legacy.update(application_code=f"LEGACY-{index}", assigned_to=employee.id)
        records[-1]["legacy"] = str(
            (await db.applications.insert_one(legacy)).inserted_id
        )
        linked = app.model_dump(exclude={"id"})
        linked.update(
            application_code=f"LINKED-{index}", assigned_to=employee.id, lead_id=lead.id
        )
        records[-1]["linked"] = str(
            (await db.applications.insert_one(linked)).inserted_id
        )
        await db.leads.update_one(
            {"_id": ObjectId(lead.id)}, {"$set": {"customer_id": customer.id}}
        )
    # Worker workload, all old records intentionally lack pending markers.
    backlog = [await make_lead(team, 710 + i) for i in range(3)]
    _, incoming_app = await seed_identity(db, "Worker Customer")
    await db.applications.update_one(
        {"_id": ObjectId(incoming_app.id)},
        {
            "$set": {"application_code": "WORKER-APP"},
            "$unset": {"assignment_pending": "", "auto_assignment_eligible": ""},
        },
    )
    await db.leads.update_many(
        {"_id": {"$in": [ObjectId(row.id) for row in backlog]}},
        {"$unset": {"assignment_pending": "", "auto_assignment_eligible": ""}},
    )
    fixture = {
        "records": records,
        "employees": [e.id for e, _ in employees],
        "payload": _lead_payload(master, mobile="9000090999"),
        "backlog": [row.id for row in backlog],
        "backlog_app": incoming_app.id,
        "output": str(output),
    }
    app = client._transport.app
    app.dependency_overrides[get_database] = lambda: db
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=18775, log_level="error", lifespan="off"
        )
    )
    task = asyncio.create_task(server.serve())
    node = worker = None
    worker_log = None
    queue = "afs-final-" + uuid4().hex
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        node = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/final-permission-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_FINAL_FIXTURE": json.dumps(fixture)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        # Browser saves settings first; observe the durable request BEFORE worker startup.
        for _ in range(1200):
            config = await db.auto_assignment_settings.find_one({"_id": "default"})
            if config and config.get("distribution_pending"):
                break
            if node.returncode is not None:
                break
            await asyncio.sleep(0.1)
        assert config and config["distribution_pending"], (
            (await node.communicate())[0].decode()
            if node.returncode is not None
            else "No browser settings save"
        )
        before = await db.leads.count_documents(
            {"_id": {"$in": [ObjectId(r.id) for r in backlog]}, "assigned_to": None}
        )
        assert before == 3
        assert not await db.leads.count_documents(
            {
                "_id": {"$in": [ObjectId(r.id) for r in backlog]},
                "assignment_pending": {"$exists": True},
            }
        )
        assert "assignment_pending" not in await db.applications.find_one(
            {"_id": ObjectId(incoming_app.id)}
        )
        worker_env = {
            **os.environ,
            "DEBUG": "false",
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "MONGO_URI": os.environ["AFS_INVOICE_TEST_MONGO_URI"],
            "MONGO_DB_NAME": db.name,
            "REDIS_URL": "redis://127.0.0.1:6379/0",
            "PYTHONPATH": str(root / "backend"),
        }
        worker_log = (output / "worker.log").open("w", encoding="utf-8")
        # Same repository WorkerSettings and scheduled jobs; unique Redis keys isolate this run.
        worker = await asyncio.create_subprocess_exec(
            str(root / "backend/.venv/Scripts/python.exe"),
            "-u",
            "-c",
            f"print('Loading repository WorkerSettings', flush=True); from arq import run_worker; from app.worker.worker_settings import WorkerSettings; print('WorkerSettings loaded; starting ARQ', flush=True); run_worker(WorkerSettings, queue_name='{queue}', health_check_key='{queue}:health', health_check_interval=1, handle_signals=False)",
            cwd=root,
            env=worker_env,
            stdout=worker_log,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        from redis.asyncio import Redis

        redis = Redis.from_url(worker_env["REDIS_URL"])
        health = None
        for _ in range(1200):
            health = await redis.get(queue + ":health")
            config = await db.auto_assignment_settings.find_one({"_id": "default"})
            rows = await db.leads.find(
                {"_id": {"$in": [ObjectId(r.id) for r in backlog]}}
            ).to_list(3)
            application_row = await db.applications.find_one(
                {"_id": ObjectId(incoming_app.id)}
            )
            if (
                health
                and not config["distribution_pending"]
                and all(r.get("assigned_to") for r in rows)
                and application_row.get("assigned_to")
                and not application_row.get("assignment_event_pending")
            ):
                break
            assert worker.returncode is None, (
                "Configured worker exited; inspect worker.log"
            )
            await asyncio.sleep(0.1)
        assert health and not config["distribution_pending"]
        assert all(r.get("assigned_to") for r in rows)
        assert (await db.applications.find_one({"_id": ObjectId(incoming_app.id)})).get(
            "assigned_to"
        )

        async def revoke_when_requested():
            while not (output / "revoke-request").exists():
                if node.returncode is not None:
                    return
                await asyncio.sleep(0.1)
            await db.role_permissions.update_one(
                {
                    "role_id": roles[0]["role_id"],
                    "permission_id": str(permission["_id"]),
                },
                {"$set": {"granted_actions": ["view"]}},
            )
            (output / "revoke-complete").write_text("done")

        revocation = asyncio.create_task(revoke_when_requested())
        try:
            output_bytes, _ = await asyncio.wait_for(node.communicate(), 300)
        finally:
            revocation.cancel()
        assert node.returncode == 0, output_bytes.decode(errors="replace")
        health = await redis.get(queue + ":health")
        assert health and b"j_failed=0" in health
        # Preserve every manual assignment and prove global rotation across collection boundary.
        for index, record in enumerate(records):
            assert (await db.leads.find_one({"_id": ObjectId(record["lead"])}))[
                "assigned_to"
            ] == employees[index][0].id
            assert (
                await db.applications.find_one({"_id": ObjectId(record["application"])})
            )["assigned_to"] == employees[index][0].id
            assert (
                await db.applications.find_one({"_id": ObjectId(record["legacy"])})
            )["assigned_to"] == employees[index][0].id
            assert (
                await db.applications.find_one({"_id": ObjectId(record["linked"])})
            )["assigned_to"] == employees[index][0].id
        assignments = (
            await db.audit_logs.find({"event_type": "crm_auto_assigned"})
            .sort("metadata.sequence", 1)
            .to_list(100)
        )
        assert len(assignments) == 5, assignments
        pool = [employees[0][0].id, employees[1][0].id]
        assert [r["metadata"]["employee_id"] for r in assignments] == [
            pool[i % 2] for i in range(5)
        ]
        evidence = {
            "durable_request_before_worker": True,
            "worker_health": health.decode(),
            "distribution_pending": config["distribution_pending"],
            "existing_leads_assigned": 3,
            "existing_applications_assigned": 1,
            "new_leads_assigned": 1,
            "manual_records_preserved": 12,
            "existing_records_skipped_preserving_manual_assignment": 12,
            "assignment_events": 5,
            "failed_records": await db.leads.count_documents(
                {"assignment_error": {"$type": "string"}}
            )
            + await db.applications.count_documents(
                {"assignment_error": {"$type": "string"}}
            ),
            "rotation": [r["metadata"]["employee_id"] for r in assignments],
        }
        (output / "worker-results.json").write_text(json.dumps(evidence, indent=2))
        assert evidence["failed_records"] == 0
        print(output_bytes.decode(errors="replace"))
        print(json.dumps(evidence))
        await redis.aclose()
    finally:
        if worker is not None:
            worker.terminate()
            await asyncio.wait_for(worker.wait(), 20)
        if worker_log:
            worker_log.close()
        if node and node.returncode is None:
            node.kill()
            await node.wait()
        server.should_exit = True
        await task
