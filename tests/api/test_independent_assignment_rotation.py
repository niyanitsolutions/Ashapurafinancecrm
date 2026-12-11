"""Shared configuration, independent successful turns, recovery and real Mongo races."""

import asyncio
import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest
from app.features.auth.models import User
from app.features.employee.models import Employee
from app.features.leads.assignment_rotation import Rotation
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.features.leads.indexes import ensure_lead_indexes
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection
from pymongo.errors import AutoReconnect, PyMongoError
from test_unified_operations import insert, seed_team


async def setup(db):
    await ensure_lead_indexes(db)
    owner, employees = await seed_team(db)
    original_employee, _original_user = employees[0]
    role = await db.employee_roles.find_one(
        {"employee_id": original_employee.require_id()}
    )
    for index in range(3, 6):
        user = User(mobile=f"980070000{index}", role="employee")
        user.id = await insert(db, "users", user)
        employee = Employee.model_validate(
            {
                **original_employee.model_dump(exclude={"id"}),
                "user_id": user.require_id(),
                "employee_code": f"ROTATION-{index}",
                "mobile": user.mobile,
                "display_name": f"Emp {index + 1}",
            }
        )
        employee.id = await insert(db, "employees", employee)
        await db.employee_roles.insert_one(
            {
                "employee_id": employee.require_id(),
                "role_id": role["role_id"],
                "is_deleted": False,
                "status": "active",
            }
        )
        employees.append((employee, user))
    pool = [e.require_id() for e, _ in employees]
    service = AutoAssignment(db)
    await service.save(AssignmentSettings(enabled=True, employee_ids=pool), owner)
    return service, owner, employees, pool


async def intake(db, collection, index, stage="fresh", **values):
    row = {
        "_id": ObjectId(),
        "assigned_to": None,
        "auto_assignment_eligible": True,
        "assignment_pending": True,
        "version": 1,
        "is_deleted": False,
        "product_category": "loan",
        "stage": stage,
        "status": "new" if collection == "leads" else "draft",
        "lead_code": f"ROT-{index}",
        **values,
    }
    await db[collection].insert_one(row)
    return row


async def assign(service, owner, collection, index, **values):
    row = await intake(service.db, collection, index, **values)
    await service.assign(collection, str(row["_id"]), owner)
    return await service.db[collection].find_one({"_id": row["_id"]})


async def test_exact_six_employee_examples_and_cross_module_independence(mock_db):
    service, owner, _, pool = await setup(mock_db)
    fresh = [await assign(service, owner, "leads", i) for i in range(8)]
    documents = [await assign(service, owner, "applications", i) for i in range(9)]
    assert [r["assigned_to"] for r in fresh] == pool + pool[:2]
    assert [r["assigned_to"] for r in documents] == pool + pool[:3]
    states = mock_db.auto_assignment_rotation
    assert (await states.find_one({"_id": "fresh_leads"}))["next_employee_id"] == pool[
        2
    ]
    assert (await states.find_one({"_id": "document_collection"}))[
        "next_employee_id"
    ] == pool[3]
    before = await states.find_one({"_id": "document_collection"})
    assert (await assign(service, owner, "leads", 8))["assigned_to"] == pool[2]
    assert await states.find_one({"_id": "document_collection"}) == before
    before = await states.find_one({"_id": "fresh_leads"})
    assert (await assign(service, owner, "applications", 9))["assigned_to"] == pool[3]
    assert await states.find_one({"_id": "fresh_leads"}) == before
    for i in range(10, 25):
        await assign(service, owner, "leads", i)
        await assign(service, owner, "applications", i)
    assert (await service.settings())["employee_ids"] == pool


async def test_config_reorder_removal_pause_and_ineligible_employee(mock_db):
    service, owner, employees, pool = await setup(mock_db)
    for i in range(2):
        await assign(service, owner, "leads", i)
    await assign(service, owner, "applications", 0)
    # Each cursor keeps its own next identity when order changes.
    reordered = [pool[5], pool[2], pool[0], pool[1], pool[3], pool[4]]
    await service.save(
        AssignmentSettings(enabled=False, employee_ids=reordered, version=1), owner
    )
    before = await mock_db.auto_assignment_rotation.find({}).to_list(None)
    paused = await assign(service, owner, "leads", 10)
    assert paused["assigned_to"] is None
    assert await mock_db.auto_assignment_rotation.find({}).to_list(None) == before
    await service.save(
        AssignmentSettings(enabled=True, employee_ids=reordered, version=2), owner
    )
    assert (await assign(service, owner, "leads", 11))["assigned_to"] == pool[2]
    assert (await assign(service, owner, "applications", 1))["assigned_to"] == pool[1]
    # Fresh now points at Emp 1; remove it and resume at its old successor Emp 2.
    reduced = [eid for eid in reordered if eid != pool[0]]
    await service.save(
        AssignmentSettings(enabled=True, employee_ids=reduced, version=3), owner
    )
    assert (await assign(service, owner, "leads", 12))["assigned_to"] == pool[1]
    await mock_db.users.update_one(
        {"_id": ObjectId(employees[3][1].require_id())},
        {"$set": {"status": "inactive"}},
    )
    assert (await assign(service, owner, "leads", 13))["assigned_to"] == pool[4]
    assert (await assign(service, owner, "leads", 14))["assigned_to"] == pool[5]
    # Re-added selections enter the shared order without resetting either stream.
    await service.save(
        AssignmentSettings(enabled=True, employee_ids=reordered, version=4), owner
    )
    assert (await assign(service, owner, "leads", 15))["assigned_to"] == pool[2]
    assert (await assign(service, owner, "leads", 16))["assigned_to"] == pool[0]


async def test_empty_pool_and_no_eligible_employees_do_not_consume_turns(mock_db):
    service, owner, _, pool = await setup(mock_db)
    await mock_db.employees.update_many({}, {"$set": {"status": "inactive"}})
    row = await assign(service, owner, "applications", 0)
    assert row["assigned_to"] is None
    assert (await service.settings())["document_collection_sequence"] == 0
    await mock_db.employees.update_one(
        {"_id": ObjectId(pool[0])}, {"$set": {"status": "active"}}
    )
    assert (await assign(service, owner, "applications", 1))["assigned_to"] == pool[0]
    await service.save(
        AssignmentSettings(enabled=False, employee_ids=[], version=1), owner
    )
    assert (await assign(service, owner, "leads", 0))["assigned_to"] is None
    assert (await service.settings())["sequence"] == 0


async def test_legacy_cursor_adoption_and_existing_records_are_preserved(mock_db):
    service, owner, _, pool = await setup(mock_db)
    await mock_db.auto_assignment_settings.update_one(
        {"_id": "default"}, {"$set": {"sequence": 8, "document_collection_sequence": 9}}
    )
    protected = []
    for i, fields in enumerate(
        [
            {"assigned_to": pool[4], "assignment_origin": "manual"},
            {
                "assigned_to": pool[5],
                "active_work_transfer_id": str(ObjectId()),
                "auto_assignment_eligible": False,
            },
            {"stage": "rejected"},
            {"auto_assignment_eligible": False},
        ]
    ):
        protected.append(await intake(mock_db, "leads", 50 + i, **fields))
    for row in protected:
        await service.assign("leads", str(row["_id"]), owner)
        assert await mock_db.leads.find_one({"_id": row["_id"]}) == row
    assert (await assign(service, owner, "leads", 0))["assigned_to"] == pool[2]
    assert (await assign(service, owner, "applications", 0))["assigned_to"] == pool[3]
    # Entering Document Collection retains the owner and does not consume a turn.
    row = await assign(service, owner, "leads", 1)
    await mock_db.leads.update_one(
        {"_id": row["_id"]}, {"$set": {"stage": "document_collection"}}
    )
    before = await service.settings()
    await service.assign("leads", str(row["_id"]), owner)
    assert await service.settings() == before


@pytest.fixture
async def standalone_db():
    if os.environ.get("AFS_ROTATION_MONGO_CHECK") != "1":
        pytest.skip("Opt-in disposable standalone Mongo rotation checks")
    executable = shutil.which("mongod")
    if not executable and os.name == "nt":
        choices = sorted(
            Path("C:/Program Files/MongoDB/Server").glob("*/bin/mongod.exe")
        )
        executable = str(choices[-1]) if choices else None
    assert executable, "Local mongod is required for the explicit concurrency check"
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="afs-rotation-test-") as directory:
        process = await asyncio.create_subprocess_exec(
            executable,
            "--dbpath",
            directory,
            "--bind_ip",
            "127.0.0.1",
            "--port",
            str(port),
            "--logpath",
            str(Path(directory) / "mongo.log"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        connection = AsyncIOMotorClient(
            f"mongodb://127.0.0.1:{port}/", tz_aware=True, serverSelectionTimeoutMS=500
        )
        try:
            for _ in range(100):
                try:
                    await connection.admin.command("ping")
                    break
                except PyMongoError:
                    await asyncio.sleep(0.1)
            else:
                pytest.fail("Disposable standalone Mongo did not start")
            yield connection["afs_rotation_test"]
        finally:
            connection.close()
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 15)
            except TimeoutError:
                process.kill()
                await process.wait()


@pytest.fixture
async def rotation_replica_db(monkeypatch):
    if os.environ.get("AFS_ROTATION_MONGO_CHECK") != "1":
        pytest.skip("Opt-in disposable replica rotation checks")
    from test_partner_account_creation_mongo import partner_replica_db

    monkeypatch.setenv("AFS_PARTNER_MONGO_CHECK", "1")
    generator = partner_replica_db.__wrapped__()
    database = await anext(generator)
    try:
        yield database
    finally:
        await generator.aclose()


async def test_real_concurrent_both_streams_and_duplicate_requests(rotation_replica_db):
    db = rotation_replica_db
    service, owner, _, pool = await setup(db)
    fresh = [await intake(db, "leads", i) for i in range(18)]
    documents = [await intake(db, "applications", i) for i in range(18)]
    await asyncio.gather(
        *(
            AutoAssignment(db).assign(collection, str(row["_id"]), owner)
            for collection, rows in [("leads", fresh), ("applications", documents)]
            for row in rows
        )
    )
    for collection, sign in [("leads", 1), ("applications", -1)]:
        rows = (
            await db[collection]
            .find({})
            .sort("assignment_sequence", sign)
            .to_list(None)
        )
        assert [row.get("assignment_sequence") for row in rows] == [
            sign * n for n in range(1, 19)
        ], rows
        assert [row["assigned_to"] for row in rows] == pool * 3
    settings = await service.settings()
    assert settings["sequence"] == settings["document_collection_sequence"] == 18
    await asyncio.gather(
        *(
            AutoAssignment(db).assign("leads", str(fresh[0]["_id"]), owner)
            for _ in range(6)
        )
    )
    assert await service.settings() == settings
    duplicate = await intake(db, "leads", 99)
    await asyncio.gather(
        *(
            AutoAssignment(db).assign("leads", str(duplicate["_id"]), owner)
            for _ in range(6)
        )
    )
    duplicate = await db.leads.find_one({"_id": duplicate["_id"]})
    assert (
        duplicate["assigned_to"] == pool[0] and duplicate["assignment_sequence"] == 19
    )
    assert (await service.settings())["sequence"] == 19
    assert (await service.settings())["document_collection_sequence"] == 18
    assert (
        await db.auto_assignment_rotation.count_documents(
            {"pending": {"$exists": True}}
        )
        == 0
    )


async def test_real_write_failures_and_commit_recovery_without_skips(
    rotation_replica_db, monkeypatch
):
    db = rotation_replica_db
    service, owner, _, pool = await setup(db)
    original_update = AsyncIOMotorCollection.update_one
    original_finish = AsyncIOMotorCollection.find_one_and_update
    failing = {"before": True, "after": False, "finish": False}

    async def write(collection, query, update, *args, **kwargs):
        if collection.name == "leads" and update.get("$set", {}).get(
            "assignment_rotation_operation"
        ):
            if failing["before"]:
                failing["before"] = False
                raise AutoReconnect("Injected pre-write failure")
            result = await original_update(collection, query, update, *args, **kwargs)
            if failing["after"]:
                failing["after"] = False
                raise AutoReconnect("Injected unknown write outcome")
            return result
        return await original_update(collection, query, update, *args, **kwargs)

    async def finish(collection, query, update, *args, **kwargs):
        if collection.name == "auto_assignment_rotation" and failing["finish"]:
            failing["finish"] = False
            raise AutoReconnect("Injected cursor publication failure")
        return await original_finish(collection, query, update, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", write)
    monkeypatch.setattr(AsyncIOMotorCollection, "find_one_and_update", finish)
    first = await assign(service, owner, "leads", 0)
    assert first["assigned_to"] is None
    assert (await service.settings())["sequence"] == 0
    # The failed intake becomes ineligible before recovery. Its stale writer must
    # be fenced, and the next successful intake must use the SAME unconsumed slot.
    await db.leads.update_one({"_id": first["_id"]}, {"$set": {"stage": "rejected"}})
    second = await assign(service, owner, "leads", 1)
    assert second["assigned_to"] == pool[0] and second["assignment_sequence"] == 1
    failing["after"] = True
    third = await assign(service, owner, "leads", 2)
    # A failed source write is inside the transaction now: neither ownership nor
    # the cursor is committed. Explicit retry uses the same next employee.
    assert third["assigned_to"] is None
    assert (await service.settings())["sequence"] == 1
    await service.assign("leads", str(third["_id"]), owner, source="retry")
    third = await db.leads.find_one({"_id": third["_id"]})
    assert third["assigned_to"] == pool[1]
    await Rotation(AutoAssignment(db)).recover()
    assert (await service.settings())["sequence"] == 2
    failing["finish"] = True
    fourth = await assign(service, owner, "leads", 3)
    assert fourth["assigned_to"] is None
    assert (await service.settings())["sequence"] == 2
    # No other module has to acquire or recover the stuck Fresh cursor.
    document = await assign(service, owner, "applications", 0)
    assert document["assigned_to"] == pool[0]
    await AutoAssignment(db).recover()
    assert (await service.settings())["sequence"] == 3
    assert (await assign(service, owner, "leads", 4))["assigned_to"] == pool[3]


async def test_real_delayed_writer_is_fenced_after_cancelled_turn(
    rotation_replica_db, monkeypatch
):
    db = rotation_replica_db
    service, owner, _, pool = await setup(db)
    entered, release = asyncio.Event(), asyncio.Event()
    first = await intake(db, "leads", 0)
    original = AsyncIOMotorCollection.update_one

    async def delayed(collection, query, update, *args, **kwargs):
        if (
            collection.name == "leads"
            and query.get("_id") == first["_id"]
            and update.get("$set", {}).get("assignment_rotation_operation")
            and not entered.is_set()
        ):
            entered.set()
            await release.wait()
        return await original(collection, query, update, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", delayed)
    task = asyncio.create_task(service.assign("leads", str(first["_id"]), owner))
    try:
        await asyncio.wait_for(entered.wait(), 10)
        await db.leads.update_one(
            {"_id": first["_id"]}, {"$set": {"stage": "rejected"}}
        )
        second = await assign(AutoAssignment(db), owner, "leads", 1)
        assert second["assigned_to"] == pool[0]
    finally:
        release.set()
        await task
    assert (await db.leads.find_one({"_id": first["_id"]}))["assigned_to"] is None
    assert (await service.settings())["sequence"] == 1
    assert (await assign(service, owner, "leads", 2))["assigned_to"] == pool[1]
