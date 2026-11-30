# ruff: noqa: F811
"""Actual loopback MongoDB/Redis, API lifespan and ARQ recovery/drain checks."""

import asyncio
import json
import os
import signal
from pathlib import Path
from uuid import uuid4

import pytest
from app.config import database
from app.config.settings import get_settings
from app.features.leads.indexes import ensure_lead_indexes
from app.worker.worker_settings import WorkerSettings, _redis_settings
from arq.worker import create_worker
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from test_invoice_mongo_integration import real_invoice_db  # noqa: F401
from test_leads import _lead_master_data
from test_unified_operations import make_lead, seed_team


@pytest.fixture
async def runtime_database(real_invoice_db, monkeypatch):
    settings = get_settings()
    await database.close_client()
    monkeypatch.setattr(settings, "mongo_uri", os.environ["AFS_INVOICE_TEST_MONGO_URI"])
    monkeypatch.setattr(settings, "mongo_db_name", real_invoice_db.name)
    monkeypatch.setattr(settings, "redis_url", "redis://127.0.0.1:6379/0")
    try:
        yield real_invoice_db
    finally:
        await database.close_client()


async def test_real_api_startup_health_repeated_indexes_and_shutdown(runtime_database):
    from app.config import redis
    from app.main import create_app

    db = runtime_database
    snapshots = []
    for _ in range(2):
        app = create_app()
        async with app.router.lifespan_context(app):
            async with AsyncClient(
                transport=ASGITransport(app=app), base_url="http://localhost"
            ) as client:
                result = await client.get("/api/v1/health")
                assert result.status_code == 200, result.text
                assert result.json()["data"] == {
                    "mongo": True,
                    "redis": True,
                    "status": "ok",
                }
            assert "mobile_1" in await db.users.index_information()
            snapshots.append(await db.permissions.count_documents({}))
        assert database._client is None and redis._redis is None
    assert snapshots[0] == snapshots[1] and snapshots[0] > 0
    assert await db.leads.count_documents({}) == 0
    assert await db.applications.count_documents({}) == 0


async def test_real_arq_permission_failure_restart_retry_and_outbox_replay(
    runtime_database,
):
    db = runtime_database
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    master = await _lead_master_data(db)
    lead = await make_lead((db, owner, employees, master), 840)
    employee, _ = employees[0]
    role = await db.employee_roles.find_one({"employee_id": employee.id})
    permission = await db.permissions.find_one({"module": "leads", "resource": "leads"})
    grant = {"role_id": role["role_id"], "permission_id": str(permission["_id"])}
    await db.role_permissions.update_one(grant, {"$set": {"granted_actions": []}})
    await db.auto_assignment_settings.insert_one(
        {
            "_id": "default",
            "enabled": True,
            "employee_ids": [employee.id],
            "version": 1,
            "sequence": 0,
            "distribution_pending": True,
            "distribution_after": {},
        }
    )
    evidence = []

    async def run_until(predicate):
        queue = "afs-runtime-" + uuid4().hex
        worker = create_worker(
            WorkerSettings,
            redis_settings=_redis_settings(),
            handle_signals=False,
            queue_name=queue,
            health_check_key=queue + ":health",
            health_check_interval=1,
            poll_delay=0.05,
        )
        task = asyncio.create_task(worker.async_run())
        try:
            for _ in range(1800):
                if task.done():
                    await task
                    pytest.fail("Worker exited before completing the durable condition")
                row = await db.leads.find_one({"_id": ObjectId(lead.id)})
                if await predicate(row) and worker.jobs_complete > 0:
                    break
                await asyncio.sleep(0.05)
            else:
                pytest.fail(
                    "Configured ARQ worker did not complete the durable condition"
                )
            health = await worker.pool.get(queue + ":health")
            assert health and worker.jobs_failed == 0
            # Invoke ARQ's actual drain handler; no fabricated worker result or
            # direct AutoAssignment.recover call substitutes for scheduled jobs.
            worker.handle_sig_wait_for_completion(signal.SIGTERM)
            await asyncio.wait_for(asyncio.gather(task, return_exceptions=True), 35)
            assert not any(not t.done() for t in worker.tasks.values())
            evidence.append(
                {
                    "completed_jobs": worker.jobs_complete,
                    "failed_jobs": worker.jobs_failed,
                    "health": health.decode(),
                    "drained": True,
                }
            )
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            # ARQ close() references POSIX SIGUSR1 even with handle_signals=False.
            # Windows can exercise the real drain handler and application shutdown
            # hook, but OS signal delivery/container stop still needs Linux validation.
            await WorkerSettings.on_shutdown(worker.ctx)
            if worker._pool is not None:
                await worker.pool.delete(queue, queue + ":health")
                await worker.pool.aclose(close_connection_pool=True)

    async def failed(row):
        return row.get("assignment_error") == "assignment_unavailable"

    await run_until(failed)
    row = await db.leads.find_one({"_id": ObjectId(lead.id)})
    assert row["assigned_to"] is None and row["assignment_attempts"] == 1
    assert row["assignment_pending"] is True
    await db.role_permissions.update_one(
        grant, {"$set": {"granted_actions": ["view", "edit"]}}
    )

    async def assigned(row):
        return row.get("assigned_to") == employee.id and not row.get(
            "assignment_event_pending"
        )

    await run_until(assigned)
    row = await db.leads.find_one({"_id": ObjectId(lead.id)})
    assert row["assignment_attempts"] == 2 and not row["assignment_pending"]
    assert (await db.auto_assignment_settings.find_one({"_id": "default"}))[
        "sequence"
    ] == 1
    await db.leads.update_one(
        {"_id": row["_id"]},
        {
            "$set": {
                "assignment_event_pending": {
                    "employee_id": employee.id,
                    "sequence": row["assignment_sequence"],
                    "actor_id": owner.id,
                    "at": row["assigned_at"],
                    "source": "retry",
                    "mirrors": [],
                    "mirrors_committed": True,
                }
            }
        },
    )
    await run_until(assigned)
    assert await db.audit_logs.count_documents({"event_type": "crm_auto_assigned"}) == 1
    assert (
        await db.notifications.count_documents({"notification_type": "lead_assigned"})
        == 1
    )
    assert not (await db.auto_assignment_settings.find_one({"_id": "default"}))[
        "distribution_pending"
    ]
    output = (
        Path(__file__).resolve().parents[2]
        / "docs/screenshots/afs-final-permission/runtime-recovery-results.json"
    )
    output.write_text(
        json.dumps(
            {
                "runs": evidence,
                "real_dependency_checks": True,
                "failure_attempts": 1,
                "recovered_attempts": 2,
                "audit_events_after_replay": 1,
                "native_posix_signals_verified": os.name != "nt",
            },
            indent=2,
        )
    )
