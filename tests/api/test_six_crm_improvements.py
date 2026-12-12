"""Six-feature acceptance on disposable MongoDB and exact existing permissions."""

import pytest
from app.core.exceptions import ValidationError
from app.features.auth.models import User
from app.features.bin.permanent import cleanup_files
from app.features.bin.service import BinService
from app.utils.datetime import utc_now
from bson import ObjectId


@pytest.fixture
def storage(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(
        "app.config.storage.get_storage_config",
        lambda: SimpleNamespace(bucket_name="isolated-bucket"),
    )
    keys = []
    monkeypatch.setattr(
        "app.services.storage.client.get_s3_client",
        lambda: SimpleNamespace(delete_object=lambda **data: keys.append(data)),
    )
    return keys


async def account(db, mobile="9898000001"):
    user = User(mobile=mobile, role="customer")
    uid = (await db.users.insert_one(user.model_dump(exclude={"id"}))).inserted_id
    oid = (
        await db.customers.insert_one(
            {
                "user_id": str(uid),
                "full_name": "Synthetic Ravi",
                "mobile": mobile,
                "customer_code": "CUS-SYNTH",
                "status": "active",
                "is_deleted": False,
                "version": 1,
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
        )
    ).inserted_id
    return uid, oid


def owner():
    return User(id=str(ObjectId()), mobile="9898999999", role="owner")


async def test_bin_restore_purge_recreation_and_audit(partner_replica_db, storage):
    db = partner_replica_db
    actor = owner()
    service = BinService(db)
    uid, cid = await account(db)
    entry = await service.delete("customers", str(cid), actor)
    rows, _ = await service.list_bin(resource_key=None, search=None, skip=0, limit=20)
    assert rows[0].record_summary == "Synthetic Ravi"
    await service.restore(entry.require_id(), actor)
    assert await db.users.find_one({"_id": uid}) and await db.customers.find_one(
        {"_id": cid}
    )
    entry = await service.delete("customers", str(cid), actor)
    await service.permanent_delete(entry.require_id(), actor)
    assert await db.users.find_one({"_id": uid}) is None
    assert await db.customers.find_one({"_id": cid}) is None
    assert (await service.list_bin(resource_key=None, search=None, skip=0, limit=20))[
        1
    ] == 0
    assert await db.audit_logs.count_documents({"event_type": "bin_record_purged"}) == 1
    await service.permanent_delete(entry.require_id(), actor)
    await account(db)
    assert await db.users.count_documents({"mobile": "9898000001"}) == 1


async def test_document_file_outbox_retry_and_retention(
    partner_replica_db, storage, monkeypatch
):
    from types import SimpleNamespace

    db = partner_replica_db
    actor = owner()
    service = BinService(db)
    aid = (
        await db.applications.insert_one(
            {
                "application_code": "APP-SYNTH",
                "status": "draft",
                "is_deleted": False,
                "version": 1,
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
        )
    ).inserted_id
    await db.application_documents.insert_one(
        {
            "application_id": str(aid),
            "s3_key": "dummy/private-proof.pdf",
            "s3_version_id": "dummy-v1",
        }
    )
    entry = await service.delete("applications", str(aid), actor)

    def fail(**kwargs):
        raise OSError("isolated storage failure")

    monkeypatch.setattr(
        "app.services.storage.client.get_s3_client",
        lambda: SimpleNamespace(delete_object=fail),
    )
    result = await service.permanent_delete(entry.require_id(), actor)
    assert result["files_pending"] == 1
    assert (
        await db.application_documents.count_documents({"application_id": str(aid)})
        == 0
    )
    monkeypatch.setattr(
        "app.services.storage.client.get_s3_client",
        lambda: SimpleNamespace(delete_object=lambda **data: storage.append(data)),
    )
    assert await cleanup_files(db) == 0
    assert (
        storage[0]["Key"] == "dummy/private-proof.pdf"
        and storage[0]["VersionId"] == "dummy-v1"
    )
    assert await db.bin_file_cleanup.count_documents({"done": False}) == 0


async def test_retention_hold_financial_and_shared_identity_preserved(
    partner_replica_db, storage
):
    db = partner_replica_db
    actor = owner()
    service = BinService(db)
    uid, cid = await account(db)
    await db.employees.insert_one(
        {"user_id": str(uid), "status": "active", "is_deleted": False}
    )
    entry = await service.delete("customers", str(cid), actor)
    await service.permanent_delete(entry.require_id(), actor)
    assert await db.users.find_one({"_id": uid})
    _uid2, cid2 = await account(db, "9898000002")
    entry2 = await service.delete("customers", str(cid2), actor)
    await db.invoices.insert_one({"customer_id": str(cid2), "amount": 100})
    with pytest.raises(ValidationError):
        await service.permanent_delete(entry2.require_id(), actor)
    assert (
        await db.customers.find_one({"_id": cid2})
        and await db.invoices.count_documents({}) == 1
    )


async def test_daily_same_rejected_record_and_scope_history(
    client, mock_db, owner_headers, follow_payload
):
    from test_daily_operations import BASE, create

    row = await create(client, owner_headers, "follow-ups", follow_payload)
    original = await mock_db.daily_follow_ups.find_one({"_id": ObjectId(row["id"])})
    body = {
        **follow_payload,
        "status": "REJECTED",
        "due_date": None,
        "rejection_reason": "Bank declined: CIBIL",
        "remarks": "Second comment",
        "version": row["version"],
    }
    result = await client.patch(
        f"{BASE}/follow-ups/{row['id']}", headers=owner_headers, json=body
    )
    assert result.status_code == 200, result.text
    updated = result.json()["data"]
    rejected = (
        await client.get(BASE + "/follow-ups?workflow=rejected", headers=owner_headers)
    ).json()["data"]
    normal = (await client.get(BASE + "/follow-ups", headers=owner_headers)).json()[
        "data"
    ]
    assert [r["id"] for r in rejected["items"]] == [row["id"]]
    assert row["id"] not in [r["id"] for r in normal["items"]]
    assert (
        updated["assigned_to"] == original["assigned_to"]
        and len(updated["history"]) == len(original["history"]) + 1
    )
    assert await mock_db.daily_follow_ups.count_documents({}) == 1
    invalid = await client.patch(
        f"{BASE}/follow-ups/{row['id']}",
        headers=owner_headers,
        json={**body, "version": updated["version"], "rejection_reason": ""},
    )
    assert invalid.status_code == 422
    back = await client.patch(
        f"{BASE}/follow-ups/{row['id']}",
        headers=owner_headers,
        json={**follow_payload, "version": updated["version"]},
    )
    assert back.status_code == 200, back.text
    assert any(
        e.get("before", {}).get("rejection_reason") == "Bank declined: CIBIL"
        for e in back.json()["data"]["history"]
        if e.get("before")
    )


import test_auto_assignment_final_rebuild as real
import test_daily_operations as daily_fixtures

follow_payload = daily_fixtures.follow_payload
partner_replica_db = real.partner_replica_db
pin_mongo = real.pin_mongo
registration = real.registration
onboarding = real.onboarding
intake_context = real.intake_context


async def test_real_rejected_and_disbursement_requirements(intake_context, mock_redis):
    from app.features.daily_operations.bank_options import BankOptions
    from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
    from app.features.daily_operations.service import DailyOperationsService

    client, db, actor, _, headers, _, _ = intake_context
    _, pool, _, document = await real.named_pool(intake_context, mock_redis)
    app = await document(0)
    service = DailyOperationsService(db)
    option = await BankOptions(service).change(actor, name="Synthetic Bank")
    work = await open_linked(
        service, OpenLinkedRequest(entity="application", record_id=app["id"]), actor
    )
    body = {
        "date": "2026-12-12",
        "remarks_date": "2026-12-12",
        "customer_name": work["customer_name"],
        "customer_number": work["customer_number"],
        "loan_type": work["loan_type"],
        "banks": [{"option_id": option["id"], "name": option["name"]}],
        "status": "REJECTED",
        "due_date": None,
        "remarks": "First <comment> & history",
        "rejection_reason": "CIBIL below bank threshold",
        "assigned_to": work["assigned_to"],
        "version": work["version"],
    }
    path = f"/api/v1/daily-operations/follow-ups/{work['id']}"
    denied = await client.patch(
        path, headers=headers, json={**body, "rejection_reason": ""}
    )
    assert denied.status_code == 422
    saved = await client.patch(path, headers=headers, json=body)
    assert saved.status_code == 200, saved.text
    rejected = saved.json()["data"]
    normal = (
        await client.get("/api/v1/daily-operations/follow-ups", headers=headers)
    ).json()["data"]
    listing = (
        await client.get(
            "/api/v1/daily-operations/follow-ups?workflow=rejected", headers=headers
        )
    ).json()["data"]
    assert normal["total"] == 0 and [r["id"] for r in listing["items"]] == [work["id"]]
    complete = {
        **body,
        "version": rejected["version"],
        "status": "DISBURSE",
        "rejection_reason": "",
        "approved_bank_name": option["name"],
        "approved_amount": 10000,
        "disbursed_amount": 9000,
        "disbursed_at": "2026-12-12",
        "topup_enabled": False,
        "topup_period": "no",
        "remarks": "Second comment",
    }
    for field in [
        "approved_bank_name",
        "approved_amount",
        "disbursed_amount",
        "disbursed_at",
        "topup_enabled",
    ]:
        invalid = dict(complete)
        invalid.pop(field)
        response = await client.patch(path, headers=headers, json=invalid)
        assert response.status_code == 422, (field, response.text)
    for field, value in [
        ("approved_amount", -1),
        ("disbursed_amount", 0),
        ("disbursed_at", "2026-13-40"),
        ("approved_bank_name", "Unknown Bank"),
        ("topup_period", "invalid"),
    ]:
        assert (
            await client.patch(path, headers=headers, json={**complete, field: value})
        ).status_code == 422
    success = await client.patch(path, headers=headers, json=complete)
    assert success.status_code == 200, success.text
    stored = await db.daily_follow_ups.find_one({"_id": ObjectId(work["id"])})
    assert stored["assigned_to"] == pool[0] and stored["application_id"] == app["id"]
    assert await db.daily_follow_ups.count_documents({}) == 1
    assert (await db.applications.find_one({"_id": ObjectId(app["id"])}))[
        "status"
    ] == "draft"
    assert any(
        e.get("before", {}).get("rejection_reason") == "CIBIL below bank threshold"
        for e in stored["history"]
        if e.get("before")
    )


async def test_real_shared_employee_transfer_back_and_documents(
    intake_context, mock_redis, monkeypatch
):
    from uuid import uuid4

    from app.features.auth.role_context import effective_user
    from app.features.customer.models import ApplicationDocument
    from app.features.customer.service import CustomerService
    from app.features.daily_operations.bank_options import BankOptions
    from app.features.daily_operations.service import DailyOperationsService
    from app.features.employee_transfers.schemas import Create, Record, Save
    from app.features.employee_transfers.service import Transfers

    _client, db, owner, employees, _, _, _ = intake_context
    _, pool, _, document = await real.named_pool(intake_context, mock_redis, 3)
    app = await document(0)
    a = employees[0][1]
    await db.users.update_one(
        {"_id": ObjectId(a.require_id())},
        {"$set": {"role": "customer", "employee_access": {"enabled": True}}},
    )
    users = [
        await effective_user(
            db,
            User.model_validate(
                await db.users.find_one({"_id": ObjectId(user.require_id())})
            ),
            "employee",
        )
        for _, user in employees[:3]
    ]
    option = await BankOptions(DailyOperationsService(db)).change(
        owner, name="Transfer Test Bank"
    )
    doc = ApplicationDocument(
        application_id=app["id"],
        document_type_id=str(ObjectId()),
        file_name="synthetic.pdf",
        s3_key="dummy/transfer-proof.pdf",
        content_type="application/pdf",
    )
    did = (
        await db.application_documents.insert_one(doc.model_dump(exclude={"id"}))
    ).inserted_id
    original = await db.application_documents.find_one({"_id": did})
    service = Transfers(db)
    ids = []
    workspace_id = None
    grants = await db.role_permissions.find({}).to_list(None)
    for index, (sender, recipient) in enumerate([(0, 1), (1, 0), (0, 1), (1, 2)]):
        target = await service.destination(pool[recipient])
        assert str(target["_id"]) == pool[recipient]
        row = await db.applications.find_one({"_id": ObjectId(app["id"])})
        result = await service.create(
            Create(
                records=[
                    Record(
                        entity="application",
                        record_id=app["id"],
                        version=row["version"],
                    )
                ],
                destination_employee_id=pool[recipient],
                reason=f"Synthetic handover {index + 1}",
                request_key=uuid4(),
                confirmed=True,
            ),
            users[sender],
        )
        tid = result["transfer_ids"][0]
        ids.append(tid)
        work = await service.work(tid, users[recipient])
        if workspace_id:
            assert work["id"] == workspace_id
        payload = Save(
            request_key=uuid4(),
            version=work["version"],
            date="2026-12-12",
            remarks_date="2026-12-12",
            status="FOLLOW UP PENDING",
            due_date="2026-12-13",
            next_action="Continue original application",
            customer_name=work["customer_name"],
            customer_number=work["customer_number"],
            loan_type=work["loan_type"],
            banks=[{"option_id": option["id"], "name": option["name"]}],
            remarks=f"Comment {index + 1}",
        )
        accepted = await service.save(tid, payload, users[recipient])
        workspace_id = accepted["id"]
        customer_service = CustomerService(db, mock_redis)
        canonical = await customer_service.get_application_for_staff(
            app["id"], users[recipient]
        )
        assert canonical.require_id() == app["id"]
        docs = await customer_service.list_documents_for_staff(
            app["id"], users[recipient]
        )
        assert [d.require_id() for d in docs] == [str(did)]
        assert (
            await customer_service._get_document_for_staff(
                app["id"], str(did), users[recipient]
            )
        ).s3_key == "dummy/transfer-proof.pdf"
    assert await db.employee_work_transfers.count_documents({}) == 4
    chain = await db.employee_work_transfers.find({}).sort("sequence", 1).to_list(None)
    assert [(r["sender_id"], r["recipient_id"]) for r in chain] == [
        (pool[a], pool[b]) for a, b in [(0, 1), (1, 0), (0, 1), (1, 2)]
    ]
    assert await db.daily_follow_ups.count_documents({}) == 1
    stored = await db.daily_follow_ups.find_one({"_id": ObjectId(workspace_id)})
    assert stored["assigned_to"] == pool[2] and stored["application_id"] == app["id"]
    comments = [
        e["after"]["remarks"]
        for e in stored["history"]
        if e.get("after", {}).get("remarks")
        and e["after"].get("remarks") != (e.get("before") or {}).get("remarks")
    ]
    assert comments == ["Comment 1", "Comment 2", "Comment 3", "Comment 4"]
    assert await db.application_documents.find_one({"_id": did}) == original
    assert await db.role_permissions.find({}).to_list(None) == grants


async def test_retention_worker_failure_retry_and_employee_cleanup(
    partner_replica_db, storage, monkeypatch
):
    import app.features.bin.permanent as module
    from test_bin_cleanup import _binned_lead

    db = partner_replica_db
    lid = await _binned_lead(db, code="SYNTH-EXPIRED-01", deleted_days_ago=31)
    young = await _binned_lead(db, code="SYNTH-YOUNG-02", deleted_days_ago=2)

    async def fail(*args, **kwargs):
        raise OSError("synthetic audit outage")

    with monkeypatch.context() as patch:
        patch.setattr(module, "write_audit_log", fail)
        result = await BinService(db).purge_expired(utc_now())
        assert result["failed"] == 1 and result["purged"] == 0
    assert await db.leads.find_one({"_id": ObjectId(lid)})
    assert await db.lead_notes.count_documents({"lead_id": lid}) == 1
    result = await BinService(db).purge_expired(utc_now())
    assert result["purged"] == 1
    assert await db.leads.find_one({"_id": ObjectId(young)})
    assert (await BinService(db).purge_expired(utc_now()))["purged"] == 0
    user = User(mobile="9898000008", role="employee")
    uid = (await db.users.insert_one(user.model_dump(exclude={"id"}))).inserted_id
    eid = (
        await db.employees.insert_one(
            {
                "user_id": str(uid),
                "first_name": "Dummy",
                "last_name": "Employee",
                "display_name": "Dummy Employee",
                "employee_code": "EMP-SYNTH",
                "status": "active",
                "is_deleted": False,
                "version": 1,
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
        )
    ).inserted_id
    await db.employee_roles.insert_one(
        {"employee_id": str(eid), "role_id": str(ObjectId())}
    )
    entry = await BinService(db).delete("employees", str(eid), owner())
    await BinService(db).permanent_delete(entry.require_id(), owner())
    assert await db.employee_roles.count_documents({"employee_id": str(eid)}) == 0
    assert await db.users.find_one({"_id": uid}) is None


async def test_permanent_delete_owner_and_explicit_confirmation(
    client, mock_db, owner_headers, employee_headers
):
    from test_bin import _create_lead, _lead_master_data

    master = await _lead_master_data(mock_db)
    lead = await _create_lead(client, owner_headers, master)
    entry = (
        await client.delete("/api/v1/bin/leads/" + lead["id"], headers=owner_headers)
    ).json()["data"]
    path = "/api/v1/bin/" + entry["id"] + "/permanent-delete"
    assert (
        await client.post(path, headers=employee_headers, json={"confirm": True})
    ).status_code == 403
    for body in [{}, {"confirm": False}, {"confirm": 1}]:
        assert (
            await client.post(path, headers=owner_headers, json=body)
        ).status_code == 422
    assert await mock_db.leads.find_one({"_id": ObjectId(lead["id"])})


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_SIX_FEATURE_BROWSER") != "1",
    reason="Opt-in isolated six-feature actual Chrome journey",
)
async def test_six_feature_actual_browser(
    intake_context, mock_redis, monkeypatch, storage
):
    import asyncio
    import json
    import os
    from pathlib import Path
    from uuid import uuid4

    import uvicorn
    from app.features.auth.service import AuthService, RequestContext
    from app.features.daily_operations.bank_options import BankOptions
    from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
    from app.features.daily_operations.schemas import FollowUpInput
    from app.features.daily_operations.service import DailyOperationsService
    from app.features.employee_transfers.schemas import Create, Record, Save
    from app.features.employee_transfers.service import Transfers
    from app.security.password import hash_password

    client, db, actor, employees, _, payload, _ = intake_context
    _, pool, _, document = await real.named_pool(intake_context, mock_redis)
    await db.loan_products.update_one(
        {"_id": ObjectId(payload["product_id"])}, {"$set": {"name": "Six Feature Loan"}}
    )
    app = await document(0)
    app2 = await document(1)
    for employee, user in employees[:2]:
        await db.users.update_one(
            {"_id": ObjectId(user.require_id())},
            {
                "$set": {
                    "password_hash": hash_password("InitialPass1!"),
                    "must_change_password": False,
                }
            },
        )
    a = employees[0][1]
    b = employees[1][1]
    await db.users.update_one(
        {"_id": ObjectId(a.require_id())},
        {
            "$set": {
                "role": "customer",
                "employee_access": {
                    "enabled": True,
                    "password_hash": hash_password("InitialPass1!"),
                    "must_change_password": False,
                },
            }
        },
    )
    from app.features.auth.role_context import effective_user

    a = await effective_user(
        db,
        User.model_validate(await db.users.find_one({"_id": ObjectId(a.require_id())})),
        "employee",
    )
    bank = await BankOptions(DailyOperationsService(db)).change(
        actor, name="Synthetic Browser Bank"
    )
    transfer = Transfers(db)
    source = await db.applications.find_one({"_id": ObjectId(app["id"])})
    tid = (
        await transfer.create(
            Create(
                records=[
                    Record(
                        entity="application",
                        record_id=app["id"],
                        version=source["version"],
                    )
                ],
                destination_employee_id=pool[1],
                request_key=uuid4(),
                confirmed=True,
            ),
            a,
        )
    )["transfer_ids"][0]
    work = await transfer.work(tid, b)
    accepted = await transfer.save(
        tid,
        Save(
            request_key=uuid4(),
            version=work["version"],
            date="2026-12-12",
            remarks_date="2026-12-12",
            customer_name=work["customer_name"],
            customer_number=work["customer_number"],
            loan_type=work["loan_type"],
            banks=[{"option_id": bank["id"], "name": bank["name"]}],
            status="FOLLOW UP PENDING",
            next_action="Review original",
            due_date="2026-12-13",
            remarks="Oldest comment",
        ),
        b,
    )
    work_id = accepted["id"]
    work2 = await open_linked(
        DailyOperationsService(db),
        OpenLinkedRequest(entity="application", record_id=app2["id"]),
        actor,
    )
    data = FollowUpInput(
        date="2026-12-12",
        remarks_date="2026-12-12",
        customer_name=work2["customer_name"],
        customer_number=work2["customer_number"],
        loan_type=work2["loan_type"],
        banks=[{"option_id": bank["id"], "name": bank["name"]}],
        assigned_to=pool[1],
        employee_name="Lucky Kumar",
        status="FOLLOW UP PENDING",
        due_date="2026-12-13",
        next_action="Call",
        remarks="Financial validation record",
    )
    await DailyOperationsService(db).save(
        "follow-ups", data, actor, work2["id"], work2["version"]
    )
    uid, cid = await account(db, "9898333333")
    await BinService(db).delete("customers", str(cid), actor)
    customer_user = User.model_validate(
        await db.users.find_one({"_id": ObjectId(source["user_id"])})
    )
    portal = await AuthService(db, mock_redis).issue_session(
        user=customer_user,
        ctx=RequestContext(ip_address="127.0.0.1", user_agent="synthetic-browser"),
        login_method="password",
    )
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=18791,
            log_level="error",
            lifespan="off",
            timeout_graceful_shutdown=5,
        )
    )
    task = asyncio.create_task(server.serve())
    process = None
    permissions = await db.role_permissions.find({}).to_list(None)
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        root = Path(__file__).resolve().parents[2]
        seed = {
            "ownerMobile": actor.mobile,
            "recipientMobile": b.mobile,
            "applicationId": app["id"],
            "applicationCode": source["application_code"],
            "customerName": work["customer_name"],
            "workId": work_id,
            "disburseId": work2["id"],
            "binCustomerId": str(cid),
            "productId": payload["product_id"],
            "bankName": bank["name"],
            "portalRefresh": portal.refresh_token,
        }
        seed["credentialProfile"] = str(
            root
            / "frontend/node_modules/.cache"
            / ("six-credential-profile-" + uuid4().hex)
        )
        setup = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/six-crm-improvements-ui-check.mjs"),
            cwd=root,
            env={
                **os.environ,
                "AFS_SIX_FEATURE_SEED": json.dumps(seed),
                "AFS_SIX_PROFILE_INIT": "1",
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        setup_output, _ = await setup.communicate()
        assert setup.returncode == 0, setup_output.decode(errors="replace")
        seed_dummy_chrome_credential(
            Path(seed["credentialProfile"]) / "Default" / "Login Data"
        )
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/six-crm-improvements-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_SIX_FEATURE_SEED": json.dumps(seed)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await asyncio.wait_for(process.communicate(), 300)
        print(out.decode(errors="replace"), flush=True)
        assert process.returncode == 0, out.decode(errors="replace")
        final = await db.daily_follow_ups.find_one({"_id": ObjectId(work_id)})
        assert (
            final["status"] == "REJECTED"
            and final["assigned_to"] == pool[1]
            and final["application_id"] == app["id"]
        )
        assert (
            await db.customers.find_one({"_id": cid}) is None
            and await db.users.find_one({"_id": uid}) is None
        )
        assert await db.role_permissions.find({}).to_list(None) == permissions
        assert (
            await db.applications.count_documents({}) == 2
            and await db.daily_follow_ups.count_documents({}) == 2
        )
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await asyncio.wait_for(task, 15)


def seed_dummy_chrome_credential(path):
    """Only a new fixture-owned Chrome profile; no real browser credentials read."""
    import ctypes
    import sqlite3
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

    password = ctypes.create_string_buffer(b"Synthetic-Password-For-Autofill-Only")
    source = Blob(
        len(password.value), ctypes.cast(password, ctypes.POINTER(ctypes.c_ubyte))
    )
    encrypted = Blob()
    assert ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(source), None, None, None, None, 4, ctypes.byref(encrypted)
    )
    try:
        ciphertext = ctypes.string_at(encrypted.data, encrypted.size)
    finally:
        ctypes.windll.kernel32.LocalFree(encrypted.data)
    assert path.is_file()
    with sqlite3.connect(path) as connection:
        columns = connection.execute("pragma table_info(logins)").fetchall()
        assert columns
        data = {
            row[1]: (
                0
                if "INT" in row[2].upper()
                else b""
                if "BLOB" in row[2].upper()
                else ""
            )
            for row in columns
            if row[3] and row[4] is None and row[1] != "id"
        }
        known = {
            "origin_url": "http://127.0.0.1:18792/login",
            "action_url": "http://127.0.0.1:18792/login",
            "username_element": "mobile",
            "username_value": "SYNTHETIC_SAVED_LOGIN",
            "password_element": "password",
            "password_value": ciphertext,
            "signon_realm": "http://127.0.0.1:18792/",
            "scheme": 0,
            "blacklisted_by_user": 0,
            "times_used": 1,
        }
        names = {row[1] for row in columns}
        data.update({key: value for key, value in known.items() if key in names})
        keys = list(data)
        connection.execute(
            "insert into logins ("
            + ",".join('"' + key + '"' for key in keys)
            + ") values ("
            + ",".join("?" for _ in keys)
            + ")",
            [data[key] for key in keys],
        )
        assert (
            connection.execute(
                "select count(*) from logins where username_value=?",
                ("SYNTHETIC_SAVED_LOGIN",),
            ).fetchone()[0]
            == 1
        )


async def test_retention_hold_does_not_block_independent_expired_record(
    partner_replica_db, storage
):
    from test_bin_cleanup import _binned_lead

    db = partner_replica_db
    held = await _binned_lead(db, code="SYNTH-HELD-001", deleted_days_ago=31)
    good = await _binned_lead(db, code="SYNTH-GOOD-002", deleted_days_ago=31)
    await db.leads.update_one(
        {"_id": ObjectId(held)}, {"$set": {"retention_hold": True}}
    )
    result = await BinService(db).purge_expired(utc_now())
    assert result["failed"] == 1 and result["purged"] == 1
    assert await db.leads.find_one({"_id": ObjectId(held)})
    assert await db.lead_notes.count_documents({"lead_id": held}) == 1
    assert await db.leads.find_one({"_id": ObjectId(good)}) is None
    assert await db.lead_notes.count_documents({"lead_id": good}) == 0


async def test_insurance_files_and_financial_retention_are_not_orphaned(
    partner_replica_db, storage
):
    db = partner_replica_db
    service = BinService(db)
    actor = owner()
    iid = (
        await db.application_workflows.insert_one(
            {
                "case_type": "insurance",
                "case_code": "INS-SYNTH",
                "current_status": "rejected",
                "is_deleted": False,
                "version": 1,
                "created_at": utc_now(),
                "updated_at": utc_now(),
            }
        )
    ).inserted_id
    did = (
        await db.insurance_case_additional_documents.insert_one(
            {
                "insurance_case_id": str(iid),
                "s3_key": "dummy/insurance-history.pdf",
                "is_current": False,
            }
        )
    ).inserted_id
    work_id = (
        await db.daily_follow_ups.insert_one(
            {
                "case_id": str(iid),
                "status": "FOLLOW UP PENDING",
                "remarks": "Preserved case comment",
                "history": [{"after": {"remarks": "Preserved case comment"}}],
                "version": 1,
            }
        )
    ).inserted_id
    entry = await service.delete("insurance_cases", str(iid), actor)
    payment = (
        await db.insurance_payment_transactions.insert_one(
            {"insurance_case_id": str(iid), "amount": 100}
        )
    ).inserted_id
    with pytest.raises(ValidationError):
        await service.permanent_delete(entry.require_id(), actor)
    assert await db.application_workflows.find_one(
        {"_id": iid}
    ) and await db.insurance_case_additional_documents.find_one({"_id": did})
    assert storage == []
    # Remove only this synthetic ledger row to exercise the independent nonfinancial graph.
    await db.insurance_payment_transactions.delete_one({"_id": payment})
    await service.permanent_delete(entry.require_id(), actor)
    assert await db.insurance_case_additional_documents.count_documents({}) == 0
    work = await db.daily_follow_ups.find_one({"_id": work_id})
    assert "case_id" not in work and work["remarks"] == "Preserved case comment"
    assert work["history"] == [{"after": {"remarks": "Preserved case comment"}}]
    assert [request["Key"] for request in storage] == ["dummy/insurance-history.pdf"]


async def test_embedded_recruitment_file_and_signature_cleanup(
    partner_replica_db, storage
):
    db = partner_replica_db
    oid = (
        await db.recruitment_leads.insert_one(
            {
                "full_name": "Dummy Candidate",
                "recruitment_code": "RCT-SYNTH",
                "stage": "fresh",
                "is_deleted": False,
                "version": 1,
                "created_at": utc_now(),
                "updated_at": utc_now(),
                "documents": {
                    "pan": {"s3_key": "dummy/candidate-pan.pdf"},
                    "signature": {"method": "upload", "value": "dummy/signature.png"},
                },
            }
        )
    ).inserted_id
    service = BinService(db)
    entry = await service.delete("recruitment_leads", str(oid), owner())
    await service.permanent_delete(entry.require_id(), owner())
    assert await db.recruitment_leads.find_one({"_id": oid}) is None
    assert {request["Key"] for request in storage} == {
        "dummy/candidate-pan.pdf",
        "dummy/signature.png",
    }


async def test_purged_mobile_recreates_through_existing_registration_and_submission(
    registration, storage
):
    import test_customer_pin_registration as pin_flow
    from test_new_customer_registration_flow import ready

    client, db, _sent = registration
    old_uid, old_customer = await account(db, pin_flow.DETAILS["mobile"])
    service = BinService(db)
    entry = await service.delete("customers", str(old_customer), owner())
    await service.permanent_delete(entry.require_id(), owner())
    assert await db.users.find_one({"_id": old_uid}) is None
    context = await real.onboarding.__wrapped__(registration)
    application = await ready(context)
    response = await client.post(
        f"/api/v1/applications/{application['id']}/submit", headers=context[2], json={}
    )
    assert response.status_code == 200, response.text
    saved = response.json()["data"]
    customer = await db.customers.find_one({"_id": ObjectId(saved["customer_id"])})
    assert customer["mobile"] == pin_flow.DETAILS["mobile"]
    assert customer["_id"] != old_customer and customer["user_id"] != str(old_uid)
    assert await db.customers.count_documents({}) == 1
    assert await db.users.count_documents({"mobile": pin_flow.DETAILS["mobile"]}) == 1
    assert await db.audit_logs.count_documents({"event_type": "bin_record_purged"}) == 1
