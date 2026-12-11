"""Final rebuild: real API intake, eligibility evidence and operational settings."""

import json

import pytest
import test_auto_assignment_redesign as fixtures
import test_auto_assignment_rotation_fix as previous
from bson import ObjectId

partner_replica_db = fixtures.partner_replica_db
pin_mongo = fixtures.pin_mongo
registration = fixtures.registration
onboarding = fixtures.onboarding
intake_context = fixtures.intake_context


async def named_pool(context, redis, count=2):
    service, pool, fresh, document = await previous.api_intake(context, redis, count)
    for employee, name in zip(context[3], ["Anand", "Lucky Kumar"], strict=False):
        employee[0].display_name = name
        await context[1].employees.update_one(
            {"_id": ObjectId(employee[0].require_id())},
            {"$set": {"display_name": name}},
        )
    return service, pool, fresh, document


async def block_customer_view(db, employee_id):
    role = await db.employee_roles.find_one({"employee_id": employee_id})
    permission = await db.permissions.find_one(
        {"module": "customer", "resource": "customers", "is_deleted": False}
    )
    await db.role_permissions.update_one(
        {"role_id": role["role_id"], "permission_id": str(permission["_id"])},
        {"$set": {"granted_actions": [], "denied_actions": ["view"]}},
    )


async def test_same_owner_reproduction_with_saved_selected_but_ineligible_employee(
    intake_context, mock_redis
):
    service, pool, fresh, document = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    await block_customer_view(db, pool[0])
    grants = await db.role_permissions.find({}).to_list(None)
    saved_before = await db.auto_assignment_settings.find_one({"_id": "default"})
    cursor_before = await db.auto_assignment_rotation.find({}).to_list(None)
    created = [await document(index) for index in range(7)]
    stored = [
        await db.applications.find_one({"_id": ObjectId(row["id"])}) for row in created
    ]
    settings = (
        await client.get("/api/v1/leads/auto-assignment", headers=headers)
    ).json()["data"]
    assert settings["employee_ids"] == pool
    assert all(
        next(row for row in settings["employees"] if row["id"] == eid)["active"]
        for eid in pool
    )
    assert [row["assigned_to"] for row in stored] == [pool[1]] * 7
    assert [row["assignment_sequence"] for row in stored] == list(range(-1, -8, -1))
    assert (await service.settings())["sequence"] == 0
    assert (await service.settings())["document_collection_sequence"] == 7
    assert await db.role_permissions.find({}).to_list(None) == grants
    assert (await fresh(0))["assigned_to"] == pool[0]
    print(
        "SAME_OWNER_EVIDENCE",
        json.dumps(
            {
                "saved_pool": saved_before["employee_ids"],
                "saved_version": saved_before["version"],
                "before": cursor_before,
                "after": await db.auto_assignment_rotation.find({}).to_list(None),
                "input": {
                    "collection": "applications",
                    "product_category": "loan",
                    "scope": "unscoped",
                },
                "records": [
                    {
                        "id": str(row["_id"]),
                        "employee_id": row["assigned_to"],
                        "sequence": row["assignment_sequence"],
                        "receipt": row["assignment_rotation_operation"],
                    }
                    for row in stored
                ],
                "known_fixture_cause": "Anand lacks customer:customers:view; both selected and active",
            },
            default=str,
        ),
        flush=True,
    )


async def test_owner_status_explains_selected_employee_skips(
    intake_context, mock_redis
):
    _, pool, _, _ = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    await block_customer_view(db, pool[0])
    response = await client.get(
        "/api/v1/leads/auto-assignment/status?product_category=loan", headers=headers
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["saved_pool"] == pool
    assert data["streams"]["fresh_leads"]["next_employee_id"] == pool[0]
    document = data["streams"]["document_collection"]
    assert document["next_employee_id"] == pool[1]
    assert document["employees"][0]["reasons"] == ["customer_view_required"]
    assert document["employees"][0]["eligible"] is False
    assert document["employees"][1]["eligible"] is True
    assert data["health"]["transactions"] == "supported"


@pytest.mark.parametrize(
    "size,fresh_count,document_count", [(2, 7, 7), (3, 9, 9), (7, 14, 14), (3, 8, 9)]
)
async def test_required_saved_order_real_api_cycles(
    intake_context, mock_redis, size, fresh_count, document_count
):
    _, pool, fresh, document = await named_pool(intake_context, mock_redis, size)
    for index in range(max(fresh_count, document_count)):
        if index < fresh_count:
            await fresh(index)
        if index < document_count:
            await document(index)
    snapshots = await previous.verify_records(
        intake_context, pool, fresh_count, document_count
    )
    db = intake_context[1]
    for collection, rows in snapshots.items():
        for row in rows:
            decision = row["assignment_decision"]
            assert decision["pool"] == pool and decision["settings_version"] > 0
            assert decision["stream"] == (
                "fresh_leads" if collection == "leads" else "document_collection"
            )
            event = await db.audit_logs.find_one(
                {
                    "event_type": "crm_auto_assigned",
                    "metadata.record_id": str(row["_id"]),
                }
            )
            assert event["metadata"]["sequence"] == row["assignment_sequence"]
            assert event["metadata"]["decision"] == decision
    print(
        "FINAL_CYCLES",
        size,
        fresh_count,
        document_count,
        "employee_ids",
        pool,
        flush=True,
    )


async def test_twenty_concurrent_real_creations_and_duplicate_keys(
    intake_context, mock_redis
):
    import asyncio

    service, pool, fresh, document = await named_pool(intake_context, mock_redis)
    results = await asyncio.gather(
        *[call(index) for index in range(10) for call in [fresh, document]]
    )
    assert len({row["id"] for row in results}) == 20
    await previous.verify_records(intake_context, pool, 10, 10)
    before = await service.settings()
    repeated = await asyncio.gather(*[document(0) for _ in range(10)])
    assert len({row["id"] for row in repeated}) == 1
    assert await service.settings() == before
    assert (
        await intake_context[1].applications.count_documents(
            {"assignment_origin": "automatic"}
        )
        == 10
    )


async def test_status_and_queue_reads_preserve_state_and_historical_retry_requires_preview(
    intake_context, mock_redis
):
    from app.utils.datetime import utc_now
    from test_independent_assignment_rotation import intake

    _, _, _, document = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    created = await document(0)
    historical = await intake(db, "leads", 987, created_at=utc_now())
    historical = await db.leads.find_one({"_id": historical["_id"]})
    new = await intake(
        db, "leads", 988, created_at=utc_now(), assignment_token="atomic:recovery-test"
    )
    settings_before = await db.auto_assignment_settings.find_one({"_id": "default"})
    cursors = await db.auto_assignment_rotation.find({}).to_list(None)
    source = await db.applications.find_one({"_id": ObjectId(created["id"])})
    for kind, expected, excluded in [
        ("new", new, historical),
        ("historical", historical, new),
    ]:
        response = await client.get(
            "/api/v1/leads/auto-assignment/pending?kind=" + kind, headers=headers
        )
        assert response.status_code == 200, response.text
        items = response.json()["data"]["items"]
        assert any(
            row["id"] == str(expected["_id"]) and row["queue"] == kind for row in items
        )
        assert all(row["id"] != str(excluded["_id"]) for row in items)
    response = await client.get("/api/v1/leads/auto-assignment/status", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["snapshot_consistent"] and data["health"]["state"] == "attention"
    assert data["queues"]["new"] >= 1 and data["queues"]["historical"] >= 1
    assert (
        data["streams"]["document_collection"]["last_assignment"]["record_id"]
        == created["id"]
    )
    refused = await client.post(
        f"/api/v1/leads/auto-assignment/retry/leads/{historical['_id']}",
        headers=headers,
    )
    assert refused.status_code == 409, refused.text
    assert await db.leads.find_one({"_id": historical["_id"]}) == historical
    assert await db.applications.find_one({"_id": source["_id"]}) == source
    assert (
        await db.auto_assignment_settings.find_one({"_id": "default"})
        == settings_before
    )
    assert await db.auto_assignment_rotation.find({}).to_list(None) == cursors


@pytest.mark.parametrize(
    "failure,reason",
    [
        ("product", "product_module_view_required"),
        ("inactive", "employee_inactive"),
        ("stage", "document_collection_view_required"),
    ],
)
async def test_diagnostic_eligibility_matches_allocator_without_grant_changes(
    intake_context, mock_redis, failure, reason
):
    from app.features.access_control.models import Permission, RolePermission

    _, pool, _, document = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    if failure == "inactive":
        await db.employees.update_one(
            {"_id": ObjectId(pool[0])}, {"$set": {"status": "inactive"}}
        )
    else:
        role = await db.employee_roles.find_one({"employee_id": pool[0]})
        if failure == "product":
            permission = await db.permissions.find_one(
                {
                    "module": "loan_management",
                    "resource": "applications",
                    "is_deleted": False,
                }
            )
            await db.role_permissions.update_one(
                {"role_id": role["role_id"], "permission_id": str(permission["_id"])},
                {"$set": {"granted_actions": [], "denied_actions": ["view"]}},
            )
        else:
            p = Permission(
                module="leads",
                resource="leads.document_collection",
                parent_resource="leads",
                node_type="tab",
                actions=["view"],
            )
            pid = str(
                (
                    await db.permissions.insert_one(p.model_dump(exclude={"id"}))
                ).inserted_id
            )
            await db.role_permissions.insert_one(
                RolePermission(
                    role_id=role["role_id"], permission_id=pid, denied_actions=["view"]
                ).model_dump(exclude={"id"})
            )
    before = await db.role_permissions.find({}).to_list(None)
    data = (
        await client.get("/api/v1/leads/auto-assignment/status", headers=headers)
    ).json()["data"]
    assert reason in data["streams"]["document_collection"]["employees"][0]["reasons"]
    assert data["streams"]["document_collection"]["next_employee_id"] == pool[1]
    result = await document(0)
    row = await db.applications.find_one({"_id": ObjectId(result["id"])})
    assert row["assigned_to"] == pool[1]
    assert reason in row["assignment_decision"]["skipped"][0]["reasons"]
    assert await db.role_permissions.find({}).to_list(None) == before


standalone_db = fixtures.standalone_db


async def test_standalone_diagnostics_do_not_claim_transaction_health(standalone_db):
    from app.features.leads.assignment_status import operational_status
    from test_independent_assignment_rotation import setup

    await setup(standalone_db)
    before = await standalone_db.auto_assignment_settings.find_one({"_id": "default"})
    result = await operational_status(standalone_db, "loan")
    assert result["health"]["transactions"] == "unavailable"
    assert result["health"]["state"] == "unavailable"
    assert result["snapshot_consistent"] is False
    assert result["streams"]["document_collection"]["next_employee_id"] is None
    assert (
        await standalone_db.auto_assignment_settings.find_one({"_id": "default"})
        == before
    )
    assert await standalone_db.auto_assignment_rotation.count_documents({}) == 0


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_FINAL_ASSIGNMENT_BROWSER") != "1",
    reason="Opt-in isolated redesigned Owner browser check",
)
async def test_final_owner_browser_and_persisted_sources(intake_context, mock_redis):
    import asyncio
    import os
    from pathlib import Path

    import uvicorn
    from app.features.access_control.models import Permission, RolePermission
    from app.features.leads.models import Lead
    from test_leads import _lead_master_data, _lead_payload

    service, pool, fresh, document = await named_pool(intake_context, mock_redis)
    client, db, owner, _employees, _headers, payload, _ = intake_context
    for index in range(7):
        await fresh(index)
        await document(index)
    snapshots = await previous.verify_records(intake_context, pool, 7, 7)
    historical = Lead(
        lead_code="FINAL-REVIEW",
        full_name="Historical review only",
        mobile="9899200000",
        source_id=str(ObjectId()),
        product_category="loan",
        product_id=payload["product_id"],
        auto_assignment_eligible=True,
    )
    hid = (await db.leads.insert_one(historical.model_dump(exclude={"id"}))).inserted_id
    history_before = await db.leads.find_one({"_id": hid})
    # A distinct dummy product-module configuration diagnoses a selected but
    # ineligible employee without changing any real grants or production records.
    permission = Permission(
        module="insurance_management", resource="applications", actions=["view"]
    )
    pid = str(
        (
            await db.permissions.insert_one(permission.model_dump(exclude={"id"}))
        ).inserted_id
    )
    role = await db.employee_roles.find_one({"employee_id": pool[1]})
    await db.role_permissions.insert_one(
        RolePermission(
            role_id=role["role_id"], permission_id=pid, granted_actions=["view"]
        ).model_dump(exclude={"id"})
    )
    grants = await db.role_permissions.find({}).to_list(None)
    await db.loan_products.update_one(
        {"_id": ObjectId(payload["product_id"])},
        {"$set": {"name": "Rotation Personal Loan"}},
    )
    master = await _lead_master_data(db)
    master["loan_product_id"] = payload["product_id"]
    # The Owner must repair an actual malformed persisted pool through the UI,
    # while the already assigned sources/cursors remain unchanged.
    await db.auto_assignment_settings.update_one(
        {"_id": "default"}, {"$set": {"employee_ids": [pool[0], pool[1], pool[1]]}}
    )
    seed = {
        "ownerMobile": owner.mobile,
        "pool": pool,
        "names": ["Anand", "Lucky Kumar"],
        "reviewId": str(hid),
        "freshBody": _lead_payload(master),
        "fresh": [],
        "documents": [],
    }
    for collection, key in [("leads", "fresh"), ("applications", "documents")]:
        seed[key] = [
            {
                "id": str(row["_id"]),
                "name": row.get("full_name")
                if collection == "leads"
                else f"Rotation Applicant {i}",
                "employee": "Anand" if row["assigned_to"] == pool[0] else "Lucky Kumar",
            }
            for i, row in enumerate(snapshots[collection])
        ]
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
            str(root / "scripts/auto-assignment-final-rebuild-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_FINAL_ASSIGNMENT_SEED": json.dumps(seed)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 300)
        print(output.decode(errors="replace"), flush=True)
        assert process.returncode == 0, output.decode(errors="replace")
        for collection, rows in snapshots.items():
            for before in rows:
                assert await db[collection].find_one({"_id": before["_id"]}) == before
        assert await db.leads.find_one({"_id": hid}) == history_before
        assert await db.role_permissions.find({}).to_list(None) == grants
        assert (await service.settings())["sequence"] == 10
        assert (await service.settings())["document_collection_sequence"] == 10
        for collection, sign in [("leads", 1), ("applications", -1)]:
            rows = (
                await db[collection]
                .find({"assignment_origin": "automatic"})
                .sort("assignment_sequence", sign)
                .to_list(None)
            )
            assert [row["assignment_sequence"] for row in rows] == [
                sign * i for i in range(1, 11)
            ]
            assert [row["assigned_to"] for row in rows] == pool * 5
            for row in rows:
                assert (
                    await db.audit_logs.count_documents(
                        {
                            "event_type": "crm_auto_assigned",
                            "metadata.record_id": str(row["_id"]),
                            "metadata.employee_id": row["assigned_to"],
                            "metadata.sequence": row["assignment_sequence"],
                        }
                    )
                    == 1
                )
        print(
            "FINAL_BROWSER_DB_VERIFIED",
            json.dumps(
                {
                    "pool": pool,
                    "fresh_cursor": 10,
                    "document_cursor": 10,
                    "historical_owner_unchanged": True,
                }
            ),
            flush=True,
        )
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await task


async def test_capture_and_import_use_saved_fresh_rotation_real_mongo(
    intake_context, mock_redis
):
    from test_bulk_import import confirm, preview
    from test_lead_capture import _seed_lead_sources_and_capture_sources
    from test_leads import _lead_master_data, _lead_payload

    service, pool, _, _ = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, payload, _ = intake_context
    await _seed_lead_sources_and_capture_sources(db, product_id=payload["product_id"])
    for path, mobile, auth in [
        ("website", "9823000001", {}),
        ("manual", "9823000002", headers),
    ]:
        response = await client.post(
            "/api/v1/lead-capture/" + path,
            headers=auth,
            json={
                "full_name": "Captured dummy " + path,
                "mobile": mobile,
                "product_category": "loan",
                "product_id": payload["product_id"],
            },
        )
        assert response.status_code == 200, response.text
    master = await _lead_master_data(db)
    master["loan_product_id"] = payload["product_id"]
    rows = [
        _lead_payload(master, mobile=f"982300000{i}", full_name=f"Imported dummy {i}")
        for i in [3, 4]
    ]
    batch = await preview(client, headers, rows)
    assert batch["valid"] == 2, batch
    assert (await confirm(client, headers, batch))["imported"] == 2
    before = await service.settings()
    assert (await confirm(client, headers, batch))["imported"] == 2
    assert await service.settings() == before
    stored = (
        await db.leads.find({"assignment_origin": "automatic"})
        .sort("assignment_sequence", 1)
        .to_list(None)
    )
    assert [row["assigned_to"] for row in stored] == pool * 2
    assert [row["assignment_sequence"] for row in stored] == [1, 2, 3, 4]
    assert before["sequence"] == 4 and before["document_collection_sequence"] == 0
    assert await db.audit_logs.count_documents({"event_type": "crm_auto_assigned"}) == 4


async def test_creation_order_can_show_adjacent_lucky_owners_with_correct_turns(
    intake_context, mock_redis, monkeypatch
):
    import asyncio

    from app.features.leads.assignment_engine import AssignmentEngine

    _, pool, _, document = await named_pool(intake_context, mock_redis)
    db = intake_context[1]
    gates = {i: (asyncio.Event(), asyncio.Event()) for i in [1, 4]}
    original = AssignmentEngine.assign

    async def delayed(engine, collection, rid, actor, source):
        for index, (entered, release) in gates.items():
            if actor.mobile == f"9815000{index:03d}":
                entered.set()
                await release.wait()
        return await original(engine, collection, rid, actor, source)

    monkeypatch.setattr(AssignmentEngine, "assign", delayed)
    grants = await db.role_permissions.find({}).to_list(None)
    tasks = []
    try:
        await document(0)
        tasks.append(asyncio.create_task(document(1)))
        await asyncio.wait_for(gates[1][0].wait(), 10)
        await document(2)
        await document(3)
        tasks.append(asyncio.create_task(document(4)))
        await asyncio.wait_for(gates[4][0].wait(), 10)
        await document(5)
        gates[1][1].set()
        await tasks[0]
        await document(6)
        gates[4][1].set()
        await tasks[1]
        by_turn = (
            await db.applications.find({"assignment_origin": "automatic"})
            .sort("assignment_sequence", -1)
            .to_list(None)
        )
        by_creation = (
            await db.applications.find({"assignment_origin": "automatic"})
            .sort("application_code", -1)
            .to_list(None)
        )
        assert [row["assigned_to"] for row in by_turn] == (pool * 4)[:7]
        assert [row["assigned_to"] for row in by_creation[:2]] == [pool[1], pool[1]]
        assert all(not row["assignment_decision"]["skipped"] for row in by_turn)
        assert await db.role_permissions.find({}).to_list(None) == grants
        print(
            "CREATION_VS_TURN_EVIDENCE",
            json.dumps(
                {
                    "newest_two": [
                        {
                            "reference": row["application_code"],
                            "employee_id": row["assigned_to"],
                            "turn": row["assignment_sequence"],
                        }
                        for row in by_creation[:2]
                    ],
                    "turn_employees": [row["assigned_to"] for row in by_turn],
                }
            ),
            flush=True,
        )
    finally:
        for _, release in gates.values():
            release.set()
        await asyncio.gather(*tasks, return_exceptions=True)


async def test_duplicate_legacy_pool_fails_closed_instead_of_sticking_to_lucky(
    intake_context, mock_redis
):
    from app.features.leads.auto_assignment import AssignmentSettings

    service, pool, _, document = await named_pool(intake_context, mock_redis)
    client, db, owner, _, headers, _, _ = intake_context
    existing = [await document(i) for i in range(2)]
    before = [
        await db.applications.find_one({"_id": ObjectId(row["id"])}) for row in existing
    ]
    cursor = await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
    grants = await db.role_permissions.find({}).to_list(None)
    # Simulate a persisted pre-validation/legacy configuration. The public save
    # API already rejects this; allocation must not trust unchecked stored data.
    await db.auto_assignment_settings.update_one(
        {"_id": "default"}, {"$set": {"employee_ids": [pool[0], pool[1], pool[1]]}}
    )
    created = [await document(i) for i in range(2, 9)]
    rows = [
        await db.applications.find_one({"_id": ObjectId(row["id"])}) for row in created
    ]
    print(
        "DUPLICATE_POOL_EVIDENCE",
        json.dumps(
            {
                "saved_pool": (await service.settings())["employee_ids"],
                "owners": [row["assigned_to"] for row in rows],
                "turns": [row.get("assignment_sequence") for row in rows],
            },
            default=str,
        ),
        flush=True,
    )
    assert all(
        row["assigned_to"] is None and row["assignment_error"] == "invalid_saved_pool"
        for row in rows
    )
    assert (
        await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
        == cursor
    )
    status = (
        await client.get("/api/v1/leads/auto-assignment/status", headers=headers)
    ).json()["data"]
    assert status["configuration_errors"] == ["duplicate_employee_ids"]
    assert status["streams"]["document_collection"]["next_employee_id"] is None
    assert status["health"]["state"] == "attention"
    for row in before:
        assert await db.applications.find_one({"_id": row["_id"]}) == row
    await service.save(
        AssignmentSettings(
            enabled=True,
            employee_ids=pool,
            version=(await service.settings())["version"],
        ),
        owner,
    )
    assert (
        await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
        == cursor
    )
    resumed = await document(9)
    assert resumed["assigned_to"] == pool[0]
    assert (await service.settings())["document_collection_sequence"] == 3
    assert await db.role_permissions.find({}).to_list(None) == grants


async def test_legacy_duplicate_anchor_continues_after_verified_receipt(
    intake_context, mock_redis
):
    _, pool, _, document = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    old = [await document(i) for i in range(2)]
    snapshots = [
        await db.applications.find_one({"_id": ObjectId(row["id"])}) for row in old
    ]
    await db.auto_assignment_rotation.update_one(
        {"_id": "document_collection"},
        {
            "$set": {"order": [pool[0], pool[1], pool[1]], "next_employee_id": pool[1]},
            "$unset": {"last_assignment": ""},
        },
    )
    before = await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
    status = (
        await client.get("/api/v1/leads/auto-assignment/status", headers=headers)
    ).json()["data"]
    assert (
        await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
        == before
    )
    created = await document(2)
    print(
        "LEGACY_ANCHOR_EVIDENCE",
        json.dumps(
            {
                "saved_pool": pool,
                "legacy_next": before["next_employee_id"],
                "predicted": status["streams"]["document_collection"][
                    "next_employee_id"
                ],
                "actual": created["assigned_to"],
            }
        ),
        flush=True,
    )
    assert created["assigned_to"] == pool[0]
    assert status["streams"]["document_collection"]["next_employee_id"] == pool[0]
    row = await db.applications.find_one({"_id": ObjectId(created["id"])})
    assert row["assignment_sequence"] == -3
    assert row["assignment_decision"]["cursor_continuation"] == "verified_last_owner"
    for original_row in snapshots:
        assert (
            await db.applications.find_one({"_id": original_row["_id"]}) == original_row
        )


async def test_ambiguous_legacy_anchor_without_receipt_requires_review(
    intake_context, mock_redis
):
    _, pool, _, document = await named_pool(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    await db.auto_assignment_rotation.insert_one(
        {
            "_id": "document_collection",
            "sequence": 7,
            "revision": 7,
            "order": [pool[0], pool[1], pool[1]],
            "next_employee_id": pool[1],
        }
    )
    before = await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
    created = await document(0)
    row = await db.applications.find_one({"_id": ObjectId(created["id"])})
    assert (
        row["assigned_to"] is None
        and row["assignment_error"] == "legacy_cursor_review_required"
    )
    assert (
        await db.auto_assignment_rotation.find_one({"_id": "document_collection"})
        == before
    )
    status = (
        await client.get("/api/v1/leads/auto-assignment/status", headers=headers)
    ).json()["data"]
    assert status["configuration_errors"] == ["legacy_cursor_review_required"]
    assert status["streams"]["document_collection"]["next_employee_id"] is None
