"""Integrated employee intake, explicit submission, movement and draft transfer."""

import asyncio
from uuid import uuid4

import pytest
import test_new_customer_registration_flow as registered
from app.features.customer.service import CustomerService
from app.features.daily_operations.service import ensure_daily_operations_indexes
from app.features.leads.document_collection import CollectionFilters, grouped
from app.security.password import hash_password
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorCollection
from test_independent_assignment_rotation import setup

partner_replica_db = registered.partner_replica_db
pin_mongo = registered.pin_mongo
registration = registered.registration
onboarding = registered.onboarding


@pytest.fixture
async def intake_context(onboarding):
    client, db, customer_headers, product = onboarding
    _, owner, employees, pool = await setup(db)
    await ensure_daily_operations_indexes(db)
    await db.users.update_one(
        {"_id": ObjectId(owner.require_id())},
        {"$set": {"password_hash": hash_password("InitialPass1!")}},
    )
    login = await client.post(
        "/api/v1/auth/login", json={"mobile": owner.mobile, "password": "InitialPass1!"}
    )
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    payload = {
        "mobile": "9812345678",
        "product_id": product["product_id"],
        "request_key": str(uuid4()),
        "employee_id": pool[0],
        "form_data": {"loan_amount": 50000},
        "profile": {"full_name": "Employee Customer", "pan_number": "ABCDE1234F"},
    }
    return client, db, owner, employees, headers, payload, customer_headers


async def create(context, **changes):
    client, _, _, _, headers, payload, _ = context
    response = await client.post(
        "/api/v1/staff-customer-intake", headers=headers, json=payload | changes
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def test_intake_exact_schema_retry_encryption_authorization(intake_context):
    client, db, owner, _employees, headers, payload, customer_headers = intake_context
    app = await create(intake_context)
    assert app["status"] == "draft" and app["assigned_to"] == payload["employee_id"]
    assert app["submission_source"] == "staff_assisted"
    assert app["form_data"]["loan_amount"] == 50000
    again = await create(intake_context)
    assert again["id"] == app["id"]
    assert await db.applications.count_documents({}) == 1
    customer = await db.customers.find_one({"_id": ObjectId(app["customer_id"])})
    stored = await db.applications.find_one({"_id": ObjectId(app["id"])})
    assert customer["user_id"] == stored["user_id"]
    assert customer["pan_number_encrypted"] != "ABCDE1234F"
    user = await db.users.find_one({"_id": ObjectId(stored["user_id"])})
    assert user["mobile"] == payload["mobile"] and not user["is_mobile_verified"]
    assert (
        await client.post(
            "/api/v1/staff-customer-intake", headers=customer_headers, json=payload
        )
    ).status_code == 403
    invalid = await client.post(
        "/api/v1/staff-customer-intake",
        headers=headers,
        json=payload
        | {
            "mobile": "9812345679",
            "request_key": str(uuid4()),
            "form_data": {"loan_amount": "invalid"},
        },
    )
    assert invalid.status_code == 422, invalid.text
    assert await db.users.count_documents({"mobile": "9812345679"}) == 0
    assert (await grouped(db, owner, CollectionFilters(), 1, 200, None)).data[
        "total"
    ] == 2  # includes the existing PIN registration
    assert (
        await db.auto_assignment_rotation.count_documents({"sequence": {"$gt": 0}}) == 0
    )


@pytest.mark.parametrize("submitted", [False, True])
async def test_move_preserves_status_and_original_details_idempotently(
    intake_context, submitted
):
    client, db, owner, _, headers, payload, _ = intake_context
    app = await create(intake_context)
    path = f"/api/v1/applications/{app['id']}/staff-submit"
    if submitted:
        for _ in range(2):
            response = await client.post(path, headers=headers)
            assert response.status_code == 200, response.text
            assert response.json()["data"]["status"] == "submitted"
        assert (
            await db.audit_logs.count_documents(
                {"event_type": "application_submitted", "user_id": owner.require_id()}
            )
            == 1
        )
    before = await db.applications.find_one({"_id": ObjectId(app["id"])})
    body = {"entity": "application", "record_id": app["id"]}
    responses = await asyncio.gather(
        *[
            client.post(
                "/api/v1/daily-operations/move-to-daily-update",
                headers=headers,
                json=body,
            )
            for _ in range(4)
        ]
    )
    assert any(r.status_code == 200 for r in responses), [r.text for r in responses]
    assert all(r.status_code in {200, 409} for r in responses)
    retry = await client.post(
        "/api/v1/daily-operations/move-to-daily-update", headers=headers, json=body
    )
    assert retry.status_code == 200, retry.text
    row = retry.json()["data"]
    assert (
        row["application_id"] == app["id"] and row["customer_id"] == app["customer_id"]
    )
    assert row["customer_number"] == payload["mobile"]
    assert sum(h["source"] == "document_collection_moved" for h in row["history"]) == 1
    assert await db.daily_follow_ups.count_documents({"application_id": app["id"]}) == 1
    after = await db.applications.find_one({"_id": ObjectId(app["id"])})
    assert {key: value for key, value in after.items() if key != "version"} == {
        key: value for key, value in before.items() if key != "version"
    }
    assert after["version"] == before["version"] + 1
    listing = (await grouped(db, owner, CollectionFilters(), 1, 200, None)).data
    assert all(
        item.get("primary", {}).get("id") != app["id"]
        for item in listing["items"]
        if item.get("primary")
    )
    detail = await client.get(f"/api/v1/applications/{app['id']}", headers=headers)
    assert (
        detail.status_code == 200
        and detail.json()["data"]["form_data"] == app["form_data"]
    )


async def test_incomplete_draft_move_no_profile_and_failed_move_remains_visible(
    intake_context, mock_redis, monkeypatch
):
    client, db, owner, _, headers, payload, customer_headers = intake_context
    started = await client.post(
        "/api/v1/applications",
        headers=customer_headers,
        json={
            "product_category": "loan",
            "product_id": payload["product_id"],
            "request_key": str(uuid4()),
        },
    )
    assert started.status_code == 200, started.text
    app = started.json()["data"]
    assert app["customer_id"] is None
    denied = await client.post(
        f"/api/v1/applications/{app['id']}/staff-submit", headers=headers
    )
    assert denied.status_code == 422, denied.text
    original = AsyncIOMotorCollection.insert_one

    async def fail(self, *args, **kwargs):
        if (
            self.name == "audit_logs"
            and args
            and args[0].get("event_type") == "daily_follow_up_linked"
        ):
            raise RuntimeError("injected move failure")
        return await original(self, *args, **kwargs)

    from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
    from app.features.daily_operations.service import DailyOperationsService

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(RuntimeError, match="injected move failure"):
            await open_linked(
                DailyOperationsService(db),
                OpenLinkedRequest(entity="application", record_id=app["id"]),
                owner,
                move=True,
            )
    assert await db.daily_follow_ups.count_documents({}) == 0
    assert (await grouped(db, owner, CollectionFilters(), 1, 200, None)).data[
        "total"
    ] == 1
    assert await db.customers.count_documents({}) == 0
    response = await client.post(
        "/api/v1/daily-operations/move-to-daily-update",
        headers=headers,
        json={"entity": "application", "record_id": app["id"]},
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"]["customer_number"] == "9000000088"
    assert await db.customers.count_documents({}) == 0
    assert (
        await CustomerService(db, mock_redis)._applications.find_by_id(app["id"])
    ).status == "draft"


async def test_employee_intake_scope_and_profile_pending_transfer(
    intake_context, mock_redis
):
    from app.core.exceptions import ForbiddenError
    from app.features.employee_transfers.indexes import install
    from app.features.employee_transfers.schemas import Record
    from app.features.employee_transfers.service import Transfers
    from test_employee_transfers import request

    client, db, _owner, employees, _headers, payload, customer_headers = intake_context
    await install(db)
    employee, actor = employees[0]
    login = await client.post(
        "/api/v1/auth/login", json={"mobile": actor.mobile, "password": "InitialPass1!"}
    )
    own_headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    created = await client.post(
        "/api/v1/staff-customer-intake", headers=own_headers, json=payload
    )
    assert created.status_code == 200, created.text
    app = created.json()["data"]
    bad = await client.post(
        "/api/v1/staff-customer-intake",
        headers=own_headers,
        json=payload
        | {"employee_id": employees[1][0].require_id(), "request_key": str(uuid4())},
    )
    assert bad.status_code == 403
    started = await client.post(
        "/api/v1/applications",
        headers=customer_headers,
        json={
            "product_category": "loan",
            "product_id": payload["product_id"],
            "request_key": str(uuid4()),
        },
    )
    draft = started.json()["data"]
    await db.applications.update_one(
        {"_id": ObjectId(draft["id"])}, {"$set": {"assigned_to": employee.require_id()}}
    )
    before = await db.applications.find_one({"_id": ObjectId(draft["id"])})
    rotations = await db.auto_assignment_rotation.find({}).to_list(None)
    service = Transfers(db)
    refs = [
        Record(
            entity="application",
            record_id=value["id"],
            version=(await db.applications.find_one({"_id": ObjectId(value["id"])}))[
                "version"
            ],
        )
        for value in [app, draft]
    ]
    eligible = await service.eligibility(refs, actor)
    assert all(row["eligible"] for row in eligible), eligible
    transfer = request(refs, employees[1][0].require_id())
    result = await service.create(transfer, actor)
    assert await service.create(transfer, actor) == result
    for ref in refs:
        row = await db.applications.find_one({"_id": ObjectId(ref.record_id)})
        assert (
            row["status"] == "draft"
            and row["assigned_to"] == employees[1][0].require_id()
        )
        with pytest.raises(ForbiddenError, match="assigned"):
            await CustomerService(db, mock_redis).get_application_for_staff(
                ref.record_id, actor
            )
        assert (
            await CustomerService(db, mock_redis).get_application_for_staff(
                ref.record_id, employees[1][1]
            )
        ).require_id() == ref.record_id
    after = await db.applications.find_one({"_id": ObjectId(draft["id"])})
    for key in ["user_id", "customer_id", "form_data", "status", "application_code"]:
        assert after.get(key) == before.get(key)
    assert await db.daily_follow_ups.count_documents({}) == 0
    assert await db.auto_assignment_rotation.find({}).to_list(None) == rotations


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_INTAKE_BROWSER_CHECK") != "1",
    reason="Opt-in isolated browser",
)
async def test_employee_intake_move_browser(intake_context, monkeypatch):
    import json
    import os
    from pathlib import Path

    import uvicorn
    from app.features.customer import service as customer_module
    from app.features.customer.models import RequiredDocumentDefinition
    from app.features.system_settings.models import DocumentType
    from fastapi import Request, Response
    from test_customer import _seed_product_and_form

    client, db, owner, employees, _headers, payload, _customer_headers = intake_context
    from app.features.employee_transfers.indexes import install

    await install(db)
    from app.features.daily_operations.bank_options import BankOptions
    from app.features.daily_operations.service import DailyOperationsService

    await BankOptions(DailyOperationsService(db)).change(owner, name="Local Test Bank")
    second = await _seed_product_and_form(db, product_name="Business Loan")
    await db.application_form_definitions.update_one(
        {"product_id": second["product_id"]}, {"$set": {"required_documents": []}}
    )
    dtype = DocumentType(name="Browser identity proof")
    dtype_id = str(
        (
            await db.document_types.insert_one(dtype.model_dump(exclude={"id"}))
        ).inserted_id
    )
    await db.application_form_definitions.update_one(
        {"product_id": payload["product_id"]},
        {
            "$set": {
                "required_documents": [
                    RequiredDocumentDefinition(
                        document_type_id=dtype_id, required=True
                    ).model_dump()
                ]
            }
        },
    )
    # Loopback storage double: real upload bytes, metadata checks and retrieval,
    # with no cloud credentials or external object-store calls.
    objects = {}
    app = client._transport.app

    @app.put("/test-storage/{key:path}")
    async def put_object(key: str, request: Request):
        objects[key] = await request.body()
        return Response(status_code=200)

    @app.get("/test-storage/{key:path}")
    async def get_object(key: str):
        return Response(objects[key], media_type="application/pdf")

    def upload(key, **kwargs):
        return "http://127.0.0.1:18792/test-storage/" + key

    monkeypatch.setattr(customer_module, "generate_presigned_upload_url", upload)
    monkeypatch.setattr(customer_module, "generate_presigned_download_url", upload)
    monkeypatch.setattr(
        customer_module,
        "get_object_size",
        lambda key: len(objects[key]) if key in objects else None,
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app, host="127.0.0.1", port=18791, log_level="error", lifespan="off"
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
            str(root / "scripts/document-collection-intake-move-ui-check.mjs"),
            cwd=root,
            env={
                **os.environ,
                "AFS_INTAKE_SEED": json.dumps(
                    {
                        "ownerMobile": owner.mobile,
                        "employeeMobile": employees[0][1].mobile,
                        "employeeId": employees[0][0].require_id(),
                        "destinationId": employees[1][0].require_id(),
                        "businessProductId": second["product_id"],
                    }
                ),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 360)
        print(output.decode(errors="replace"))
        assert process.returncode == 0, output.decode(errors="replace")
        assert len(objects) == 3
        moved = await db.daily_follow_ups.find(
            {"history.source": "document_collection_moved"}
        ).to_list(None)
        assert len(moved) == 6
        assert await db.daily_follow_ups.count_documents({}) == 6
        statuses = []
        for row in moved:
            original = await db.applications.find_one(
                {"_id": ObjectId(row["application_id"])}
            )
            statuses.append(original["status"])
            assert original["form_data"]["loan_amount"] == 50000
            assert original["customer_id"] == row["customer_id"]
        assert sorted(statuses) == ["draft"] * 3 + ["submitted"] * 3
        assert await db.application_documents.count_documents({}) == 3
        for document in await db.application_documents.find({}).to_list(None):
            assert document["s3_key"] in objects
            assert objects[document["s3_key"]].startswith(b"%PDF-1.4")
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task


async def test_intake_concurrent_retry_and_transaction_rollback(
    intake_context, mock_redis, monkeypatch
):
    from app.features.customer.staff_intake import IntakeRequest
    from app.features.customer.staff_intake import create as create_intake

    client, db, owner, _employees, headers, payload, _customer_headers = intake_context
    results = await asyncio.gather(
        *[
            client.post("/api/v1/staff-customer-intake", headers=headers, json=payload)
            for _ in range(3)
        ]
    )
    assert all(result.status_code in {200, 409} for result in results), [
        result.text for result in results
    ]
    app = await create(intake_context)
    assert await db.applications.count_documents({}) == 1
    assert await db.customers.count_documents({}) == 1
    assert (
        await db.audit_logs.count_documents({"event_type": "application_started"}) == 1
    )
    before = {
        name: await db[name].count_documents({})
        for name in ["users", "customers", "applications", "audit_logs"]
    }
    original = AsyncIOMotorCollection.insert_one

    async def fail(self, *args, **kwargs):
        if self.name == "applications":
            raise RuntimeError("injected creation interruption")
        return await original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(RuntimeError, match="injected creation interruption"):
            await create_intake(
                CustomerService(db, mock_redis),
                IntakeRequest(
                    **(payload | {"mobile": "9812345699", "request_key": str(uuid4())})
                ),
                owner,
            )
    assert {name: await db[name].count_documents({}) for name in before} == before
    assert (await db.applications.find_one({"_id": ObjectId(app["id"])}))[
        "status"
    ] == "draft"


async def test_move_detects_concurrent_ownership_change(intake_context, monkeypatch):
    from app.core.exceptions import ConflictError
    from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
    from app.features.daily_operations.service import DailyOperationsService

    _client, db, owner, employees, _headers, _payload, _customer_headers = (
        intake_context
    )
    app = await create(intake_context)
    original = AsyncIOMotorCollection.update_one
    switched = False

    async def change_owner(self, *args, **kwargs):
        nonlocal switched
        if (
            self.name == "applications"
            and kwargs.get("session")
            and args[1] == {"$inc": {"version": 1}}
            and not switched
        ):
            switched = True
            await original(
                self,
                {"_id": ObjectId(app["id"])},
                {
                    "$set": {"assigned_to": employees[1][0].require_id()},
                    "$inc": {"version": 1},
                },
            )
        return await original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "update_one", change_owner)
        with pytest.raises(ConflictError, match="ownership or details changed"):
            await open_linked(
                DailyOperationsService(db),
                OpenLinkedRequest(entity="application", record_id=app["id"]),
                owner,
                move=True,
            )
    assert switched
    assert await db.daily_follow_ups.count_documents({}) == 0
    current = await db.applications.find_one({"_id": ObjectId(app["id"])})
    assert (
        current["status"] == "draft"
        and current["assigned_to"] == employees[1][0].require_id()
    )
    assert (await grouped(db, owner, CollectionFilters(), 1, 200, None)).data[
        "total"
    ] == 2
