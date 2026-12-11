import json

import pytest

"""Replacement engine acceptance checks, using owned replica-set fixtures."""

import test_auto_assignment_rotation_fix as previous
from app.features.customer.models import Application
from app.features.leads.auto_assignment import AssignmentSettings
from app.features.leads.models import Lead
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorCollection
from test_independent_assignment_rotation import (
    intake,
)
from test_independent_assignment_rotation import (
    standalone_db as standalone_fixture,
)
from test_partner_kyc import private_store as private_store_fixture

standalone_db = standalone_fixture
private_store = private_store_fixture

partner_replica_db = previous.partner_replica_db
pin_mongo = previous.pin_mongo
registration = previous.registration
onboarding = previous.onboarding
intake_context = previous.intake_context


async def test_assignment_opt_out_is_not_overridden_by_linked_history(intake_context):
    _, db, owner, _, _, payload, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    user = await db.users.find_one({"mobile": "9000000088"})
    lead = Lead(
        lead_code="OPT-OUT-LEAD",
        full_name="Existing owner",
        mobile=user["mobile"],
        source_id=str(ObjectId()),
        product_category="loan",
        product_id=payload["product_id"],
        assigned_to=pool[0],
        user_id=str(user["_id"]),
        stage="document_collection",
    )
    lead.id = str(
        (await db.leads.insert_one(lead.model_dump(exclude={"id"}))).inserted_id
    )
    schema = await db.application_form_definitions.find_one(
        {"product_id": payload["product_id"]}
    )
    app = Application(
        application_code="EXPLICIT-OPT-OUT",
        user_id=str(user["_id"]),
        lead_id=lead.require_id(),
        product_category="loan",
        product_id=payload["product_id"],
        form_definition_id=str(schema["_id"]),
        auto_assignment_eligible=False,
    )
    oid = (await db.applications.insert_one(app.model_dump(exclude={"id"}))).inserted_id
    before = await db.applications.find_one({"_id": oid})
    await service.assign("applications", str(oid), owner)
    assert await db.applications.find_one({"_id": oid}) == before
    assert (await service.settings())["document_collection_sequence"] == 0


async def test_pool_change_during_ownership_write_cannot_assign_removed_employee(
    intake_context, monkeypatch
):
    _, db, owner, _, _, _, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    source = await intake(db, "leads", 999)
    original = AsyncIOMotorCollection.update_one
    changed = False

    async def write(collection, query, update, *args, **kwargs):
        nonlocal changed
        if (
            collection.name == "leads"
            and update.get("$set", {}).get("assignment_rotation_operation")
            and not changed
        ):
            changed = True
            await service.save(
                AssignmentSettings(
                    enabled=True,
                    employee_ids=[pool[1]],
                    version=(await service.settings())["version"],
                ),
                owner,
            )
        return await original(collection, query, update, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "update_one", write)
    await service.assign("leads", str(source["_id"]), owner)
    row = await db.leads.find_one({"_id": source["_id"]})
    assert changed
    assert row["assigned_to"] == pool[1]
    assert row["assignment_sequence"] == 1
    assert (await service.settings())["sequence"] == 1
    assert (await service.settings())["document_collection_sequence"] == 0


@pytest.mark.parametrize("counts", [(9, 9), (8, 9), (4, 3)])
async def test_three_selected_employees_real_api_and_persisted_evidence(
    intake_context, mock_redis, counts
):
    service, pool, fresh, document = await previous.api_intake(
        intake_context, mock_redis, 3
    )
    for index in range(max(counts)):
        if index < counts[0]:
            await fresh(index)
        if index < counts[1]:
            await document(index)
    rows = await previous.verify_records(intake_context, pool, *counts)
    if counts == (9, 9):
        db = intake_context[1]
        evidence = {"employees": pool, "sources": {}, "cursors": {}}
        for collection, items in rows.items():
            evidence["sources"][collection] = [
                {
                    "id": str(row["_id"]),
                    "employee_id": row["assigned_to"],
                    "sequence": row["assignment_sequence"],
                    "receipt": row["assignment_rotation_operation"],
                }
                for row in items[:3]
            ]
        for stream in ["fresh_leads", "document_collection"]:
            state = await db.auto_assignment_rotation.find_one({"_id": stream})
            evidence["cursors"][stream] = {
                "sequence": state["sequence"],
                "next_employee_id": state["next_employee_id"],
            }
        print("DATABASE_EVIDENCE", json.dumps(evidence))
    assert (await service.settings())["sequence"] == counts[0]
    assert (await service.settings())["document_collection_sequence"] == counts[1]


@pytest.mark.parametrize(
    "point", ["before_allocation", "ownership", "cursor", "audit", "after_commit"]
)
async def test_failure_boundaries_are_atomic_and_retry_reuses_turn(
    intake_context, monkeypatch, point
):
    from app.features.leads.assignment_engine import AssignmentEngine
    from pymongo.errors import AutoReconnect

    _, db, owner, _, _, _, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    row = await intake(db, "leads", 777)
    original_write = AsyncIOMotorCollection.update_one
    original_cursor = AsyncIOMotorCollection.find_one_and_update
    original_transaction = AssignmentEngine.transaction
    failed = False

    async def write(collection, query, update, *args, **kwargs):
        nonlocal failed
        chosen = (
            point == "ownership"
            and collection.name == "leads"
            and update.get("$set", {}).get("assignment_rotation_operation")
        ) or (point == "audit" and collection.name == "audit_logs")
        if chosen and not failed:
            failed = True
            raise AutoReconnect("Injected persistence failure")
        return await original_write(collection, query, update, *args, **kwargs)

    async def cursor(collection, *args, **kwargs):
        nonlocal failed
        if (
            point == "cursor"
            and collection.name == "auto_assignment_rotation"
            and not failed
        ):
            failed = True
            raise AutoReconnect("Injected cursor failure")
        return await original_cursor(collection, *args, **kwargs)

    async def transaction(engine, callback):
        nonlocal failed
        if point == "before_allocation" and not failed:
            failed = True
            raise AutoReconnect("Injected allocation interruption")
        result = await original_transaction(engine, callback)
        if point == "after_commit" and not failed:
            failed = True
            raise AutoReconnect("Injected lost commit acknowledgement")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "update_one", write)
        patch.setattr(AsyncIOMotorCollection, "find_one_and_update", cursor)
        patch.setattr(AssignmentEngine, "transaction", transaction)
        result = await service.assign("leads", str(row["_id"]), owner)
    assert failed
    stored = await db.leads.find_one({"_id": row["_id"]})
    if point == "after_commit":
        assert result["status"] == "assigned" and stored["assigned_to"] == pool[0]
        assert (await service.settings())["sequence"] == 1
    else:
        assert stored["assigned_to"] is None
        assert (await service.settings())["sequence"] == 0
        assert (
            await db.audit_logs.count_documents({"event_type": "crm_auto_assigned"})
            == 0
        )
    await service.assign("leads", str(row["_id"]), owner, source="retry")
    final = await db.leads.find_one({"_id": row["_id"]})
    assert final["assigned_to"] == pool[0] and final["assignment_sequence"] == 1
    assert final["assignment_rotation_operation"].startswith("atomic:")
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "crm_auto_assigned", "metadata.record_id": str(row["_id"])}
        )
        == 1
    )
    assert (await service.settings())["sequence"] == 1
    assert (await service.settings())["document_collection_sequence"] == 0


async def test_legacy_pending_and_historical_queue_do_not_reassign_ownership(
    intake_context,
):
    from app.features.leads.assignment_engine import AssignmentEngine

    _, db, owner, _, _, _, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    history = await intake(db, "leads", 900, assignment_pending=True)
    source = await intake(db, "leads", 901)
    pending = {
        "token": "old-token",
        "collection": "leads",
        "record_id": str(source["_id"]),
        "sequence": 1,
        "next_employee_id": pool[1],
        "order": pool,
        "record_version": source["version"],
    }
    await db.leads.update_one(
        {"_id": source["_id"]}, {"$set": {"assignment_token": "old-token"}}
    )
    await db.auto_assignment_rotation.insert_one(
        {
            "_id": "fresh_leads",
            "sequence": 0,
            "revision": 0,
            "next_employee_id": pool[0],
            "order": pool,
            "pending": pending,
        }
    )
    await service.recover()
    assert await db.leads.find_one({"_id": history["_id"]}) == history
    fenced = await db.leads.find_one({"_id": source["_id"]})
    assert (
        fenced["assigned_to"] is None
        and fenced["assignment_error"] == "legacy_assignment_review_required"
    )
    assert not fenced["assignment_pending"] and fenced["assignment_token"] is None
    assert (await service.settings())["sequence"] == 0
    next_record = await intake(db, "leads", 902)
    await service.assign("leads", str(next_record["_id"]), owner)
    assert (await db.leads.find_one({"_id": next_record["_id"]}))[
        "assigned_to"
    ] == pool[0]
    # A previously committed legacy receipt consumes exactly its original turn.
    committed = await intake(
        db,
        "applications",
        903,
        assigned_to=pool[0],
        assignment_rotation_operation="committed-old",
        assignment_sequence=-1,
    )
    legacy = {
        **pending,
        "token": "committed-old",
        "collection": "applications",
        "record_id": str(committed["_id"]),
    }
    await db.auto_assignment_rotation.insert_one(
        {
            "_id": "document_collection",
            "sequence": 0,
            "revision": 0,
            "order": pool,
            "next_employee_id": pool[0],
            "pending": legacy,
        }
    )
    await AssignmentEngine(service).reconcile_legacy()
    assert await db.applications.find_one({"_id": committed["_id"]}) == committed
    assert (await service.settings())["document_collection_sequence"] == 1


async def test_real_standalone_fails_closed_with_owner_review(standalone_db):
    from test_independent_assignment_rotation import setup

    service, owner, _, _ = await setup(standalone_db)
    row = await intake(standalone_db, "leads", 123)
    result = await service.assign("leads", str(row["_id"]), owner)
    assert result["reason"] == "transactions_required"
    stored = await standalone_db.leads.find_one({"_id": row["_id"]})
    assert stored["assigned_to"] is None and stored["assignment_pending"]
    assert stored["assignment_error"] == "transactions_required"
    assert (await service.settings())["sequence"] == 0


@pytest.mark.parametrize("lost_ack", [False, True])
async def test_real_commit_failure_and_interrupted_retry(
    intake_context, monkeypatch, lost_ack
):
    from motor.motor_asyncio import AsyncIOMotorClientSession
    from pymongo.errors import AutoReconnect

    _, db, owner, _, _, _, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    row = await intake(db, "leads", 811)
    original = AsyncIOMotorClientSession.commit_transaction
    failures = 0

    async def commit(session):
        nonlocal failures
        if failures < 2:
            failures += 1
            if lost_ack:
                await original(session)
            raise AutoReconnect("Injected real commit/retry interruption")
        return await original(session)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorClientSession, "commit_transaction", commit)
        for _ in range(2):
            await service.assign("leads", str(row["_id"]), owner)
            stored = await db.leads.find_one({"_id": row["_id"]})
            assert stored["assigned_to"] == (pool[0] if lost_ack else None)
            assert (await service.settings())["sequence"] == (1 if lost_ack else 0)
    await service.assign("leads", str(row["_id"]), owner)
    final = await db.leads.find_one({"_id": row["_id"]})
    assert final["assigned_to"] == pool[0] and final["assignment_sequence"] == 1
    assert await db.audit_logs.count_documents({"event_type": "crm_auto_assigned"}) == 1
    assert failures == (1 if lost_ack else 2)


async def test_stale_legacy_receipt_never_resets_cursor(intake_context):
    from app.features.leads.assignment_engine import AssignmentEngine

    _, db, _, _, _, _, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    row = await intake(
        db,
        "leads",
        812,
        assigned_to=pool[0],
        assignment_rotation_operation="old-receipt",
        assignment_sequence=1,
    )
    await db.auto_assignment_rotation.insert_one(
        {
            "_id": "fresh_leads",
            "sequence": 8,
            "revision": 8,
            "order": pool,
            "next_employee_id": pool[0],
            "pending": {
                "token": "old-receipt",
                "collection": "leads",
                "record_id": str(row["_id"]),
                "sequence": 1,
                "order": pool,
                "next_employee_id": pool[1],
            },
        }
    )
    await AssignmentEngine(service).reconcile_legacy()
    state = await db.auto_assignment_rotation.find_one({"_id": "fresh_leads"})
    assert state["sequence"] == 8 and state["next_employee_id"] == pool[0]
    assert "pending" not in state
    assert await db.leads.find_one({"_id": row["_id"]}) == row


async def test_interleaved_three_pool_with_destination_specific_eligibility(
    intake_context, mock_redis
):
    from app.features.access_control.models import Permission, RolePermission

    service, pool, fresh, document = await previous.api_intake(
        intake_context, mock_redis, 3
    )
    db = intake_context[1]
    permission = Permission(
        module="leads",
        resource="leads.fresh",
        parent_resource="leads",
        node_type="tab",
        actions=["view"],
    )
    permission_id = str(
        (
            await db.permissions.insert_one(permission.model_dump(exclude={"id"}))
        ).inserted_id
    )
    role = await db.employee_roles.find_one({"employee_id": pool[2]})
    await db.role_permissions.insert_one(
        RolePermission(
            role_id=role["role_id"],
            permission_id=permission_id,
            denied_actions=["view"],
        ).model_dump(exclude={"id"})
    )
    before = await db.role_permissions.find({}).to_list(None)
    rows = {"fresh": [], "document": []}
    for kind, index in [
        ("fresh", 0),
        ("fresh", 1),
        ("document", 0),
        ("fresh", 2),
        ("document", 1),
        ("document", 2),
        ("fresh", 3),
    ]:
        rows[kind].append(await (fresh(index) if kind == "fresh" else document(index)))
    assert [row["assigned_to"] for row in rows["fresh"]] == [
        pool[0],
        pool[1],
        pool[0],
        pool[1],
    ]
    assert [row["assigned_to"] for row in rows["document"]] == pool
    for kind, collection, expected in [
        ("fresh", "leads", [1, 2, 3, 4]),
        ("document", "applications", [-1, -2, -3]),
    ]:
        persisted = [
            await db[collection].find_one({"_id": ObjectId(row["id"])})
            for row in rows[kind]
        ]
        assert [row["assignment_sequence"] for row in persisted] == expected
        assert [row["assigned_to"] for row in persisted] == [
            row["assigned_to"] for row in rows[kind]
        ]
    assert (await service.settings())["sequence"] == 4
    assert (await service.settings())["document_collection_sequence"] == 3
    assert await db.role_permissions.find({}).to_list(None) == before


async def test_submitted_reconciliation_never_allocates_historical_pending(
    intake_context, mock_redis
):
    from app.features.customer.service import CustomerService

    service, _, _, document = await previous.api_intake(intake_context, mock_redis)
    db = intake_context[1]
    created = await document(0)
    oid = ObjectId(created["id"])
    await db.applications.update_one(
        {"_id": oid},
        {
            "$set": {
                "status": "submitted",
                "assigned_to": None,
                "auto_assignment_eligible": True,
                "assignment_pending": True,
            },
            "$unset": {
                "assignment_token": "",
                "assignment_rotation_operation": "",
                "assignment_sequence": "",
            },
        },
    )
    before = await db.applications.find_one({"_id": oid})
    cursors = await db.auto_assignment_rotation.find({}).to_list(None)
    await CustomerService(db, mock_redis)._ensure_submitted_case(
        Application.model_validate(before)
    )
    after = await db.applications.find_one({"_id": oid})
    assert after["assigned_to"] is None and after["assignment_pending"] is True
    assert after["auto_assignment_eligible"] is True
    assert after.get("assignment_token") is None
    assert after.get("assignment_sequence") is None
    assert await db.auto_assignment_rotation.find({}).to_list(None) == cursors
    assert (await service.settings())["document_collection_sequence"] == 1


@pytest.mark.parametrize("customer_submits_first", [False, True])
async def test_partner_release_allocates_once_in_parent_transaction(
    intake_context, mock_redis, monkeypatch, private_store, customer_submits_first
):
    from app.features.auth.models import User
    from app.features.customer.schemas import SubmitApplicationRequest
    from app.features.customer.service import CustomerService
    from test_partner_referrals import manual_draft, setup_referral, upload_pan

    client, db, _, _, headers, _, _ = intake_context
    service, pool = await previous.two_pool(intake_context)
    _, partner_headers, product = await setup_referral(
        client, db, headers, private_store, monkeypatch
    )
    draft, _ = await manual_draft(client, partner_headers, product)
    await upload_pan(client, partner_headers, product, draft["id"])
    if customer_submits_first:
        row = await db.applications.find_one({"_id": ObjectId(draft["id"])})
        user = User.model_validate(
            await db.users.find_one({"_id": ObjectId(row["user_id"])})
        )
        await CustomerService(db, mock_redis).submit_application(
            draft["id"], SubmitApplicationRequest(), user
        )
    detail = (
        await client.get(
            f"/api/v1/referral-partners/me/referrals/{draft['id']}",
            headers=partner_headers,
        )
    ).json()["data"]
    if not customer_submits_first:
        reviewed = await client.post(
            f"/api/v1/referral-partners/me/referrals/{draft['id']}/action",
            headers=partner_headers,
            json={"version": detail["version"], "action": "review"},
        )
        assert reviewed.status_code == 200, reviewed.text
        detail = reviewed.json()["data"]
    body = {"version": detail["version"], "action": "submit_to_afs"}
    released = await client.post(
        f"/api/v1/referral-partners/me/referrals/{draft['id']}/action",
        headers=partner_headers,
        json=body,
    )
    assert released.status_code == 200, released.text
    row = await db.applications.find_one({"_id": ObjectId(draft["id"])})
    assert row["assigned_to"] == pool[0] and row["assignment_sequence"] == -1
    case = await db.application_workflows.find_one({"application_id": draft["id"]})
    assert case["assigned_to"] == pool[0]
    assert (await service.settings())["sequence"] == 0
    assert (await service.settings())["document_collection_sequence"] == 1
    repeated = await client.post(
        f"/api/v1/referral-partners/me/referrals/{draft['id']}/action",
        headers=partner_headers,
        json=body,
    )
    assert repeated.status_code == 200, repeated.text
    assert (await service.settings())["document_collection_sequence"] == 1
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "crm_auto_assigned", "metadata.record_id": draft["id"]}
        )
        == 1
    )
