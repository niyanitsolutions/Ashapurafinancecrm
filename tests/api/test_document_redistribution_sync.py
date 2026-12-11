"""Disposable real MongoDB redistribution and ownership synchronization proof."""

import json

import pytest
import test_auto_assignment_final_rebuild as base
from app.features.leads.auto_assignment import AutoAssignment
from app.features.leads.redistribution import RUN, Redistribution
from app.utils.datetime import utc_now
from bson import ObjectId

partner_replica_db = base.partner_replica_db
pin_mongo = base.pin_mongo
registration = base.registration
onboarding = base.onboarding
intake_context = base.intake_context


async def seed(context, redis, count=20, size=2):
    rotation, pool, fresh, create = await base.named_pool(context, redis, size)
    db = context[1]
    warm = await create(99)
    await db.applications.update_one(
        {"_id": ObjectId(warm["id"])}, {"$set": {"status": "disbursed"}}
    )
    lead = await fresh(0)
    rows = []
    for i in range(count):
        app = await create(i)
        await db.applications.update_one(
            {"_id": ObjectId(app["id"])},
            {
                "$set": {
                    "assigned_to": None if i % 5 == 0 else pool[-1],
                    "status": "submitted" if i % 2 else "draft",
                }
            },
        )
        row = await db.applications.find_one({"_id": ObjectId(app["id"])})
        rows.append(row)
        if i < 12:
            for j in range(2 if i == 0 else 1):
                await db.daily_follow_ups.insert_one(
                    {
                        "import_key": f"dummy:{i}:{j}",
                        "is_deleted": False,
                        "version": 1,
                        "application_id": app["id"],
                        "customer_id": row["customer_id"],
                        "assigned_to": pool[-1],
                        "employee_name": "Old display",
                        "date": utc_now(),
                        "remarks_date": utc_now(),
                        "status": "FOLLOW UP PENDING",
                        "remarks": "Keep note",
                        "history": [{"source": "fixture", "remarks": "Keep history"}],
                        "loan_type": "Fixture loan",
                        "banks": [],
                        "customer_name": f"Dummy {i}",
                        "customer_number": f"989900{i:04d}",
                        "due_date": utc_now(),
                    }
                )
        from app.features.customer.models import ApplicationDocument

        for page in range(1 if i % 3 == 0 else 2):
            upload = ApplicationDocument(
                application_id=app["id"],
                document_type_id=str(ObjectId()),
                file_name=f"dummy-{page}.pdf",
                s3_key=f"dummy/{i}/{page}.pdf",
                content_type="application/pdf",
                file_size_bytes=12,
            )
            await db.application_documents.insert_one(upload.model_dump(exclude={"id"}))
    await db.daily_follow_ups.insert_one(
        {
            "import_key": "dummy:fresh",
            "is_deleted": False,
            "version": 1,
            "lead_id": lead["id"],
            "assigned_to": pool[-1],
            "employee_name": "Wrong snapshot",
            "status": "FOLLOW UP PENDING",
            "remarks": "Fresh note",
            "history": [],
        }
    )
    return rotation, pool, fresh, create, rows, lead


async def complete(service, actor, plan):
    await service.confirm(actor, plan["preview_hash"])
    for _ in range(10):
        state = await service.step(actor, plan["preview_hash"])
        if state["status"] == "completed":
            return state
    raise AssertionError("Run did not complete")


def business(row, daily=False):
    ignore = (
        {"assigned_to", "employee_name", "version"}
        if daily
        else {
            "assigned_to",
            "assigned_by",
            "assigned_at",
            "updated_at",
            "version",
            "assignment_origin",
            "assignment_token",
            "auto_assignment_eligible",
            "assignment_pending",
            "assignment_error",
            "assignment_rotation_operation",
            "assignment_sequence",
            "assignment_reserved_employee",
            "assignment_decision",
        }
    )
    return {k: v for k, v in row.items() if k not in ignore}


@pytest.mark.parametrize("count,size", [(8, 2), (20, 2), (20, 3)])
async def test_full_plan_persisted_rotation_and_daily_preservation(
    intake_context, mock_redis, count, size
):
    rotation, pool, _fresh, create, original, lead = await seed(
        intake_context, mock_redis, count, size
    )
    _client, db, owner, _, _headers, _, _ = intake_context
    service = Redistribution(db)
    fresh_before = await db.leads.find_one({"_id": ObjectId(lead["id"])})
    cursors_before = await db.auto_assignment_rotation.find({}).to_list(None)
    daily_before = await db.daily_follow_ups.find({}).to_list(None)
    uploads = await db.application_documents.find({}).to_list(None)
    grants = {
        name: await db[name].find({}).to_list(None)
        for name in ["permissions", "roles", "employee_roles", "role_permissions"]
    }
    counts_before = {
        name: await db[name].count_documents({})
        for name in await db.list_collection_names()
    }
    plan = await service.preview(owner)
    assert plan["summary"]["eligible"] == count
    assert plan["starting_cursor"]["sequence"] == count + 1
    assert {
        name: await db[name].count_documents({})
        for name in await db.list_collection_names()
    } == counts_before
    assert await db.auto_assignment_rotation.find({}).to_list(None) == cursors_before
    result = await complete(service, owner, plan)
    assert result["status"] == "completed" and result["processed"] == len(plan["items"])
    for item in plan["items"]:
        row = await db[item["collection"]].find_one({"_id": ObjectId(item["id"])})
        assert row["assigned_to"] == item["employee_id"]
    for old in original:
        current = await db.applications.find_one({"_id": old["_id"]})
        assert business(current) == business(old)
    for old in daily_before:
        current = await db.daily_follow_ups.find_one({"_id": old["_id"]})
        assert business(current, True) == business(old, True)
        if old.get("application_id"):
            source = await db.applications.find_one(
                {"_id": ObjectId(old["application_id"])}
            )
        else:
            source = fresh_before
        assert current["assigned_to"] == source["assigned_to"]
        employee = await db.employees.find_one(
            {"_id": ObjectId(current["assigned_to"])}
        )
        assert current["employee_name"] == employee["display_name"]
    assert await db.application_documents.find({}).to_list(None) == uploads
    assert await db.leads.find_one({"_id": fresh_before["_id"]}) == fresh_before
    assert await db.daily_follow_ups.count_documents({}) == len(daily_before)
    after = await rotation.settings()
    assert (
        after["sequence"] == 1
        and after["document_collection_sequence"] == 2 * count + 1
    )
    expected = pool[(2 * count + 1) % size]
    assert (await create(100))["assigned_to"] == expected
    for name, before in grants.items():
        assert await db[name].find({}).to_list(None) == before
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "document_collection_redistributed"}
        )
        == count
    )
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "daily_ownership_synchronized"}
        )
        == plan["summary"]["daily_synchronized"]
    )
    print(
        "REDISTRIBUTION_EVIDENCE",
        json.dumps(
            {
                "pool": pool,
                "summary": plan["summary"],
                "cursor_before": plan["starting_cursor"],
                "cursor_after": plan["ending_cursor"],
                "fresh_cursor": 1,
                "next_new_employee": expected,
                "results": [
                    {
                        k: v
                        for k, v in i.items()
                        if k
                        in [
                            "collection",
                            "id",
                            "old_employee_id",
                            "employee_id",
                            "reference",
                        ]
                    }
                    for i in plan["items"]
                ],
            }
        ),
        flush=True,
    )
    before = await rotation.settings()
    assert (await service.confirm(owner, plan["preview_hash"]))["status"] == "completed"
    assert (await service.step(owner, plan["preview_hash"]))["status"] == "completed"
    assert await rotation.settings() == before
    assert (await service.preview(owner))["completed"]


@pytest.mark.parametrize("fail_at", [0, 2])
async def test_rollback_partial_progress_and_idempotent_recovery(
    intake_context, mock_redis, monkeypatch, fail_at
):
    import app.features.leads.redistribution as module
    from app.core.exceptions import ConflictError

    rotation, _pool, _fresh, _create, rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    service = Redistribution(db)
    plan = await service.preview(owner)
    await service.confirm(owner, plan["preview_hash"])
    original = module.write_audit_log
    calls = 0

    async def fail(db, **kwargs):
        nonlocal calls
        if kwargs["event_type"] == "document_collection_redistributed":
            if calls == fail_at:
                raise RuntimeError("isolated fault after ownership/cursor/Daily writes")
            calls += 1
        await original(db, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(module, "write_audit_log", fail)
        with pytest.raises(ConflictError):
            await service.step(owner, plan["preview_hash"])
    job = await db.assignment_redistribution_runs.find_one({"_id": RUN})
    assert (
        job["status"] == "failed"
        and job["processed"] == fail_at
        and job["lease"] is None
    )
    assert (await rotation.settings())["document_collection_sequence"] == 9 + fail_at
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "document_collection_redistributed"}
        )
        == fail_at
    )
    for row in rows[fail_at:]:
        assert await db.applications.find_one({"_id": row["_id"]}) == row
    for item in plan["items"][:fail_at]:
        source = await db.applications.find_one({"_id": ObjectId(item["id"])})
        assert source["assigned_to"] == item["employee_id"]
        async for daily in db.daily_follow_ups.find({"application_id": item["id"]}):
            assert daily["assigned_to"] == item["employee_id"]
    await complete(service, owner, plan)
    assert (await rotation.settings())["document_collection_sequence"] == 17
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "document_collection_redistributed"}
        )
        == 8
    )


@pytest.mark.parametrize("change", ["daily", "cursor", "settings"])
async def test_stale_plan_requires_explicit_repreview_of_remaining(
    intake_context, mock_redis, change
):
    from app.core.exceptions import ConflictError

    rotation, _pool, _fresh, create, _rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    service = Redistribution(db)
    first = await service.preview(owner)
    await service.confirm(owner, first["preview_hash"])
    extra = None
    if change == "daily":
        row = await db.daily_follow_ups.find_one(
            {"application_id": first["items"][0]["id"]}
        )
        await db.daily_follow_ups.update_one(
            {"_id": row["_id"]},
            {"$set": {"remarks": "New business note"}, "$inc": {"version": 1}},
        )
    elif change == "cursor":
        extra = await create(100)
    else:
        await db.auto_assignment_settings.update_one(
            {"_id": "default"}, {"$inc": {"version": 1}}
        )
    with pytest.raises(ConflictError):
        await service.step(owner, first["preview_hash"])
    assert (await db.assignment_redistribution_runs.find_one({"_id": RUN}))[
        "processed"
    ] == 0
    revised = await service.preview(owner)
    assert (
        revised["preview_hash"] != first["preview_hash"] and revised["generation"] == 2
    )
    assert revised["summary"]["eligible"] == 8
    await complete(service, owner, revised)
    assert (await rotation.settings())["document_collection_sequence"] == 17 + (
        change == "cursor"
    )
    if extra:
        assert (
            await db.audit_logs.count_documents(
                {
                    "event_type": "document_collection_redistributed",
                    "metadata.record_id": extra["id"],
                }
            )
            == 0
        )
    if change == "daily":
        assert (await db.daily_follow_ups.find_one({"_id": row["_id"]}))[
            "remarks"
        ] == "New business note"


async def test_concurrent_confirmation_execution_and_expired_lease(
    intake_context, mock_redis
):
    import asyncio
    from datetime import timedelta

    from app.core.exceptions import ConflictError

    rotation, _pool, _fresh, _create, _rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    service = Redistribution(db)
    plan = await service.preview(owner)
    confirmed = await asyncio.gather(
        service.confirm(owner, plan["preview_hash"]),
        service.confirm(owner, plan["preview_hash"]),
    )
    assert all(row["preview_hash"] == plan["preview_hash"] for row in confirmed)
    assert await db.assignment_redistribution_items.count_documents(
        {"run": RUN}
    ) == len(plan["items"])
    await db.assignment_redistribution_runs.update_one(
        {"_id": RUN},
        {
            "$set": {
                "lease": "lost-process",
                "lease_until": utc_now() + timedelta(seconds=30),
            }
        },
    )
    with pytest.raises(ConflictError):
        await service.step(owner, plan["preview_hash"])
    await db.assignment_redistribution_runs.update_one(
        {"_id": RUN}, {"$set": {"lease_until": utc_now() - timedelta(seconds=1)}}
    )
    results = await asyncio.gather(
        *[service.step(owner, plan["preview_hash"]) for _ in range(4)],
        return_exceptions=True,
    )
    assert any(isinstance(row, dict) for row in results)
    assert all(isinstance(row, (dict, ConflictError)) for row in results)
    await complete(service, owner, plan)
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "document_collection_redistributed"}
        )
        == 8
    )
    assert (await rotation.settings())["document_collection_sequence"] == 17


async def test_ambiguous_links_moved_records_registration_and_manual_rows(
    intake_context, mock_redis
):
    from app.features.auth.models import User

    _rotation, pool, _fresh, _create, rows, lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    ambiguous = await db.daily_follow_ups.find_one(
        {"application_id": str(rows[0]["_id"])}
    )
    await db.daily_follow_ups.update_one(
        {"_id": ambiguous["_id"]}, {"$set": {"lead_id": lead["id"]}}
    )
    await db.applications.update_one(
        {"_id": rows[1]["_id"]}, {"$set": {"lead_id": lead["id"]}}
    )
    await db.users.insert_one(
        User(mobile="9899111111", role="customer").model_dump(exclude={"id"})
    )
    manual = {
        "import_key": "dummy:manual",
        "is_deleted": False,
        "version": 1,
        "customer_id": str(ObjectId()),
        "assigned_to": pool[-1],
        "employee_name": "Manual employee",
        "remarks": "Preserve manual note",
    }
    manual["_id"] = (await db.daily_follow_ups.insert_one(manual)).inserted_id
    moved = await db.applications.find_one({"status": "disbursed"})
    await db.daily_follow_ups.insert_one(
        {
            "import_key": "dummy:moved",
            "is_deleted": False,
            "version": 1,
            "application_id": str(moved["_id"]),
            "assigned_to": pool[-1],
            "employee_name": "Stale moved label",
            "remarks": "Keep moved record",
        }
    )
    before_ambiguous = await db.daily_follow_ups.find_one({"_id": ambiguous["_id"]})
    service = Redistribution(db)
    plan = await service.preview(owner)
    assert plan["summary"]["eligible"] == 6
    assert plan["summary"]["registration_only_excluded"] >= 1
    assert {
        "conflicting_application_lead",
        "linked_lead_outside_document_collection",
        "ambiguous_daily_relationship",
        "customer_only_manual_ownership",
    } <= {row["reason"] for row in plan["excluded"]}
    await complete(service, owner, plan)
    assert (
        await db.daily_follow_ups.find_one({"_id": ambiguous["_id"]})
        == before_ambiguous
    )
    assert await db.daily_follow_ups.find_one({"_id": manual["_id"]}) == manual
    assert (await db.daily_follow_ups.find_one({"import_key": "dummy:moved"}))[
        "assigned_to"
    ] == moved["assigned_to"]
    assert (await db.leads.find_one({"_id": ObjectId(lead["id"])}))[
        "assigned_to"
    ] == lead["assigned_to"]


async def test_owner_http_boundary_confirmation_and_stale_preview(
    intake_context, mock_redis
):
    from app.features.auth.service import AuthService, RequestContext

    await seed(intake_context, mock_redis, 8)
    client, db, _owner, employees, headers, _, _ = intake_context
    auth = await AuthService(db, mock_redis).issue_session(
        user=employees[0][1],
        ctx=RequestContext(ip_address="127.0.0.1", user_agent="isolated"),
        login_method="password",
    )
    employee_headers = {"Authorization": "Bearer " + auth.access_token}
    root = "/api/v1/leads/auto-assignment/redistribution"
    for path, method in [
        ("", "get"),
        ("/preview", "get"),
        ("/confirm", "post"),
        ("/step", "post"),
    ]:
        kwargs = (
            {"json": {"preview_hash": "a" * 64, "confirm": True}}
            if method == "post"
            else {}
        )
        assert (
            await getattr(client, method)(
                root + path, headers=employee_headers, **kwargs
            )
        ).status_code == 403
    assert (
        await client.post(
            root + "/confirm",
            headers=headers,
            json={"preview_hash": "a" * 64, "confirm": False},
        )
    ).status_code == 422
    plan = (await client.get(root + "/preview", headers=headers)).json()["data"]
    assert await db.assignment_redistribution_runs.count_documents({}) == 0
    await db.applications.update_one(
        {"_id": ObjectId(plan["items"][0]["id"])}, {"$inc": {"version": 1}}
    )
    assert (
        await client.post(
            root + "/confirm",
            headers=headers,
            json={"preview_hash": plan["preview_hash"], "confirm": True},
        )
    ).status_code == 409
    assert await db.assignment_redistribution_runs.count_documents({}) == 0


async def test_future_allocator_synchronizes_linked_daily_without_extra_turn(
    intake_context, mock_redis
):
    rotation, _pool, _fresh, _create, rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    row = rows[0]
    await db.applications.update_one(
        {"_id": row["_id"]},
        {"$set": {"assigned_to": None, "auto_assignment_eligible": True}},
    )
    before = await rotation.settings()
    result = await AutoAssignment(db).assign(
        "applications", str(row["_id"]), owner, source="isolated-future"
    )
    assert result["status"] == "assigned"
    current = await db.applications.find_one({"_id": row["_id"]})
    async for daily in db.daily_follow_ups.find({"application_id": str(row["_id"])}):
        assert daily["assigned_to"] == current["assigned_to"]
    assert (await rotation.settings())["document_collection_sequence"] == before[
        "document_collection_sequence"
    ] + 1
    assert (await rotation.settings())["sequence"] == before["sequence"]


@pytest.mark.parametrize("linked", [False, True])
async def test_document_lead_and_case_only_daily_references(
    intake_context, mock_redis, linked
):
    rotation, pool, _fresh, _create, rows, fresh = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    clone = await db.leads.find_one({"_id": ObjectId(fresh["id"])})
    clone.pop("_id")
    for key in list(clone):
        if key.startswith("assignment_"):
            clone.pop(key)
    clone.update(
        lead_code="DOC-ONLY",
        stage="document_collection",
        assigned_to=None if linked else pool[-1],
        user_id=None,
        customer_id=None,
    )
    lid = (await db.leads.insert_one(clone)).inserted_id
    if linked:
        await db.applications.update_one(
            {"_id": rows[0]["_id"]}, {"$set": {"lead_id": str(lid)}}
        )
    await db.daily_follow_ups.insert_one(
        {
            "import_key": "dummy:doc-lead",
            "is_deleted": False,
            "version": 1,
            "lead_id": str(lid),
            "assigned_to": pool[-1],
            "employee_name": "Stale lead",
            "remarks": "Keep doc lead",
        }
    )
    case = {
        "application_id": str(rows[0]["_id"]),
        "case_type": "loan",
        "current_status": "fresh_lead",
        "is_deleted": False,
        "version": 1,
        "assigned_to": None,
        "remarks": "Keep case",
    }
    cid = (await db.application_workflows.insert_one(case)).inserted_id
    await db.daily_follow_ups.insert_one(
        {
            "import_key": "dummy:case",
            "is_deleted": False,
            "version": 1,
            "case_id": str(cid),
            "assigned_to": pool[-1],
            "employee_name": "Stale case",
            "remarks": "Keep case follow-up",
        }
    )
    service = Redistribution(db)
    plan = await service.preview(owner)
    assert plan["summary"]["eligible"] == 8 + (not linked)
    await complete(service, owner, plan)
    doclead = await db.leads.find_one({"_id": lid})
    assert (await db.daily_follow_ups.find_one({"import_key": "dummy:doc-lead"}))[
        "assigned_to"
    ] == doclead["assigned_to"]
    app = await db.applications.find_one({"_id": rows[0]["_id"]})
    assert (await db.application_workflows.find_one({"_id": cid}))[
        "assigned_to"
    ] == app["assigned_to"]
    assert (await db.daily_follow_ups.find_one({"import_key": "dummy:case"}))[
        "assigned_to"
    ] == app["assigned_to"]
    assert (await rotation.settings())["sequence"] == 1


async def test_transient_transaction_retry_keeps_receipts_unique(
    intake_context, mock_redis, monkeypatch
):
    import app.features.leads.redistribution as module
    from pymongo.errors import OperationFailure

    rotation, _pool, _fresh, _create, _rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    service = Redistribution(db)
    plan = await service.preview(owner)
    original = module.write_audit_log
    failed = False

    async def transient(db, **kwargs):
        nonlocal failed
        if kwargs["event_type"] == "document_collection_redistributed" and not failed:
            failed = True
            raise OperationFailure(
                "isolated write conflict",
                112,
                {"errorLabels": ["TransientTransactionError"]},
            )
        await original(db, **kwargs)

    monkeypatch.setattr(module, "write_audit_log", transient)
    await complete(service, owner, plan)
    assert failed
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "document_collection_redistributed"}
        )
        == 8
    )
    assert (await rotation.settings())["document_collection_sequence"] == 17


async def test_invalid_pool_fails_closed_before_job_or_source_changes(
    intake_context, mock_redis
):
    from app.core.exceptions import ConflictError

    rotation, pool, _fresh, _create, rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    await db.auto_assignment_settings.update_one(
        {"_id": "default"}, {"$set": {"employee_ids": [pool[0], pool[1], pool[1]]}}
    )
    before = await rotation.settings()
    service = Redistribution(db)
    plan = await service.preview(owner)
    assert plan["summary"]["eligible"] == 0
    assert "duplicate_employee_ids" in {r["reason"] for r in plan["excluded"]}
    with pytest.raises(ConflictError):
        await service.confirm(owner, plan["preview_hash"])
    assert await db.assignment_redistribution_runs.count_documents({}) == 0
    assert await rotation.settings() == before
    for row in rows:
        assert await db.applications.find_one({"_id": row["_id"]}) == row


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_REDISTRIBUTION_BROWSER") != "1",
    reason="Opt-in real redistribution Owner browser",
)
async def test_owner_redistribution_browser_and_actual_daily_owners(
    intake_context, mock_redis
):
    import asyncio
    import os
    from pathlib import Path

    import uvicorn

    rotation, _pool, _fresh, _create, rows, lead = await seed(
        intake_context, mock_redis, 20
    )
    client, db, owner, _, _, _, _ = intake_context
    fresh_before = await db.leads.find_one({"_id": ObjectId(lead["id"])})
    daily_before = await db.daily_follow_ups.find({}).to_list(None)
    permissions = await db.role_permissions.find({}).to_list(None)
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=18791,
            log_level="error",
            lifespan="off",
        )
    )
    task = asyncio.create_task(server.serve())
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        root = Path(__file__).resolve().parents[2]
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/document-redistribution-ui-check.mjs"),
            cwd=root,
            env={
                **os.environ,
                "AFS_REDISTRIBUTION_SEED": json.dumps({"ownerMobile": owner.mobile}),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 180)
        print(output.decode(errors="replace"), flush=True)
        assert process.returncode == 0, output.decode(errors="replace")
        run = await db.assignment_redistribution_runs.find_one({"_id": RUN})
        assert run["status"] == "completed" and run["processed"] == 21
        for old in rows:
            new = await db.applications.find_one({"_id": old["_id"]})
            assert business(new) == business(old)
            async for daily in db.daily_follow_ups.find(
                {"application_id": str(old["_id"])}
            ):
                assert daily["assigned_to"] == new["assigned_to"]
        for old in daily_before:
            assert business(
                await db.daily_follow_ups.find_one({"_id": old["_id"]}), True
            ) == business(old, True)
        assert await db.role_permissions.find({}).to_list(None) == permissions
        assert await db.leads.find_one({"_id": fresh_before["_id"]}) == fresh_before
        assert (await rotation.settings())["document_collection_sequence"] == 41
        assert (await rotation.settings())["sequence"] == 1
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task


async def test_late_workspace_creation_fences_changed_source_owner(
    intake_context, mock_redis, monkeypatch
):
    from app.core.exceptions import ConflictError
    from app.features.customer.service import CustomerService
    from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
    from app.features.daily_operations.service import DailyOperationsService

    rotation, _pool, _fresh, _create, rows, _lead = await seed(
        intake_context, mock_redis, 20
    )
    db, owner = intake_context[1:3]
    service = Redistribution(db)
    plan = await service.preview(owner)
    original = CustomerService.get_application_for_staff

    async def after_snapshot(self, *args, **kwargs):
        snapshot = await original(self, *args, **kwargs)
        await complete(service, owner, plan)
        return snapshot

    target = str(rows[-1]["_id"])
    with monkeypatch.context() as patch:
        patch.setattr(CustomerService, "get_application_for_staff", after_snapshot)
        with pytest.raises(ConflictError, match="ownership or details changed"):
            await open_linked(
                DailyOperationsService(db),
                OpenLinkedRequest(entity="application", record_id=target),
                owner,
            )
    assert await db.daily_follow_ups.count_documents({"application_id": target}) == 0
    before = await rotation.settings()
    result = await open_linked(
        DailyOperationsService(db),
        OpenLinkedRequest(entity="application", record_id=target),
        owner,
    )
    source = await db.applications.find_one({"_id": ObjectId(target)})
    assert result["assigned_to"] == source["assigned_to"]
    assert await rotation.settings() == before


async def test_late_identity_link_rolls_back_if_application_owner_changed(
    intake_context, mock_redis
):
    from app.core.exceptions import ConflictError
    from app.features.daily_operations.identity import correction

    _rotation, pool, _fresh, _create, rows, _lead = await seed(
        intake_context, mock_redis, 8
    )
    db, owner = intake_context[1:3]
    app = rows[1]
    daily = {
        "import_key": "dummy:late-identity",
        "is_deleted": False,
        "version": 1,
        "assigned_to": pool[-1],
        "employee_name": "Manual",
        "remarks": "Keep manual",
    }
    oid = (await db.daily_follow_ups.insert_one(daily)).inserted_id
    old = await db.daily_follow_ups.find_one({"_id": oid})
    await db.applications.update_one(
        {"_id": app["_id"]}, {"$set": {"assigned_to": pool[0]}}
    )
    with pytest.raises(ConflictError, match="ownership changed"):
        await correction(
            db,
            owner,
            old,
            {},
            {
                "application_id": str(app["_id"]),
                "customer_id": app["customer_id"],
                "user_id": app["user_id"],
                "working_key": f"application:{app['_id']}",
            },
            "Owner previously reviewed dummy link",
            "identity_link",
        )
    assert await db.daily_follow_ups.find_one({"_id": oid}) == old
