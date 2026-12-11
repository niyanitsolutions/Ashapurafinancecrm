"""Real intake and persisted assignment ownership; isolated disposable replica set."""

import asyncio
import os
from uuid import uuid4

import pytest
import test_document_collection_intake_move as integrated
from app.features.auth.models import User
from app.features.customer.schemas import (
    CompleteProfileRequest,
    StartApplicationRequest,
)
from app.features.customer.service import CustomerService
from app.features.leads.auto_assignment import AssignmentSettings, AutoAssignment
from app.features.leads.models import Lead
from bson import ObjectId

partner_replica_db = integrated.partner_replica_db
pin_mongo = integrated.pin_mongo
registration = integrated.registration
onboarding = integrated.onboarding
intake_context = integrated.intake_context


async def two_pool(context):
    _, db, owner, employees, _, _, _ = context
    service = AutoAssignment(db)
    await service.save(
        AssignmentSettings(
            enabled=True,
            employee_ids=[e.require_id() for e, _ in employees[:2]],
            version=(await service.settings())["version"],
        ),
        owner,
    )
    return service, [e.require_id() for e, _ in employees[:2]]


async def test_legacy_phone_only_history_cannot_override_selected_pool(
    intake_context, mock_redis
):
    _, db, _owner, _, _, payload, _ = intake_context
    rotation, pool = await two_pool(intake_context)
    service = CustomerService(db, mock_redis)
    originals, rows = [], []
    for index in range(7):
        user = User(
            mobile=f"9813000{index:03d}", role="customer", is_mobile_verified=True
        )
        user.id = await service._users.insert(user)
        await service._create_customer_from_profile(
            CompleteProfileRequest(full_name=f"Legacy {index}"),
            user,
            converted_from_lead_id=None,
        )
        historical = Lead(
            lead_code=f"UNRELATED-{index}",
            full_name="Unrelated historical contact",
            mobile=user.mobile,
            source_id=str(ObjectId()),
            product_category="loan",
            product_id=payload["product_id"],
            assigned_to=pool[0],
            assignment_origin="manual",
        )
        oid = (
            await db.leads.insert_one(historical.model_dump(exclude={"id"}))
        ).inserted_id
        originals.append(await db.leads.find_one({"_id": oid}))
        app = await service.start_application(
            StartApplicationRequest(
                product_category="loan",
                product_id=payload["product_id"],
                request_key=str(uuid4()),
            ),
            user,
        )
        rows.append(await db.applications.find_one({"_id": ObjectId(app.require_id())}))
    assert [row["assigned_to"] for row in rows] == (pool * 4)[:7]
    assert [row.get("assignment_sequence") for row in rows] == list(range(-1, -8, -1))
    assert (await rotation.settings())["sequence"] == 0
    for original in originals:
        assert await db.leads.find_one({"_id": original["_id"]}) == original


async def test_staff_omitted_assignee_uses_pool(intake_context):
    client, db, _, _, headers, payload, _ = intake_context
    rotation, pool = await two_pool(intake_context)
    body = {**payload, "employee_id": None}
    response = await client.post(
        "/api/v1/staff-customer-intake", headers=headers, json=body
    )
    assert response.status_code == 200, response.text
    row = await db.applications.find_one(
        {"_id": ObjectId(response.json()["data"]["id"])}
    )
    assert row["assigned_to"] == pool[0]
    assert row.get("assignment_origin") == "automatic"
    assert row.get("assignment_sequence") == -1
    assert (await rotation.settings())["sequence"] == 0


async def api_intake(context, redis, count=2):
    from app.features.employee.models import Employee
    from app.security.password import hash_password
    from test_leads import _lead_master_data, _lead_payload

    client, db, owner, employees, headers, payload, _ = context
    if count == 7:
        user = User(mobile="9800700007", role="employee")
        user.id = str(
            (await db.users.insert_one(user.model_dump(exclude={"id"}))).inserted_id
        )
        template = employees[0][0]
        employee = Employee(
            **(
                template.model_dump(exclude={"id"})
                | {
                    "user_id": user.require_id(),
                    "mobile": user.mobile,
                    "email": "rotation7@example.com",
                    "employee_code": "ROTATION-7",
                    "display_name": "Emp 7",
                }
            )
        )
        employee.id = str(
            (
                await db.employees.insert_one(employee.model_dump(exclude={"id"}))
            ).inserted_id
        )
        role = await db.employee_roles.find_one({"employee_id": template.require_id()})
        role.pop("_id")
        role["employee_id"] = employee.require_id()
        await db.employee_roles.insert_one(role)
        employees.append((employee, user))
    pool = [employee.require_id() for employee, _ in employees[:count]]
    rotation = AutoAssignment(db)
    await rotation.save(
        AssignmentSettings(
            enabled=True,
            employee_ids=pool,
            version=(await rotation.settings())["version"],
        ),
        owner,
    )
    master = await _lead_master_data(db)
    master["loan_product_id"] = payload["product_id"]
    customer_service = CustomerService(db, redis)
    password = hash_password("CustomerPass1!")
    requests = {}

    async def fresh(index):
        body = _lead_payload(
            master, mobile=f"9814000{index:03d}", full_name=f"Rotation Fresh {index}"
        )
        result = await client.post("/api/v1/leads", headers=headers, json=body)
        assert result.status_code == 200, result.text
        return result.json()["data"]

    async def document(index):
        if index not in requests:
            user = User(
                mobile=f"9815000{index:03d}",
                role="customer",
                is_mobile_verified=True,
                password_hash=password,
            )
            user.id = await customer_service._users.insert(user)
            await customer_service._create_customer_from_profile(
                CompleteProfileRequest(full_name=f"Rotation Applicant {index}"),
                user,
                converted_from_lead_id=None,
            )
            from app.features.auth.service import AuthService, RequestContext

            # Trusted dummy fixtures use the normal session issuer so workload tests
            # do not exhaust the independent password-login IP limiter.
            login = await AuthService(db, redis).issue_session(
                user=user,
                ctx=RequestContext(
                    ip_address="127.0.0.1", user_agent="rotation-fixture"
                ),
                login_method="password",
            )
            requests[index] = (
                {"Authorization": "Bearer " + login.access_token},
                {
                    "product_category": "loan",
                    "product_id": payload["product_id"],
                    "request_key": str(uuid4()),
                },
            )
        auth, body = requests[index]
        result = await client.post("/api/v1/applications", headers=auth, json=body)
        assert result.status_code == 200, result.text
        return result.json()["data"]

    return rotation, pool, fresh, document


async def verify_records(context, pool, fresh_count, document_count):
    client, db, _, _, headers, _, _ = context
    snapshots = {}
    for collection, number, sign in [
        ("leads", fresh_count, 1),
        ("applications", document_count, -1),
    ]:
        rows = (
            await db[collection]
            .find({"assignment_origin": "automatic"})
            .sort("assignment_sequence", sign)
            .to_list(None)
        )
        assert len(rows) == number
        assert [row["assignment_sequence"] for row in rows] == [
            sign * i for i in range(1, number + 1)
        ]
        assert [row["assigned_to"] for row in rows] == [
            pool[i % len(pool)] for i in range(number)
        ]
        assert len({str(row["_id"]) for row in rows}) == number
        for row in rows:
            assert row["assigned_at"] and row["assigned_by"]
            assert (
                await db.audit_logs.count_documents(
                    {
                        "event_type": "crm_auto_assigned",
                        "metadata.record_id": str(row["_id"]),
                        "metadata.employee_id": row["assigned_to"],
                    }
                )
                == 1
            )
        snapshots[collection] = rows
    states = await db.auto_assignment_rotation.find({}).to_list(None)
    for stream, number in [
        ("fresh_leads", fresh_count),
        ("document_collection", document_count),
    ]:
        state = next(state for state in states if state["_id"] == stream)
        assert (
            state["sequence"] == number
            and state["next_employee_id"] == pool[number % len(pool)]
        )
        assert "pending" not in state
    fresh_response = await client.get(
        "/api/v1/leads?assigned_to=__unassigned__&stage=fresh&page_size=100",
        headers=headers,
    )
    assert fresh_response.status_code == 200, fresh_response.text
    fresh_by_id = {row["id"]: row for row in fresh_response.json()["data"]}
    groups = await client.get(
        "/api/v1/leads/document-collection/grouped?page_size=200", headers=headers
    )
    assert groups.status_code == 200, groups.text
    application_by_id = {
        row["primary"]["id"]: row["primary"]
        for row in groups.json()["data"]["items"]
        if row.get("primary")
    }
    for row in snapshots["leads"]:
        actual = fresh_by_id[str(row["_id"])]
        assert actual["assigned_to"] == row["assigned_to"]
        assert (
            actual["assigned_to_name"]
            == (await db.employees.find_one({"_id": ObjectId(row["assigned_to"])}))[
                "display_name"
            ]
        )
    for row in snapshots["applications"]:
        detail = await client.get(f"/api/v1/applications/{row['_id']}", headers=headers)
        assert detail.status_code == 200, detail.text
        assert detail.json()["data"]["assigned_to"] == row["assigned_to"]
        assert (
            application_by_id[str(row["_id"])]["assigned_to_name"]
            == detail.json()["data"]["assigned_to_name"]
        )
    # Reading the tabs/settings must never assign or advance a cursor.
    assert await db.auto_assignment_rotation.find({}).to_list(None) == states
    letters = {eid: chr(65 + i) for i, eid in enumerate(pool)}
    print(
        "POOL",
        list(letters.values()),
        "FRESH",
        [letters[r["assigned_to"]] for r in snapshots["leads"]],
        "DOCUMENT",
        [letters[r["assigned_to"]] for r in snapshots["applications"]],
    )
    return snapshots


@pytest.mark.parametrize(
    "fresh_count,document_count,size,interleaved",
    [(7, 7, 2, False), (4, 3, 2, True), (8, 9, 2, False), (7, 7, 7, True)],
)
async def test_exact_api_workloads_and_independent_cursors(
    intake_context, mock_redis, fresh_count, document_count, size, interleaved
):
    rotation, pool, fresh, document = await api_intake(intake_context, mock_redis, size)
    if interleaved:
        order = (
            [
                ("fresh", 0),
                ("fresh", 1),
                ("document", 0),
                ("fresh", 2),
                ("document", 1),
                ("document", 2),
                ("fresh", 3),
            ]
            if size == 2
            else [(kind, index) for index in range(7) for kind in ["fresh", "document"]]
        )
        for kind, index in order:
            await (fresh(index) if kind == "fresh" else document(index))
    else:
        for index in range(fresh_count):
            await fresh(index)
        for index in range(document_count):
            await document(index)
    await verify_records(intake_context, pool, fresh_count, document_count)
    db = intake_context[1]
    before = await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
    assert (await fresh(fresh_count))["assigned_to"] == pool[fresh_count % size]
    assert (
        await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
        == before
    )
    before = await db.auto_assignment_rotation.find_one({"_id": "fresh_leads"})
    assert (await document(document_count))["assigned_to"] == pool[
        document_count % size
    ]
    assert await db.auto_assignment_rotation.find_one({"_id": "fresh_leads"}) == before
    assert (await rotation.settings())["employee_ids"] == pool


async def test_concurrent_real_creation_both_streams_and_idempotent_retry(
    intake_context, mock_redis
):
    rotation, pool, fresh, document = await api_intake(intake_context, mock_redis)
    created = await asyncio.gather(
        *[call(index) for index in range(7) for call in [fresh, document]]
    )
    assert len({row["id"] for row in created}) == 14
    await verify_records(intake_context, pool, 7, 7)
    before = await rotation.settings()
    repeated = await asyncio.gather(*[document(0) for _ in range(7)])
    assert len({row["id"] for row in repeated}) == 1
    assert await rotation.settings() == before
    db = intake_context[1]
    historical = await db.applications.find({}).to_list(None)
    await rotation.recover()
    assert await db.applications.find({}).to_list(None) == historical
    assert await rotation.settings() == before


async def test_staff_auto_manual_disabled_and_receipt_visibility(
    intake_context, mock_redis
):
    from app.features.customer.staff_intake import IntakeRequest, create
    from app.features.leads.schemas import CreateLeadRequest
    from app.features.leads.service import LeadService
    from test_leads import _lead_master_data, _lead_payload

    client, db, owner, employees, headers, payload, _ = intake_context
    rotation, pool = await two_pool(intake_context)
    creator = employees[2][1]
    login = await client.post(
        "/api/v1/auth/login",
        json={"mobile": creator.mobile, "password": "InitialPass1!"},
    )
    employee_headers = {
        "Authorization": "Bearer " + login.json()["data"]["access_token"]
    }
    body = {**payload, "employee_id": None}
    first = await client.post(
        "/api/v1/staff-customer-intake", headers=employee_headers, json=body
    )
    assert first.status_code == 200, first.text
    receipt = first.json()["data"]
    assert receipt["can_view"] is False and receipt["assigned_to"] == pool[0]
    assert "form_data" not in receipt and "customer_id" not in receipt
    assert (
        await client.get(
            f"/api/v1/applications/{receipt['id']}", headers=employee_headers
        )
    ).status_code == 403
    again = await client.post(
        "/api/v1/staff-customer-intake", headers=employee_headers, json=body
    )
    assert again.status_code == 200 and again.json()["data"] == receipt
    before = await rotation.settings()
    explicit = await client.post(
        "/api/v1/staff-customer-intake",
        headers=employee_headers,
        json={
            **body,
            "mobile": "9812345680",
            "request_key": str(uuid4()),
            "assign_to_self": True,
        },
    )
    assert explicit.status_code == 200, explicit.text
    assert explicit.json()["data"]["assigned_to"] == employees[2][0].require_id()
    assert await rotation.settings() == before
    await rotation.save(
        AssignmentSettings(enabled=False, employee_ids=pool, version=before["version"]),
        owner,
    )
    paused = await rotation.settings()
    auto = await client.post(
        "/api/v1/staff-customer-intake",
        headers=headers,
        json={**body, "mobile": "9812345681", "request_key": str(uuid4())},
    )
    assert auto.status_code == 200, auto.text
    assert auto.json()["data"]["assigned_to"] is None
    master = await _lead_master_data(db)
    lead = await LeadService(db).create_lead(
        CreateLeadRequest(**_lead_payload(master, mobile="9812345682")), owner
    )
    assert lead.assigned_to is None
    assert await rotation.settings() == paused
    # An actual explicit owner remains manual even with automatic assignment paused.
    manual = await create(
        CustomerService(db, mock_redis),
        IntakeRequest(
            **{
                **payload,
                "mobile": "9812345683",
                "employee_id": pool[1],
                "request_key": str(uuid4()),
            }
        ),
        owner,
    )
    assert (
        manual.assigned_to == pool[1]
        and (
            await db.applications.find_one({"_id": ObjectId(manual.require_id())})
        ).get("assignment_sequence")
        is None
    )
    assert await rotation.settings() == paused
    original = await db.applications.find_one({"_id": ObjectId(receipt["id"])})
    await rotation.recover()
    assert await db.applications.find_one({"_id": original["_id"]}) == original
    assert (await rotation.settings())["document_collection_sequence"] == 1


async def test_seven_concurrent_staff_intakes_keep_transport_keys(intake_context):
    client, db, _owner, _employees, headers, payload, _ = intake_context
    rotation, pool = await two_pool(intake_context)

    async def create(index):
        body = {
            **payload,
            "mobile": f"9816000{index:03d}",
            "employee_id": None,
            "request_key": str(uuid4()),
        }
        for _ in range(12):
            response = await client.post(
                "/api/v1/staff-customer-intake", headers=headers, json=body
            )
            if response.status_code != 409:
                break
            await asyncio.sleep(0.01)
        assert response.status_code == 200, response.text
        repeated = await client.post(
            "/api/v1/staff-customer-intake", headers=headers, json=body
        )
        assert (
            repeated.status_code == 200
            and repeated.json()["data"]["id"] == response.json()["data"]["id"]
        )
        return response.json()["data"]["id"]

    ids = await asyncio.gather(*[create(i) for i in range(7)])
    assert len(set(ids)) == 7
    rows = await db.applications.find({}).sort("assignment_sequence", -1).to_list(None)
    assert [row["assigned_to"] for row in rows] == (pool * 4)[:7]
    assert [row["assignment_sequence"] for row in rows] == list(range(-1, -8, -1))
    assert (await rotation.settings())["sequence"] == 0
    assert (await rotation.settings())["document_collection_sequence"] == 7


async def test_exact_linkage_retains_manual_owner_without_mobile_join(
    intake_context, mock_redis
):
    _, db, _owner, employees, _, payload, _ = intake_context
    rotation, _pool = await two_pool(intake_context)
    service = CustomerService(db, mock_redis)
    user = User(mobile="9817111111", role="customer", is_mobile_verified=True)
    user.id = await service._users.insert(user)
    customer = await service._create_customer_from_profile(
        CompleteProfileRequest(full_name="Exact linked customer"),
        user,
        converted_from_lead_id=None,
    )
    lead = Lead(
        lead_code="EXACT-MANUAL",
        full_name="Exact linked customer",
        mobile="9817222222",
        source_id=str(ObjectId()),
        product_category="loan",
        product_id=payload["product_id"],
        user_id=user.require_id(),
        customer_id=customer.require_id(),
        assigned_to=employees[2][0].require_id(),
        assignment_origin="manual",
    )
    oid = (await db.leads.insert_one(lead.model_dump(exclude={"id"}))).inserted_id
    original = await db.leads.find_one({"_id": oid})
    before = await rotation.settings()
    app = await service.start_application(
        StartApplicationRequest(
            product_category="loan", product_id=payload["product_id"]
        ),
        user,
    )
    assert (
        app.assigned_to == employees[2][0].require_id()
        and (await db.applications.find_one({"_id": ObjectId(app.require_id())})).get(
            "assignment_sequence"
        )
        is None
    )
    assert await rotation.settings() == before
    assert await db.leads.find_one({"_id": oid}) == original


@pytest.mark.skipif(
    os.environ.get("AFS_ROTATION_FIX_BROWSER") != "1",
    reason="Opt-in isolated local API/browser rotation check",
)
async def test_real_rotation_browser(intake_context, mock_redis):
    import json
    from pathlib import Path

    import uvicorn

    rotation, pool, fresh, document = await api_intake(intake_context, mock_redis)
    for index in range(7):
        await fresh(index)
        await document(index)
    snapshots = await verify_records(intake_context, pool, 7, 7)
    client, db, owner, employees, _headers, _payload, _ = intake_context
    historical = Lead(
        lead_code="BROWSER-REVIEW", full_name="Historical review only", mobile="9899100000",
        source_id=str(ObjectId()), product_category="loan", product_id=_payload["product_id"],
        auto_assignment_eligible=True, assignment_pending=False,
    )
    historical_id = (await db.leads.insert_one(historical.model_dump(exclude={"id"}))).inserted_id
    historical_before = await db.leads.find_one({"_id": historical_id})
    await db.loan_products.update_one(
        {"_id": ObjectId(_payload["product_id"])},
        {"$set": {"name": "Rotation Personal Loan"}},
    )

    def display(row):
        return {
            "id": str(row["_id"]),
            "name": row.get("full_name"),
            "employee": next(
                e.display_name
                for e, _ in employees
                if e.require_id() == row["assigned_to"]
            ),
        }

    seed = {
        "ownerMobile": owner.mobile,
        "pool": pool,
        "poolNames": [next(e.display_name for e, _ in employees if e.require_id() == eid) for eid in pool],
        "reviewId": str(historical_id),
        "fresh": [display(row) for row in snapshots["leads"]],
        "documents": [
            dict(display(row), name=f"Rotation Applicant {index}")
            for index, row in enumerate(snapshots["applications"])
        ],
    }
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
            str(root / "scripts/auto-assignment-rotation-fix-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_ROTATION_FIX_SEED": json.dumps(seed)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 300)
        print(output.decode(errors="replace"))
        assert process.returncode == 0, output.decode(errors="replace")
        for collection, rows in snapshots.items():
            for before in rows:
                assert await db[collection].find_one({"_id": before["_id"]}) == before
        assert (await rotation.settings())["sequence"] == 7
        assert (await rotation.settings())["document_collection_sequence"] == 10
        added = (
            await db.applications.find({"submission_source": "staff_assisted", "assignment_origin": "automatic"})
            .sort("assignment_sequence", -1)
            .to_list(None)
        )
        assert [row["assignment_sequence"] for row in added] == [-8, -9, -10]
        assert [row["assigned_to"] for row in added] == [pool[1], pool[0], pool[1]]
        assert await db.leads.find_one({"_id": historical_id}) == historical_before
        manual = await db.applications.find({"submission_source": "staff_assisted", "assignment_origin": {"$ne": "automatic"}}).to_list(None)
        assert len(manual) == 3
        assert all(row["assigned_to"] == pool[0] and row.get("assignment_sequence") is None for row in manual)
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task


async def test_inactive_selected_employee_and_no_eligible_pool(
    intake_context, mock_redis
):
    _client, db, _owner, employees, _headers, _payload, _ = intake_context
    rotation, pool, fresh, document = await api_intake(intake_context, mock_redis, 3)
    await db.users.update_one(
        {"_id": ObjectId(employees[1][1].require_id())},
        {"$set": {"status": "inactive"}},
    )
    assigned_fresh = [(await fresh(index))["assigned_to"] for index in range(7)]
    assigned_docs = [(await document(index))["assigned_to"] for index in range(7)]
    assert assigned_fresh == assigned_docs == ([pool[0], pool[2]] * 4)[:7]
    for eid in [pool[0], pool[2]]:
        await db.employees.update_one(
            {"_id": ObjectId(eid)}, {"$set": {"status": "inactive"}}
        )
    before = await rotation.settings()
    assert (await fresh(7))["assigned_to"] is None
    assert (await document(7))["assigned_to"] is None
    assert await rotation.settings() == before


async def test_post_commit_assignment_failure_retries_same_record_and_turn(
    intake_context, monkeypatch
):
    from motor.motor_asyncio import AsyncIOMotorCollection
    from pymongo.errors import AutoReconnect

    client, db, _owner, _employees, headers, payload, _ = intake_context
    rotation, pool = await two_pool(intake_context)
    body = {**payload, "employee_id": None}
    original = AsyncIOMotorCollection.update_one

    async def fail(self, query, update, *args, **kwargs):
        if self.name == "applications" and update.get("$set", {}).get(
            "assignment_rotation_operation"
        ):
            raise AutoReconnect("Injected assignment persistence failure")
        return await original(self, query, update, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "update_one", fail)
        response = await client.post(
            "/api/v1/staff-customer-intake", headers=headers, json=body
        )
    assert response.status_code == 200, response.text
    app = response.json()["data"]
    original_id = app["id"]
    assert app["assigned_to"] is None
    assert (await rotation.settings())["document_collection_sequence"] == 0
    pending = await db.applications.find_one({"_id": ObjectId(original_id)})
    assert (
        pending["assignment_pending"]
        and pending["assignment_error"] == "assignment_unavailable"
    )
    repeated = await client.post(
        "/api/v1/staff-customer-intake", headers=headers, json=body
    )
    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["data"]["id"] == original_id
    row = await db.applications.find_one({"_id": ObjectId(original_id)})
    assert row["assigned_to"] == pool[0] and row["assignment_sequence"] == -1
    assert (
        await db.applications.count_documents({})
        == await db.customers.count_documents({})
        == 1
    )
    assert (await rotation.settings())["sequence"] == 0
    assert (await rotation.settings())["document_collection_sequence"] == 1


async def test_disabled_creation_receipts_stay_unassigned_after_reenable(
    intake_context,
):
    client, db, owner, _employees, headers, payload, customer_headers = intake_context
    rotation, pool = await two_pool(intake_context)
    await rotation.save(
        AssignmentSettings(
            enabled=False,
            employee_ids=pool,
            version=(await rotation.settings())["version"],
        ),
        owner,
    )
    body = {**payload, "employee_id": None}
    staff = await client.post(
        "/api/v1/staff-customer-intake", headers=headers, json=body
    )
    assert staff.status_code == 200, staff.text
    application_request = {
        "product_category": "loan",
        "product_id": payload["product_id"],
        "request_key": str(uuid4()),
    }
    direct = await client.post(
        "/api/v1/applications", headers=customer_headers, json=application_request
    )
    assert direct.status_code == 200, direct.text
    originals = await db.applications.find({}).sort("_id", 1).to_list(None)
    assert all(
        row["assigned_to"] is None and not row["assignment_pending"]
        for row in originals
    )
    await rotation.save(
        AssignmentSettings(
            enabled=True,
            employee_ids=pool,
            version=(await rotation.settings())["version"],
        ),
        owner,
    )
    for path, auth, request in [
        ("/api/v1/staff-customer-intake", headers, body),
        ("/api/v1/applications", customer_headers, application_request),
    ]:
        result = await client.post(path, headers=auth, json=request)
        assert (
            result.status_code == 200 and result.json()["data"]["assigned_to"] is None
        )
    await rotation.recover()
    assert await db.applications.find({}).sort("_id", 1).to_list(None) == originals
    assert (
        (await rotation.settings())["sequence"]
        == (await rotation.settings())["document_collection_sequence"]
        == 0
    )


async def test_staff_new_profile_does_not_link_or_inherit_phone_only_history(
    intake_context,
):
    client, db, _owner, _employees, headers, payload, _ = intake_context
    rotation, pool = await two_pool(intake_context)
    originals = []
    for index in range(2):
        mobile = f"981900000{index}"
        lead = Lead(
            lead_code=f"STAFF-UNRELATED-{index}",
            full_name="Unrelated lead",
            mobile=mobile,
            source_id=str(ObjectId()),
            product_category="loan",
            product_id=payload["product_id"],
            assigned_to=pool[0],
            assignment_origin="manual",
        )
        oid = (await db.leads.insert_one(lead.model_dump(exclude={"id"}))).inserted_id
        originals.append(await db.leads.find_one({"_id": oid}))
        response = await client.post(
            "/api/v1/staff-customer-intake",
            headers=headers,
            json={
                **payload,
                "mobile": mobile,
                "employee_id": None,
                "request_key": str(uuid4()),
            },
        )
        assert response.status_code == 200, response.text
        row = await db.applications.find_one(
            {"_id": ObjectId(response.json()["data"]["id"])}
        )
        assert row["assigned_to"] == pool[index] and row["assignment_sequence"] == -(
            index + 1
        )
    for original in originals:
        assert await db.leads.find_one({"_id": original["_id"]}) == original
    assert (await rotation.settings())["document_collection_sequence"] == 2


@pytest.mark.parametrize(
    "collection,row",
    [
        ("applications", {"product_category": "insurance"}),
        ("leads", {"product_category": "insurance", "stage": "document_collection"}),
    ],
)
def test_document_destination_uses_document_cursor_for_every_product(collection, row):
    from app.features.leads.assignment_rotation import stream_for

    assert stream_for(collection, row) == "document_collection"


async def test_product_eligibility_retained_but_destination_cursor_is_independent(
    intake_context, mock_redis
):
    from app.features.access_control.models import Permission, RolePermission
    from test_customer import _seed_product_and_form

    client, db, owner, _employees, headers, _payload, _ = intake_context
    rotation, pool, fresh, document = await api_intake(intake_context, mock_redis)
    product = await _seed_product_and_form(
        db, category="insurance", product_name="Dummy Insurance"
    )
    service = CustomerService(db, mock_redis)
    user = await service._users.find_by_mobile("9000000088")
    customer = await service._create_customer_from_profile(
        CompleteProfileRequest(full_name="Insurance applicant"),
        user,
        converted_from_lead_id=None,
    )
    # Only the second selected dummy employee has this module's existing view grant.
    permission = Permission(
        module="insurance_management", resource="applications", actions=["view"]
    )
    permission_id = str(
        (
            await db.permissions.insert_one(permission.model_dump(exclude={"id"}))
        ).inserted_id
    )
    role = await db.employee_roles.find_one({"employee_id": pool[1]})
    await db.role_permissions.insert_one(
        RolePermission(
            role_id=role["role_id"],
            permission_id=permission_id,
            granted_actions=["view"],
        ).model_dump(exclude={"id"})
    )
    app = await service.create_application_for_customer(
        customer_id=customer.require_id(),
        product_category="insurance",
        product_id=product["product_id"],
        actor=owner,
    )
    row = await db.applications.find_one({"_id": ObjectId(app.require_id())})
    assert row["assigned_to"] == pool[1] and row["assignment_sequence"] == -1
    assert (await rotation.settings())["sequence"] == 0
    listing = await client.get(
        "/api/v1/leads/document-collection/grouped?page_size=200", headers=headers
    )
    assert listing.status_code == 200, listing.text
    assert any(
        item.get("primary", {}).get("id") == app.require_id()
        for item in listing.json()["data"]["items"]
        if item.get("primary")
    )
    assert (await fresh(0))["assigned_to"] == pool[0]
    assert (await document(0))["assigned_to"] == pool[0]
    state = await rotation.settings()
    assert state["sequence"] == 1 and state["document_collection_sequence"] == 2
