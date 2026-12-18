"""Transfer integrity tests; replica tests own their disposable local database."""

import asyncio
from uuid import uuid4

import pytest
import test_partner_account_creation_mongo as replica
from app.core.exceptions import AppError, ConflictError, ValidationError
from app.features.auth.models import User
from app.features.customer.models import Application
from app.features.daily_operations.service import ensure_daily_operations_indexes
from app.features.employee_transfers import service as module
from app.features.employee_transfers import views
from app.features.employee_transfers.indexes import install
from app.features.employee_transfers.schemas import Create, Record, Save
from app.features.employee_transfers.service import Transfers
from app.features.leads.models import Lead
from bson import ObjectId

partner_replica_db = replica.partner_replica_db


@pytest.fixture
async def mock_db(partner_replica_db):
    """Transfer joins and transactions must run on real isolated MongoDB."""
    return partner_replica_db


async def seed(db):
    await install(db)
    await ensure_daily_operations_indexes(db)
    people = []
    for index in range(4):
        actor = User(
            id=str(ObjectId()),
            mobile=f"981000000{index}",
            role="employee",
            status="active",
        )
        await db.users.insert_one(
            {**actor.model_dump(by_alias=True), "_id": ObjectId(actor.require_id())}
        )
        employee = {
            "_id": ObjectId(),
            "user_id": actor.require_id(),
            "display_name": f"Employee {index}",
            "employee_code": f"E{index}",
            "status": "active",
            "is_deleted": False,
        }
        employee.update(
            first_name="Employee",
            last_name=str(index),
            mobile=actor.mobile,
            email=f"e{index}@test.invalid",
            department_id=str(ObjectId()),
            designation_id=str(ObjectId()),
            branch_id=str(ObjectId()),
            joining_date="2026-01-01",
            employment_type="full_time",
        )
        await db.employees.insert_one(employee)
        people.append((actor, str(employee["_id"])))
    refs = []
    for index in range(3):
        lead = Lead(
            id=str(ObjectId()),
            lead_code=f"TRANSFER-{index}",
            full_name=f"Prospect {index}",
            mobile=f"982000000{index}",
            source_id=str(ObjectId()),
            product_id=str(ObjectId()),
            product_category="loan",
            assigned_to=people[0][1],
        )
        await db.leads.insert_one(
            {**lead.model_dump(by_alias=True), "_id": ObjectId(lead.require_id())}
        )
        refs.append(Record(entity="lead", record_id=lead.require_id(), version=1))
    return people, refs


def request(refs, destination):
    return Create(
        records=refs,
        destination_employee_id=destination,
        confirmed=True,
        request_key=uuid4(),
    )


def update(ref, version=1):
    return Save(
        request_key=uuid4(),
        version=version,
        date="2026-12-08",
        remarks_date="2026-12-08",
        lead_id=ref.record_id,
        bank="Test Bank",
        customer_name="Prospect 0",
        customer_number="9820000000",
        next_action="Call customer",
        due_date="2026-12-09",
        remarks="Accepted and contacted",
    )


async def test_owner_uses_existing_transfer_validation_and_preserves_sender(mock_db):
    people, refs = await seed(mock_db)
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner", status="active")
    service = Transfers(mock_db)
    eligible = await service.eligibility(refs[:1], owner)
    assert eligible[0]["eligible"] is True
    assert eligible[0]["version"] == 1
    with pytest.raises(ValidationError):
        await service.create(request(refs[:1], people[0][1]), owner)
    with pytest.raises(ValidationError):
        await service.create(request(refs[:1], str(ObjectId())), owner)
    payload = request(refs[:1], people[1][1])
    result = await service.create(payload, owner)
    assert await service.create(payload, owner) == result
    transfer = await mock_db.employee_work_transfers.find_one({"_id": ObjectId(result["transfer_ids"][0])})
    assert transfer["sender_id"] == people[0][1]
    assert transfer["initiated_by"] == owner.require_id()
    assert transfer["recipient_id"] == people[1][1]
    assert await mock_db.leads.count_documents({}) == 3


async def test_bulk_visibility_validation_and_idempotency(mock_db):
    db = mock_db
    people, refs = await seed(db)
    (a, aid), (b, bid), (c, cid), (d, _) = people
    service = Transfers(db)
    for destination in [aid, str(ObjectId())]:
        with pytest.raises(ValidationError):
            await service.create(request(refs[:1], destination), a)
    payload = request(refs[:2], cid)
    result = await service.create(payload, a)
    assert await service.create(payload, a) == result
    assert await db.leads.count_documents({"assigned_to": cid}) == 2
    assert (await views.listing(db, a))["total"] == 2
    assert (await views.listing(db, c, direction="incoming"))["total"] == 2
    assert (await views.listing(db, d))["total"] == 0
    tid = result["transfer_ids"][0]
    for actor in [b, d]:
        for operation in [
            service.transfer,
            service.work,
            lambda t, u: views.history(db, t, u),
        ]:
            with pytest.raises(AppError):
                await operation(tid, actor)
    with pytest.raises(AppError):
        await service.work(tid, a)
    with pytest.raises(ConflictError):
        await service.create(
            request(
                [Record(entity="lead", record_id=refs[0].record_id, version=2)], bid
            ),
            c,
        )
    assert (await views.listing(db, c, daily=True))["items"] == (await views.listing(db, c))["items"]
    assert await db.leads.count_documents({}) == 3


async def test_replica_acceptance_reuse_retransfer_and_privacy(partner_replica_db):
    db = partner_replica_db
    people, refs = await seed(db)
    (a, _), (b, bid), (c, cid), (d, _) = people
    service = Transfers(db)
    tid = (await service.create(request(refs[:1], cid), a))["transfer_ids"][0]
    preview = await service.work(tid, c)
    assert preview["lead_id"] == refs[0].record_id
    assert await db.daily_follow_ups.count_documents({}) == 0
    payload = update(refs[0])
    concurrent = await asyncio.gather(
        service.save(tid, payload, c),
        service.save(tid, payload, c),
        return_exceptions=True,
    )
    assert any(isinstance(result, dict) for result in concurrent), concurrent
    assert all(isinstance(result, (dict, ConflictError)) for result in concurrent), (
        concurrent
    )
    saved = next(result for result in concurrent if isinstance(result, dict))
    assert await service.save(tid, payload, c) == saved
    assert (await views.listing(db, c, daily=True))["total"] == 1
    immutable = await db.employee_work_transfers.find_one({"_id": ObjectId(tid)})
    lead = await db.leads.find_one({"_id": ObjectId(refs[0].record_id)})
    second = (
        await service.create(
            request(
                [
                    Record(
                        entity="lead",
                        record_id=refs[0].record_id,
                        version=lead["version"],
                    )
                ],
                bid,
            ),
            c,
        )
    )["transfer_ids"][0]
    assert (
        await db.employee_work_transfers.find_one({"_id": ObjectId(tid)}) == immutable
    )
    assert len(await views.history(db, second, c)) == 2
    assert len(await views.history(db, second, b)) == 1
    assert len(await views.history(db, tid, a)) == 1
    for actor in [a, c, d]:
        with pytest.raises(AppError):
            await service.work(second, actor)
    workspace = await service.work(second, b)
    assert workspace["id"] == saved["id"]
    await service.save(second, update(refs[0], workspace["version"]), b)
    assert await db.daily_follow_ups.count_documents({}) == 1
    assert (await views.listing(db, c, daily=True))["items"] == (await views.listing(db, c))["items"]
    assert (await views.listing(db, b, daily=True))["items"] == (await views.listing(db, b))["items"]
    assert (
        await db.employee_work_transfer_events.count_documents({"event": "accepted"})
        == 2
    )


async def test_replica_rollback_and_concurrent_ownership(
    partner_replica_db, monkeypatch
):
    db = partner_replica_db
    people, refs = await seed(db)
    (a, aid), (_, bid), (_c, cid), _ = people
    service = Transfers(db)
    original = module.audit

    async def fail(*args, **kwargs):
        raise RuntimeError("Injected audit failure")

    monkeypatch.setattr(module, "audit", fail)
    with pytest.raises(RuntimeError):
        await service.create(request(refs[:2], cid), a)
    assert await db.leads.count_documents({"assigned_to": aid}) == 3
    assert await db.employee_work_transfers.count_documents({}) == 0
    monkeypatch.setattr(module, "audit", original)
    results = await asyncio.gather(
        service.create(request(refs[:2], cid), a),
        service.create(request(refs[:2], bid), a),
        return_exceptions=True,
    )
    assert sum(isinstance(result, dict) for result in results) == 1, results
    winner = next(result for result in results if isinstance(result, dict))
    tid = winner["transfer_ids"][0]
    row = await db.employee_work_transfers.find_one({"_id": ObjectId(tid)})
    recipient = next(actor for actor, eid in people if eid == row["recipient_id"])
    monkeypatch.setattr(module, "audit", fail)
    with pytest.raises(RuntimeError):
        await service.save(tid, update(refs[0]), recipient)
    assert await db.daily_follow_ups.count_documents({}) == 0
    assert (await db.employee_work_transfer_states.find_one({"_id": ObjectId(tid)}))[
        "status"
    ] == "pending"


async def test_application_transfer_mirrors_linked_lead_and_reuses_workspace(
    partner_replica_db,
):
    db = partner_replica_db
    people, refs = await seed(db)
    (a, aid), _, (c, cid), _ = people
    from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
    from app.features.daily_operations.service import DailyOperationsService

    owner = User(id=str(ObjectId()), mobile="9800000099", role="owner", status="active")
    original_workspace = await open_linked(
        DailyOperationsService(db),
        OpenLinkedRequest(entity="lead", record_id=refs[0].record_id),
        owner,
    )
    customer_id, user_id = ObjectId(), str(ObjectId())
    await db.customers.insert_one(
        {
            "_id": customer_id,
            "user_id": user_id,
            "is_deleted": False,
            "full_name": "Prospect 0",
            "mobile": "9820000000",
        }
    )
    app = Application(
        id=str(ObjectId()),
        application_code="APP-TRANSFER",
        user_id=user_id,
        customer_id=str(customer_id),
        lead_id=refs[0].record_id,
        assigned_to=aid,
        product_category="loan",
        product_id=str(ObjectId()),
        form_definition_id=str(ObjectId()),
    )
    await db.applications.insert_one(
        {**app.model_dump(by_alias=True), "_id": ObjectId(app.require_id())}
    )
    service = Transfers(db)
    tid = (await service.create(request(refs[:1], cid), a))["transfer_ids"][0]
    assert (await db.leads.find_one({"_id": ObjectId(refs[0].record_id)}))[
        "assigned_to"
    ] == cid
    assert (await db.applications.find_one({"_id": ObjectId(app.require_id())}))[
        "assigned_to"
    ] == cid
    preview = await service.work(tid, c)
    saved = await service.save(tid, update(refs[0], preview["version"]), c)
    assert saved["id"] == original_workspace["id"]
    assert (
        await db.daily_follow_ups.count_documents({"application_id": app.require_id()})
        == 1
    )
    assert await db.customers.count_documents({}) == 1


async def test_api_uses_authenticated_identity_without_global_grants(client, mock_db):
    from app.features.auth.dependencies import get_current_active_user

    people, refs = await seed(mock_db)
    (a, _), (b, _), (c, cid), _ = people
    app = client._transport.app
    app.dependency_overrides[get_current_active_user] = lambda: a
    base = "/api/v1/leads/employee-transfers"
    response = await client.post(
        base, json=request(refs[:1], cid).model_dump(mode="json")
    )
    assert response.status_code == 200, response.text
    tid = response.json()["data"]["transfer_ids"][0]
    app.dependency_overrides[get_current_active_user] = lambda: b
    assert (await client.get(base)).json()["data"]["total"] == 0
    for suffix in [
        "",
        "/history",
        "/follow-up",
        "/lookups",
        "/options/status",
        "/options/bank",
    ]:
        assert (await client.get(f"{base}/{tid}{suffix}")).status_code == 404
    app.dependency_overrides[get_current_active_user] = lambda: c
    assert (await client.get(f"{base}/{tid}/follow-up")).status_code == 200
    assert (await client.get(f"{base}/{tid}/options/status")).status_code == 200
    assert await mock_db.role_permissions.count_documents({}) == 0
    assert await mock_db.user_permissions.count_documents({}) == 0


async def test_transfer_chain_survives_first_application_created_after_transfer(
    partner_replica_db,
):
    db = partner_replica_db
    people, refs = await seed(db)
    (a, _), (_, bid), (c, cid), _ = people
    service = Transfers(db)
    tid = (await service.create(request(refs[:1], cid), a))["transfer_ids"][0]
    customer_id, user_id = ObjectId(), str(ObjectId())
    await db.customers.insert_one(
        {
            "_id": customer_id,
            "user_id": user_id,
            "is_deleted": False,
            "full_name": "Prospect 0",
            "mobile": "9820000000",
        }
    )
    app = Application(
        id=str(ObjectId()),
        application_code="APP-LATER",
        user_id=user_id,
        customer_id=str(customer_id),
        lead_id=refs[0].record_id,
        assigned_to=cid,
        product_category="loan",
        product_id=str(ObjectId()),
        form_definition_id=str(ObjectId()),
    )
    await db.applications.insert_one(
        {**app.model_dump(by_alias=True), "_id": ObjectId(app.require_id())}
    )
    await service.save(tid, update(refs[0]), c)
    eligible = (await service.eligibility([refs[0]], c))[0]
    second = (
        await service.create(
            request(
                [
                    Record(
                        entity=eligible["entity"],
                        record_id=eligible["record_id"],
                        version=eligible["version"],
                    )
                ],
                bid,
            ),
            c,
        )
    )["transfer_ids"][0]
    history = await views.history(db, second, c)
    assert [row["sequence"] for row in history] == [1, 2]
    assert (await db.employee_work_transfers.find_one({"_id": ObjectId(second)}))[
        "previous_transfer_id"
    ] == tid


async def test_inactive_destination_stale_version_and_invalid_bulk_leave_ownership(
    mock_db,
):
    people, refs = await seed(mock_db)
    (a, aid), (_, bid), (_, cid), _ = people
    service = Transfers(mock_db)
    await mock_db.employees.update_one(
        {"_id": ObjectId(bid)}, {"$set": {"status": "inactive"}}
    )
    with pytest.raises(ValidationError):
        await service.create(request(refs[:1], bid), a)
    for records in [
        [refs[0], Record(entity="lead", record_id=str(ObjectId()), version=1)],
        [Record(entity="lead", record_id=refs[0].record_id, version=20)],
        [refs[0], refs[0]],
    ]:
        with pytest.raises(AppError):
            await service.create(request(records, cid), a)
    assert await mock_db.leads.count_documents({"assigned_to": aid}) == 3
    assert await mock_db.employee_work_transfers.count_documents({}) == 0


@pytest.mark.parametrize(
    "change",
    [
        {"stage": "loan_management"},
        {"product_category": "insurance"},
        {"assignment_event_pending": True},
        {"is_deleted": True},
    ],
)
async def test_ineligible_or_conflicting_sources_are_rejected(mock_db, change):
    people, refs = await seed(mock_db)
    (a, _), _, (_, cid), _ = people
    await mock_db.leads.update_one(
        {"_id": ObjectId(refs[0].record_id)}, {"$set": change}
    )
    with pytest.raises(AppError):
        await Transfers(mock_db).create(request(refs[:1], cid), a)
    assert await mock_db.employee_work_transfers.count_documents({}) == 0


async def test_customer_application_without_lead_transfers_without_cloning_customer(
    mock_db,
):
    db = mock_db
    people, refs = await seed(db)
    (a, aid), _, (c, cid), _ = people
    customer_id, user_id = ObjectId(), str(ObjectId())
    customer = {
        "_id": customer_id,
        "user_id": user_id,
        "is_deleted": False,
        "full_name": "Prospect 0",
        "mobile": "9820000000",
    }
    await db.customers.insert_one(customer)
    app = Application(
        id=str(ObjectId()),
        application_code="APP-INDEPENDENT",
        user_id=user_id,
        customer_id=str(customer_id),
        assigned_to=aid,
        product_category="loan",
        product_id=str(ObjectId()),
        form_definition_id=str(ObjectId()),
    )
    await db.applications.insert_one(
        {**app.model_dump(by_alias=True), "_id": ObjectId(app.require_id())}
    )
    ref = Record(entity="application", record_id=app.require_id(), version=1)
    service = Transfers(db)
    tid = (await service.create(request([ref], cid), a))["transfer_ids"][0]
    preview = await service.work(tid, c)
    assert preview["lead_id"] is None
    payload = update(refs[0]).model_copy(update={"lead_id": None})
    saved = await service.save(tid, payload, c)
    assert (await db.daily_follow_ups.find_one({"_id": ObjectId(saved["id"])}))[
        "application_id"
    ] == app.require_id()
    assert await db.customers.find_one({"_id": customer_id}) == customer
    assert await db.leads.count_documents({"assigned_to": aid}) == 3
