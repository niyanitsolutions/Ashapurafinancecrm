"""Transaction guarantees against an opt-in, owned local replica-set process.

AFS_PARTNER_MONGO_CHECK=1 starts a separate mongod on an ephemeral loopback port.
No application database or existing Mongo service is modified.
"""

import asyncio
import json
import os
import shutil
import socket
import subprocess
import tempfile
from pathlib import Path

import pytest
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection
from pymongo.errors import PyMongoError

from app.core.exceptions import ConflictError
from app.features.auth.models import User
from app.features.referral_partner_management.schemas import CreateReferralPartnerRequest
from app.features.referral_partner_management.service import ReferralPartnerManagementService
from app.security.password import verify_password


@pytest.fixture
async def partner_replica_db():
    if os.environ.get("AFS_PARTNER_MONGO_CHECK") != "1":
        pytest.skip("Opt-in isolated Partner replica-set checks")
    executable = shutil.which("mongod")
    if not executable and os.name == "nt":
        choices = sorted(Path("C:/Program Files/MongoDB/Server").glob("*/bin/mongod.exe"))
        executable = str(choices[-1]) if choices else None
    if not executable:
        pytest.fail("A local mongod executable is required for transaction tests")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    with tempfile.TemporaryDirectory(prefix="afs-partner-replica-") as directory:
        process = await asyncio.create_subprocess_exec(
            executable, "--dbpath", directory, "--bind_ip", "127.0.0.1",
             "--port", str(port), "--replSet", "afsPartnerTest",
             "--logpath", str(Path(directory) / "mongo.log"), "--oplogSize", "64",
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
        )
        connection = AsyncIOMotorClient(
            f"mongodb://127.0.0.1:{port}/?directConnection=true",
            tz_aware=True, serverSelectionTimeoutMS=500,
        )
        try:
            for _ in range(100):
                try:
                    await connection.admin.command("ping")
                    break
                except PyMongoError:
                    if process.returncode is not None:
                        pytest.fail("Disposable mongod exited during startup")
                    await asyncio.sleep(.1)
            else:
                pytest.fail("Disposable mongod did not start")
            await connection.admin.command({
                "replSetInitiate": {"_id": "afsPartnerTest", "members": [
                    {"_id": 0, "host": f"127.0.0.1:{port}"},
                ]},
            })
            for _ in range(150):
                hello = await connection.admin.command("hello")
                if hello.get("setName") == "afsPartnerTest" and hello.get("isWritablePrimary"):
                    break
                await asyncio.sleep(.1)
            else:
                pytest.fail("Disposable replica set did not elect a primary")
            # Discard the initial standalone topology discovery before using sessions.
            connection.close()
            connection = AsyncIOMotorClient(
                f"mongodb://127.0.0.1:{port}/?replicaSet=afsPartnerTest",
                tz_aware=True, serverSelectionTimeoutMS=5000,
            )
            await connection.admin.command("ping")
            db = connection["afs_partner_creation_test"]
            await db.users.create_index("mobile", unique=True)
            await db.referral_partners.create_index("user_id", unique=True)
            await db.create_collection("audit_logs")
            # Warm the existing atomic business-code counter before race tests.
            await db.counters.insert_one({"_id": "REF", "seq": 0})
            yield db
        finally:
            connection.close()
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), 15)
            except TimeoutError:
                process.kill()
                await asyncio.wait_for(process.wait(), 10)


def account():
    return CreateReferralPartnerRequest(
        full_name="Replica Test Partner", mobile="9700000300",
        initial_password="PartnerPass1!", confirm_password="PartnerPass1!",
    )


def owner():
    return User(id=str(ObjectId()), mobile="9000000001", role="owner")


async def test_concurrent_duplicate_creation_commits_only_one_identity_profile_and_audit(partner_replica_db):
    db = partner_replica_db
    service = ReferralPartnerManagementService(db)
    actor = owner()
    results = await asyncio.gather(
        *(service.create_partner(account(), actor) for _ in range(4)),
        return_exceptions=True,
    )
    assert sum(not isinstance(result, Exception) for result in results) == 1
    assert all(not isinstance(result, Exception) or isinstance(result, ConflictError) for result in results), results
    assert await db.users.count_documents({}) == 1
    assert await db.referral_partners.count_documents({}) == 1
    assert await db.audit_logs.count_documents({}) == 1
    user = await db.users.find_one({})
    assert verify_password("PartnerPass1!", user["password_hash"])


@pytest.mark.parametrize("failed_collection", ["referral_partners", "audit_logs"])
async def test_profile_or_audit_failure_rolls_back_identity(partner_replica_db, monkeypatch, failed_collection):
    db = partner_replica_db
    original = AsyncIOMotorCollection.insert_one

    async def fail(collection, *args, **kwargs):
        if collection.database.name == db.name and collection.name == failed_collection:
            raise RuntimeError("Injected transaction failure")
        return await original(collection, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", fail)
    with pytest.raises(RuntimeError, match="Injected transaction failure"):
        await ReferralPartnerManagementService(db).create_partner(account(), owner())
    assert await db.users.count_documents({}) == 0
    assert await db.referral_partners.count_documents({}) == 0
    assert await db.audit_logs.count_documents({}) == 0


async def test_real_service_rejects_temporary_password_reuse_before_saving(partner_replica_db, mock_redis):
    from app.core.exceptions import ValidationError
    from app.features.auth.service import AuthService
    from app.features.referral_partner_management.dependencies import require_referral_partner

    db = partner_replica_db
    payload = account().model_copy(update={"temporary_password": True})
    partner = await ReferralPartnerManagementService(db).create_partner(payload, owner())
    before = await db.users.find_one({"_id": ObjectId(partner.user_id)})
    service = AuthService(db, mock_redis)
    with pytest.raises(ValidationError, match="New password must differ from your current password"):
        await service.change_password(
            user_id=partner.user_id, current_password="PartnerPass1!", new_password="PartnerPass1!",
        )
    assert await db.users.find_one({"_id": before["_id"]}) == before
    assert before["must_change_password"] is True
    assert await db.audit_logs.count_documents({"event_type": "password_change"}) == 0

    await service.change_password(
        user_id=partner.user_id, current_password="PartnerPass1!", new_password="ChangedPass2!",
    )
    after = await db.users.find_one({"_id": before["_id"]})
    assert after["password_hash"] != before["password_hash"]
    assert verify_password("ChangedPass2!", after["password_hash"])
    assert not verify_password("PartnerPass1!", after["password_hash"])
    assert after["must_change_password"] is False
    assert require_referral_partner(User.model_validate(after)).require_id() == partner.user_id
    assert await db.audit_logs.count_documents({"event_type": "password_change"}) == 1


@pytest.mark.parametrize("role", ["customer", "referral_partner"])
async def test_existing_employee_membership_password_change_compatibility(partner_replica_db, mock_redis, role):
    from test_identity_access_batch import (
        test_explicit_membership_preserves_identity_credentials_and_session_role as check_membership,
    )

    await check_membership(partner_replica_db, mock_redis, role)


@pytest.mark.skipif(os.environ.get("AFS_PARTNER_BROWSER_CHECK") != "1", reason="Opt-in Partner browser checks")
async def test_owner_employee_and_partner_browser_journey(
    partner_replica_db, client, mock_db, owner_headers, master_data,
):
    import uvicorn
    from test_referral_partner_management import _create_employee, _grant_partner_permission

    from app.config.database import get_database

    employee = await _create_employee(client, owner_headers, master_data, "9500000400", "partner.audit@example.com")
    await _grant_partner_permission(client, owner_headers, employee["id"], ["view", "create"])
    await mock_db.users.update_many({"role": "employee"}, {"$set": {"must_change_password": False}})
    for name in await mock_db.list_collection_names():
        rows = await mock_db[name].find({}).to_list(None)
        if rows:
            await partner_replica_db[name].insert_many(rows)
    app = client._transport.app
    app.dependency_overrides[get_database] = lambda: partner_replica_db
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        api_port = listener.getsockname()[1]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        ui_port = listener.getsockname()[1]
    root = Path(__file__).resolve().parents[2]
    frontend = Path(os.environ.get("AFS_FRONTEND_VALIDATION_ROOT", str(root / "frontend"))).resolve()
    assert frontend.is_relative_to(root.resolve())
    vite_command = ["preview"] if os.environ.get("AFS_FRONTEND_VALIDATION_ROOT") else []
    if vite_command:
        assert (frontend / "dist/index.html").is_file(), "Build the clean release frontend before browser validation"
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=api_port, log_level="error", lifespan="off"))
    server_task = asyncio.create_task(server.serve())
    ui = await asyncio.create_subprocess_exec(
        str(node), "node_modules/vite/bin/vite.js", *vite_command, "--host", "127.0.0.1", "--port", str(ui_port), "--strictPort",
        cwd=frontend, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    browser = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(.05)
        assert server.started
        environment = dict(os.environ, AFS_PARTNER_UI_PORT=str(ui_port), AFS_PARTNER_API_PORT=str(api_port))
        browser = await asyncio.create_subprocess_exec(
            str(node), str(root / "scripts/partner-account-creation-ui-check.mjs"),
            cwd=root, env=environment,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(browser.communicate(), 240)
        assert browser.returncode == 0, output.decode(errors="replace")
        results = json.loads(output)
        assert len(results) == 3
        assert all(row["employee_denied"] and row["owner_created"] and row["partner_changed_password"] for row in results)
        assert await partner_replica_db.referral_partners.count_documents({}) == 3
    finally:
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        ui.terminate()
        await ui.wait()
        server.should_exit = True
        await server_task
