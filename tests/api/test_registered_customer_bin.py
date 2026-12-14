"""Registered account batches on owned disposable real MongoDB."""

import asyncio
from datetime import timedelta

import pytest
import test_customer_account_deletion as accounts
from app.features.auth.indexes import ensure_auth_indexes
from app.features.bin.indexes import ensure_bin_indexes
from app.utils.datetime import utc_now
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorCollection
from test_customer import _seed_product_and_form

partner_replica_db = accounts.partner_replica_db
context = accounts.context
BASE = "/api/v1/registered-customers"
CONFIRM = {"confirmation": "DELETE"}


async def apps_for(context, count=2):
    client, db, _, headers, _ = context
    rows = []
    for index in range(count):
        product = await _seed_product_and_form(db, product_name=f"Dummy loan {index}")
        rows.append(await accounts.call_start(client, headers[1], product))
    return rows


async def bin_account(context, index=1):
    client, _, users, headers, _ = context
    response = await client.post(
        BASE + f"/{users[index].id}/delete", headers=headers[0], json=CONFIRM
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]["bin_entry_id"]


async def test_historical_listing_search_counts_pagination_add_and_authorization(
    context,
):
    client, db, users, headers, profiles = context
    await ensure_auth_indexes(db)
    original_ids = [profile.id for profile in profiles]
    await db.users.update_one(
        {"_id": ObjectId(users[1].id)},
        {"$set": {"created_at": utc_now() - timedelta(days=2000)}},
    )
    await apps_for(context)
    listed = await client.get(BASE, headers=headers[0])
    assert listed.status_code == 200, listed.text
    assert listed.json()["data"]["total"] == 2
    for search in ["dummy customer 1", users[1].mobile, profiles[0].customer_code]:
        response = await client.get(BASE, params={"search": search}, headers=headers[0])
        row = response.json()["data"]["items"][0]
        assert (
            row["user_id"] == users[1].id
            and row["application_count"] == 2
            and row["active_applications"] == 2
        )
    response = await client.get(
        BASE, params={"page": 2, "page_size": 1}, headers=headers[0]
    )
    assert len(response.json()["data"]["items"]) == 1
    for h in headers[1:]:
        assert (await client.get(BASE, headers=h)).status_code == 403
        assert (
            await client.post(
                BASE, headers=h, json={"full_name": "No access", "mobile": "9800555555"}
            )
        ).status_code == 403
        assert (
            await client.post(BASE + f"/{users[1].id}/delete", headers=h, json=CONFIRM)
        ).status_code == 403
        nav = await client.get("/api/v1/dashboard/nav", headers=h)
        if nav.status_code == 200:
            assert "registered_customers" not in [
                item["key"] for item in nav.json()["data"]
            ]
    created = await client.post(
        BASE,
        headers=headers[0],
        json={
            "full_name": "New owner customer",
            "mobile": "9800555555",
            "email": "new@example.com",
        },
    )
    assert created.status_code == 200, created.text
    row = created.json()["data"]
    assert row["customer_code"].startswith("AFS-CUS-")
    assert await db.applications.count_documents({"user_id": row["user_id"]}) == 0
    assert await db.users.find_one(
        {"_id": ObjectId(row["user_id"]), "status": "pending_password"}
    )
    assert (
        await client.post(
            BASE,
            headers=headers[0],
            json={"full_name": "Duplicate", "mobile": "9800555555"},
        )
    ).status_code == 409
    assert (
        await client.post(
            BASE, headers=headers[0], json={"full_name": "Invalid", "mobile": "123"}
        )
    ).status_code == 422
    assert (await client.get(BASE, headers=headers[0])).json()["data"]["total"] == 3
    assert [
        str(row["_id"])
        for row in await db.customers.find(
            {"_id": {"$in": [ObjectId(value) for value in original_ids]}}
        )
        .sort("customer_code", 1)
        .to_list(None)
    ] == original_ids


async def test_batch_restore_excludes_individually_deleted_application_and_revokes_sessions(
    context,
):
    client, db, users, headers, profiles = context
    await ensure_bin_indexes(db)
    apps = await apps_for(context, 3)
    prior = await client.delete(
        f"/api/v1/bin/applications/{apps[0]['id']}", headers=headers[0]
    )
    assert prior.status_code == 200, prior.text
    earlier = prior.json()["data"]["id"]
    before = await db.applications.find_one({"_id": ObjectId(apps[1]["id"])})
    assert (
        await client.post(BASE + f"/{users[1].id}/delete", headers=headers[0], json={})
    ).status_code == 422
    results = await asyncio.gather(
        *(
            client.post(
                BASE + f"/{users[1].id}/delete", headers=headers[0], json=CONFIRM
            )
            for _ in range(4)
        )
    )
    assert all(result.status_code == 200 for result in results), [
        result.text for result in results
    ]
    bids = {result.json()["data"]["bin_entry_id"] for result in results}
    assert len(bids) == 1
    bid = bids.pop()
    assert (
        await db.bin_entries.count_documents({"resource_key": "registered_customers"})
        == 1
    )
    assert (
        await client.get("/api/v1/customers/me", headers=headers[1])
    ).status_code == 401
    assert (
        await client.post(
            BASE,
            headers=headers[0],
            json={"full_name": "Blocked", "mobile": users[1].mobile},
        )
    ).status_code == 409
    assert (await client.get(BASE, headers=headers[0])).json()["data"]["total"] == 1
    bins = await client.get(
        "/api/v1/bin", params={"module": "registered_customers"}, headers=headers[0]
    )
    assert bins.status_code == 200, bins.text
    assert bins.json()["data"][0]["linked_applications"] == 2
    assert bins.json()["data"][0]["registered_mobile"] == users[1].mobile
    restored = await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    assert restored.status_code == 200, restored.text
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 200
    assert await db.applications.find_one(
        {"_id": ObjectId(apps[0]["id"]), "is_deleted": True}
    )
    assert await db.bin_entries.find_one(
        {"_id": ObjectId(earlier), "restored_at": None}
    )
    after = await db.applications.find_one({"_id": ObjectId(apps[1]["id"])})
    for key in (
        "application_code",
        "assigned_to",
        "created_at",
        "status",
        "form_data",
        "customer_id",
        "user_id",
    ):
        assert after.get(key) == before.get(key)
    assert await db.customers.find_one(
        {"_id": ObjectId(profiles[0].id), "status": "active"}
    )
    assert (
        await client.get("/api/v1/customers/me", headers=headers[1])
    ).status_code == 401  # old session stays revoked
    login = await client.post(
        "/api/v1/auth/login",
        json={"mobile": users[1].mobile, "password": "InitialPass1!"},
    )
    assert login.status_code == 200, login.text
    assert (
        await client.get("/api/v1/customers/me", headers=headers[2])
    ).status_code == 200


async def test_eligible_purge_releases_mobile_and_new_owner_customer_has_new_ids(
    context,
):
    client, db, users, headers, profiles = context
    await apps_for(context)
    bid = await bin_account(context)
    assert (
        await client.post(
            f"/api/v1/bin/{bid}/permanent-delete",
            headers=headers[0],
            json={"confirm": True},
        )
    ).status_code == 422
    result = await client.post(
        f"/api/v1/bin/{bid}/permanent-delete",
        headers=headers[0],
        json={"confirm": True, **CONFIRM},
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["mobile_released"] is True
    assert not await db.users.find_one({"_id": ObjectId(users[1].id)})
    assert not await db.customers.find_one({"_id": ObjectId(profiles[0].id)})
    assert await db.applications.count_documents({"user_id": users[1].id}) == 0
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/bin/{bid}/permanent-delete",
            headers=headers[0],
            json={"confirm": True, **CONFIRM},
        )
    ).status_code == 200
    created = await client.post(
        BASE,
        headers=headers[0],
        json={"full_name": "New identity", "mobile": users[1].mobile},
    )
    assert created.status_code == 200, created.text
    fresh = created.json()["data"]
    assert fresh["user_id"] != users[1].id and fresh["customer_id"] != profiles[0].id
    assert fresh["customer_code"] != profiles[0].customer_code
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "registered_customer_purged"}
        )
        == 1
    )
    assert await db.users.find_one({"_id": ObjectId(users[2].id), "is_deleted": False})


async def test_retention_documents_and_cases_are_not_erased(context):
    client, db, users, headers, _ = context
    apps = await apps_for(context)
    doc = {
        "_id": ObjectId(),
        "application_id": apps[0]["id"],
        "is_deleted": False,
        "status": "active",
        "s3_key": "dummy/no-storage-call",
    }
    await db.application_documents.insert_one(doc)
    case = {
        "application_id": apps[1]["id"],
        "user_id": users[1].id,
        "is_deleted": False,
        "current_status": "disbursed",
    }
    await db.application_workflows.insert_one(case)
    bid = await bin_account(context)
    entry = await db.bin_entries.find_one({"_id": ObjectId(bid)})
    assert entry["linked_applications"] == 1 and entry["retained_applications"] == 1
    assert await db.applications.find_one(
        {"_id": ObjectId(apps[1]["id"]), "is_deleted": False}
    )
    assert await db.application_documents.find_one(
        {"_id": doc["_id"], "is_deleted": True}
    )
    result = await client.post(
        f"/api/v1/bin/{bid}/permanent-delete",
        headers=headers[0],
        json={"confirm": True, **CONFIRM},
    )
    assert result.status_code == 422, result.text
    assert await db.users.find_one({"_id": ObjectId(users[1].id)})
    assert await db.application_documents.find_one({"_id": doc["_id"]})
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 200
    assert await db.application_documents.find_one(
        {"_id": doc["_id"], "is_deleted": False, "status": "active"}
    )


async def test_delete_and_restore_audit_failures_roll_back_entire_batch(
    context, monkeypatch
):
    client, db, users, headers, _ = context
    await apps_for(context)
    original = AsyncIOMotorCollection.insert_one

    async def fail(self, *args, **kwargs):
        if self.name == "audit_logs":
            raise RuntimeError("Synthetic audit failure")
        return await original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(RuntimeError, match="Synthetic audit failure"):
            await bin_account(context)
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "is_deleted": False})
    assert (
        await db.applications.count_documents(
            {"user_id": users[1].id, "is_deleted": False}
        )
        == 2
    )
    assert (
        await db.bin_entries.count_documents({"resource_key": "registered_customers"})
        == 0
    )
    bid = await bin_account(context)
    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(RuntimeError, match="Synthetic audit failure"):
            await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "is_deleted": True})
    assert (
        await db.applications.count_documents(
            {"user_id": users[1].id, "is_deleted": True}
        )
        == 2
    )


async def test_existing_request_setting_rejection_and_approval_use_batch(context):
    client, db, users, headers, _ = context
    assert (
        await client.post(
            "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
        )
    ).status_code == 403
    assert (
        await client.put(
            "/api/v1/customer-account-deletion/settings",
            headers=headers[0],
            json={"enabled": True},
        )
    ).status_code == 200
    request = await client.post(
        "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
    )
    assert request.status_code == 200, request.text
    request = request.json()["data"]
    reviewed = await client.post(
        f"/api/v1/customer-account-deletion/requests/{users[1].id}/review",
        headers=headers[0],
        json={
            **CONFIRM,
            "decision": "reject",
            "reason": "Not approved",
            "version": request["version"],
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "is_deleted": False})
    request = (
        await client.post(
            "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
        )
    ).json()["data"]
    reviewed = await client.post(
        f"/api/v1/customer-account-deletion/requests/{users[1].id}/review",
        headers=headers[0],
        json={**CONFIRM, "decision": "approve", "version": request["version"]},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["data"]["bin_entry_id"]
    assert await db.users.find_one(
        {
            "_id": ObjectId(users[1].id),
            "account_deleted_at": None,
            "account_bin_batch": {"$ne": None},
        }
    )
    assert (
        await client.post(
            f"/api/v1/bin/{reviewed.json()['data']['bin_entry_id']}/restore",
            headers=headers[0],
        )
    ).status_code == 200


async def test_complete_pin_activation_individual_delete_bin_restore_purge_and_mobile_re_registration(
    context, monkeypatch
):
    import json

    from app.features.communication import airtel_iq
    from app.features.integrations.airtel_iq import DEFAULTS
    from app.security.encryption import encrypt
    from test_new_customer_registration_flow import ready

    client, db, _, headers, _ = context
    await ensure_auth_indexes(db)
    sent = []

    async def send(body, username, password):
        sent.append(body)
        return 200, None

    monkeypatch.setattr(airtel_iq, "request", send)
    await db.integration_configs.insert_one(
        {
            "provider": "airtel_iq",
            "integration_type": "sms",
            "is_active": True,
            "is_enabled": True,
            "is_deleted": False,
            "config_encrypted": encrypt(
                json.dumps(
                    DEFAULTS
                    | {
                        "customer_id": "dummy",
                        "username": "dummy",
                        "password": "dummy",
                        "contract_confirmed": "true",
                    }
                )
            ),
        }
    )
    mobile = "9800777111"
    created = await client.post(
        BASE,
        headers=headers[0],
        json={"full_name": "Original Owner Customer", "mobile": mobile},
    )
    assert created.status_code == 200, created.text
    old = created.json()["data"]

    async def verify(purpose):
        await db.auth_pin_challenges.update_many(
            {"mobile": mobile},
            {"$set": {"next_send_at": utc_now() - timedelta(seconds=1)}},
        )
        start = await client.post(
            "/api/v1/customer-registration/start"
            if purpose == "REGISTRATION"
            else "/api/v1/auth/pin/start",
            json={"mobile": mobile, "pin": "0472", "confirm_pin": "0472"}
            if purpose == "REGISTRATION"
            else {"mobile": mobile, "purpose": purpose},
        )
        assert start.status_code == 200, start.text
        otp = sent[-1]["message"].split(" is ")[1].split(".")[0]
        result = await client.post(
            "/api/v1/auth/pin/verify",
            json={
                "mobile": mobile,
                "purpose": purpose,
                "challenge_id": start.json()["data"]["challenge_id"],
                "otp": otp,
            },
        )
        assert result.status_code == 200, result.text
        return result.json()["data"]

    initial = await verify("FIRST_TIME_LOGIN")
    activated = await client.post(
        "/api/v1/auth/pin/complete",
        json={
            "authorization": initial["authorization"],
            "pin": "0472",
            "confirm_pin": "0472",
        },
    )
    assert activated.status_code == 200, activated.text
    token = {"Authorization": "Bearer " + activated.json()["data"]["access_token"]}
    products = [
        await _seed_product_and_form(db, product_name="First loan"),
        await _seed_product_and_form(db, product_name="Second loan"),
    ]
    apps = [await accounts.call_start(client, token, product) for product in products]
    single = await client.delete(
        f"/api/v1/bin/applications/{apps[0]['id']}", headers=headers[0]
    )
    assert single.status_code == 200, single.text
    assert (await verify("REGISTRATION"))["next_action"] == "login"
    deleted = await client.post(
        BASE + f"/{old['user_id']}/delete", headers=headers[0], json=CONFIRM
    )
    bid = deleted.json()["data"]["bin_entry_id"]
    assert (await verify("REGISTRATION"))["next_action"] == "login"
    assert (
        await client.post(
            "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "0472"}
        )
    ).status_code == 401
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "0472"}
        )
    ).status_code == 200
    deleted = await client.post(
        BASE + f"/{old['user_id']}/delete", headers=headers[0], json=CONFIRM
    )
    bid = deleted.json()["data"]["bin_entry_id"]
    # Eligible earlier individual application entries are assessed and consumed atomically.
    purged = await client.post(
        f"/api/v1/bin/{bid}/permanent-delete",
        headers=headers[0],
        json={"confirm": True, **CONFIRM},
    )
    assert purged.status_code == 200, purged.text
    proof = await verify("REGISTRATION")
    assert proof["authorization"] and proof.get("next_action") != "login"
    registered = await client.post(
        "/api/v1/customer-registration/complete",
        json={
            "mobile": mobile,
            "pin": "0472",
            "confirm_pin": "0472",
            "authorization": proof["authorization"],
        },
    )
    assert registered.status_code == 200, registered.text
    login = await client.post(
        "/api/v1/auth/pin/login", json={"mobile": mobile, "pin": "0472"}
    )
    assert login.status_code == 200, login.text
    new_uid = login.json()["data"]["user_id"]
    assert new_uid != old["user_id"]
    new_headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    product = await _seed_product_and_form(db, product_name="Fresh registration loan")
    await db.application_form_definitions.update_one(
        {"product_id": product["product_id"]}, {"$set": {"required_documents": []}}
    )
    draft = await ready((client, db, new_headers, product))
    submitted = await client.post(
        f"/api/v1/applications/{draft['id']}/submit", headers=new_headers, json={}
    )
    assert submitted.status_code == 200, submitted.text
    fresh = await db.customers.find_one({"user_id": new_uid})
    assert (
        fresh["customer_code"] != old["customer_code"]
        and str(fresh["_id"]) != old["customer_id"]
    )
    assert await db.applications.count_documents({"user_id": old["user_id"]}) == 0
    assert await db.audit_logs.find_one(
        {
            "event_type": "registered_customer_purged",
            "metadata.customer_user_id": old["user_id"],
        }
    )


async def test_purge_audit_failure_and_integrity_changes_never_partially_erase(
    context, monkeypatch
):
    client, db, users, headers, _ = context
    apps = await apps_for(context)
    bid = await bin_account(context)
    original = AsyncIOMotorCollection.insert_one

    async def fail(self, *args, **kwargs):
        if self.name == "audit_logs":
            raise RuntimeError("Synthetic purge audit failure")
        return await original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(RuntimeError, match="Synthetic purge audit failure"):
            await client.post(
                f"/api/v1/bin/{bid}/permanent-delete",
                headers=headers[0],
                json={"confirm": True, **CONFIRM},
            )
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "is_deleted": True})
    assert await db.applications.count_documents({"user_id": users[1].id}) == 2
    assert await db.bin_entries.find_one({"_id": ObjectId(bid), "purged_at": None})
    await db.applications.update_one(
        {"_id": ObjectId(apps[0]["id"])}, {"$set": {"status": "unexpected"}}
    )
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 409
    assert (
        await client.post(
            f"/api/v1/bin/{bid}/permanent-delete",
            headers=headers[0],
            json={"confirm": True, **CONFIRM},
        )
    ).status_code == 409
    assert await db.users.find_one({"_id": ObjectId(users[1].id)})


async def test_retention_deadline_restore_and_worker_use_same_account_rules(context):
    from app.features.bin.service import BinService

    client, db, users, headers, _ = context
    await apps_for(context, 1)
    bid = await bin_account(context)
    await db.bin_entries.update_one(
        {"_id": ObjectId(bid)}, {"$set": {"purge_at": utc_now() - timedelta(days=1)}}
    )
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 409
    outcome = await BinService(db).purge_expired(utc_now())
    assert outcome["purged"] == 1
    assert not await db.users.find_one({"_id": ObjectId(users[1].id)})


async def test_concurrent_creation_is_unique_and_shared_identity_cannot_be_binned(
    context,
):
    client, db, users, headers, _ = context
    await ensure_auth_indexes(db)
    payload = {"full_name": "Concurrent Owner Add", "mobile": "9800777666"}
    results = await asyncio.gather(
        *(client.post(BASE, headers=headers[0], json=payload) for _ in range(3))
    )
    assert sorted(response.status_code for response in results) == [200, 409, 409], [
        response.text for response in results
    ]
    assert await db.users.count_documents({"mobile": payload["mobile"]}) == 1
    await db.users.update_one(
        {"_id": ObjectId(users[1].id)}, {"$set": {"employee_access": {"enabled": True}}}
    )
    blocked = await client.post(
        BASE + f"/{users[1].id}/delete", headers=headers[0], json=CONFIRM
    )
    assert blocked.status_code == 409
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "is_deleted": False})


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_REGISTERED_CUSTOMERS_BROWSER") != "1",
    reason="Opt-in isolated Chrome",
)
@pytest.mark.parametrize("width", [390, 768, 1366])
async def test_actual_browser(context, mock_redis, width):
    import json
    import os
    from pathlib import Path

    import uvicorn
    from app.features.auth.service import AuthService, RequestContext

    client, db, users, headers, profiles = context
    apps = await apps_for(context)
    old = await client.delete(
        f"/api/v1/bin/applications/{apps[0]['id']}", headers=headers[0]
    )
    assert old.status_code == 200, old.text
    login = await AuthService(db, mock_redis).issue_session(
        user=users[0],
        ctx=RequestContext(ip_address="127.0.0.1", user_agent="registered-browser"),
        login_method="password",
    )
    seed = {
        "width": width,
        "refresh": login.refresh_token,
        "name": profiles[0].full_name,
        "code": profiles[0].customer_code,
        "mobile": users[1].mobile,
    }
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=18821,
            log_level="error",
            lifespan="off",
            timeout_graceful_shutdown=3,
        )
    )
    running = asyncio.create_task(server.serve())
    process = None
    root = Path(__file__).resolve().parents[2]
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/registered-customers-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_REGISTERED_CUSTOMERS_SEED": json.dumps(seed)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 240)
        print(output.decode(errors="replace"), flush=True)
        assert process.returncode == 0, output.decode(errors="replace")
        assert await db.users.find_one(
            {"_id": ObjectId(users[2].id), "is_deleted": False}
        )
        assert not await db.applications.find_one({"_id": ObjectId(apps[0]["id"])})
        fresh = await db.users.find_one({"mobile": "980066" + str(width).zfill(4)})
        assert (
            fresh
            and await db.applications.count_documents({"user_id": str(fresh["_id"])})
            == 0
        )
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await asyncio.wait_for(running, 15)


SCENARIOS = [
    ("zero", [], [], None, False),
    ("no_profile", [], [], None, False),
    ("one_active", ["draft"], [], None, False),
    ("two_active", ["draft", "draft"], [], None, False),
    ("mixed_deleted", ["draft", "draft"], [0], None, False),
    ("all_deleted", ["draft", "draft"], [0, 1], None, False),
    ("draft_submitted", ["draft", "submitted"], [], None, True),
    ("rejected_active", ["rejected", "draft"], [], None, True),
    ("approved_disbursed", ["approved", "disbursed"], [], None, True),
    ("repayment", ["draft"], [], "loan_repayments", True),
    ("kyc", ["draft"], [], "application_documents", True),
    ("historical_batches", ["draft", "draft", "draft"], [0, 1], None, False),
    ("pending_request", [], [], None, False),
    ("restored_batch", ["draft"], [], None, False),
    ("shared_identity", [], [], None, True),
    ("no_email", [], [], None, False),
    ("storage_failure", ["draft"], [], "application_documents", True),
    ("concurrent", ["draft", "draft"], [0], None, False),
]


@pytest.mark.parametrize(
    "scenario,states,deleted,dependency,protected",
    SCENARIOS,
    ids=[s[0] for s in SCENARIOS],
)
async def test_application_aware_decision_matrix(
    context, monkeypatch, scenario, states, deleted, dependency, protected
):
    client, db, users, headers, profiles = context
    if scenario == "no_profile":
        await db.customers.delete_one({"_id": ObjectId(profiles[0].id)})
    if scenario == "no_email":
        await db.customers.update_one(
            {"_id": ObjectId(profiles[0].id)}, {"$unset": {"email": ""}}
        )
    storage_attempts = []
    if scenario == "storage_failure":

        def unavailable_storage():
            storage_attempts.append(True)
            raise RuntimeError("Synthetic storage failure")

        monkeypatch.setattr(
            "app.services.storage.client.get_s3_client", unavailable_storage
        )
    apps = await apps_for(context, len(states))
    for index, status in enumerate(states):
        if status != "draft":
            await db.applications.update_one(
                {"_id": ObjectId(apps[index]["id"])}, {"$set": {"status": "submitted"}}
            )
        if status in ("rejected", "approved", "disbursed"):
            await db.application_workflows.insert_one(
                {
                    "application_id": apps[index]["id"],
                    "current_status": status.upper(),
                    "is_deleted": False,
                }
            )
    previous = []
    for index in deleted:
        result = await client.delete(
            f"/api/v1/bin/applications/{apps[index]['id']}", headers=headers[0]
        )
        assert result.status_code == 200, result.text
        previous.append(
            await db.bin_entries.find_one(
                {"_id": ObjectId(result.json()["data"]["id"])}
            )
        )
    if dependency:
        doc = {"application_id": apps[0]["id"], "is_deleted": False, "status": "active"}
        if dependency == "application_documents":
            doc["s3_key"] = "dummy/retained-kyc"
        dependency_id = (await db[dependency].insert_one(doc)).inserted_id
    if scenario == "pending_request":
        await db.customer_account_deletion_requests.insert_one(
            {"_id": users[1].id, "status": "Pending", "version": 1}
        )
    if scenario == "restored_batch":
        old = await bin_account(context)
        assert (
            await client.post(f"/api/v1/bin/{old}/restore", headers=headers[0])
        ).status_code == 200
    if scenario == "shared_identity":
        await db.employees.insert_one({"user_id": users[1].id, "is_deleted": False})
    preview = await client.get(BASE + f"/{users[1].id}", headers=headers[0])
    assert preview.status_code == 200, preview.text
    data = preview.json()["data"]
    assert data["counts"]["total"] == len(states)
    assert data["counts"]["active"] == len(states) - len(deleted)
    assert data["counts"]["previously_deleted"] == len(deleted)
    assert len(data["applications"]) == len(states)
    for state in ("rejected", "approved", "disbursed"):
        assert data["counts"][state] == states.count(state)
    if not states:
        assert "applications" not in data["warning"].lower()
    if scenario == "shared_identity":
        assert (
            await client.post(
                BASE + f"/{users[1].id}/delete", headers=headers[0], json=CONFIRM
            )
        ).status_code == 409
        assert await db.users.find_one(
            {"_id": ObjectId(users[1].id), "is_deleted": False}
        )
        return
    if scenario == "concurrent":
        results = await asyncio.gather(*(bin_account(context) for _ in range(3)))
        assert len(set(results)) == 1
        bid = results[0]
    else:
        bid = await bin_account(context)
    for old in previous:
        current = await db.bin_entries.find_one({"_id": old["_id"]})
        assert current == old  # no deletion date, actor or restore history rewritten
    assert (
        await client.post(
            BASE,
            headers=headers[0],
            json={"full_name": "Duplicate", "mobile": users[1].mobile},
        )
    ).status_code == 409
    plan = await client.get(
        f"/api/v1/bin/{bid}/account-erasure-preview", headers=headers[0]
    )
    assert plan.status_code == 200, plan.text
    assert plan.json()["data"]["counts"]["total"] == len(states)
    assert plan.json()["data"]["mobile_release_permitted"] is (not protected)
    if dependency:
        assert any(
            str(dependency_id) in reason
            for reason in plan.json()["data"]["protected_records"]
        )
    # Ordinary restore retains earlier deleted apps and reuses original IDs.
    assert (
        await client.post(f"/api/v1/bin/{bid}/restore", headers=headers[0])
    ).status_code == 200
    for index in deleted:
        assert await db.applications.find_one(
            {"_id": ObjectId(apps[index]["id"]), "is_deleted": True}
        )
    bid = await bin_account(context)
    outcome = await client.post(
        f"/api/v1/bin/{bid}/permanent-delete",
        headers=headers[0],
        json={"confirm": True, **CONFIRM},
    )
    if protected:
        assert outcome.status_code == 422, outcome.text
        assert await db.users.find_one({"_id": ObjectId(users[1].id)})
        if dependency:
            assert await db[dependency].find_one({"_id": dependency_id})
        assert await db.applications.count_documents({"user_id": users[1].id}) == len(
            states
        )
    else:
        assert outcome.status_code == 200, outcome.text
        assert outcome.json()["data"]["identity_erased"] is True
        assert outcome.json()["data"]["mobile_released"] is True
        assert outcome.json()["data"]["erased_applications"] == len(states)
        assert await db.applications.count_documents({"user_id": users[1].id}) == 0
        for old in previous:
            current = await db.bin_entries.find_one({"_id": old["_id"]})
            assert current["purged_at"] and current["purged_by_account_batch"] == bid
            assert current["deleted_at"] == old["deleted_at"]
            assert (
                await client.post(
                    f"/api/v1/bin/{old['_id']}/restore", headers=headers[0]
                )
            ).status_code == 409
        added = await client.post(
            BASE,
            headers=headers[0],
            json={"full_name": "Fresh identity", "mobile": users[1].mobile},
        )
        assert added.status_code == 200, added.text
        assert added.json()["data"]["user_id"] != users[1].id
        assert added.json()["data"]["customer_code"] != profiles[0].customer_code
    assert not storage_attempts  # blocked before external storage access
    assert await db.users.find_one({"_id": ObjectId(users[2].id), "is_deleted": False})


async def test_cross_batch_purge_rolls_back_on_audit_failure(context, monkeypatch):
    from app.features.customer import registered_accounts

    client, db, users, headers, _ = context
    apps = await apps_for(context)
    previous = await client.delete(
        f"/api/v1/bin/applications/{apps[0]['id']}", headers=headers[0]
    )
    old_id = previous.json()["data"]["id"]
    bid = await bin_account(context)
    original = registered_accounts.write_audit_log

    async def fail(*args, **kwargs):
        if kwargs.get("event_type") == "registered_customer_purged":
            raise RuntimeError("Synthetic cross-batch audit failure")
        return await original(*args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(registered_accounts, "write_audit_log", fail)
        with pytest.raises(RuntimeError, match="cross-batch"):
            await registered_accounts.purge(db, bid, users[0])
    assert await db.users.find_one({"_id": ObjectId(users[1].id)})
    assert await db.applications.count_documents({"user_id": users[1].id}) == 2
    assert await db.bin_entries.find_one({"_id": ObjectId(old_id), "purged_at": None})
    assert (
        await client.post(
            f"/api/v1/bin/{bid}/permanent-delete",
            headers=headers[0],
            json={"confirm": True, **CONFIRM},
        )
    ).status_code == 200


async def test_individual_restore_racing_account_purge_cannot_orphan_application(
    context,
):
    client, db, users, headers, _ = context
    apps = await apps_for(context, 1)
    previous = await client.delete(
        f"/api/v1/bin/applications/{apps[0]['id']}", headers=headers[0]
    )
    old = previous.json()["data"]["id"]
    bid = await bin_account(context)
    results = await asyncio.gather(
        client.post(f"/api/v1/bin/{old}/restore", headers=headers[0]),
        client.post(
            f"/api/v1/bin/{bid}/permanent-delete",
            headers=headers[0],
            json={"confirm": True, **CONFIRM},
        ),
    )
    assert all(result.status_code in (200, 409, 422) for result in results), [
        r.text for r in results
    ]
    user = await db.users.find_one({"_id": ObjectId(users[1].id)})
    application = await db.applications.find_one({"_id": ObjectId(apps[0]["id"])})
    if not user:
        assert application is None
        assert await db.bin_entries.find_one(
            {"_id": ObjectId(old), "purged_at": {"$ne": None}}
        )
    else:
        assert application is not None
        assert results[1].status_code != 200
    assert await db.users.find_one({"_id": ObjectId(users[2].id), "is_deleted": False})


async def test_retention_worker_does_not_shorten_an_earlier_application_bin_deadline(
    context,
):
    from app.core.exceptions import ConflictError
    from app.features.customer import registered_accounts

    client, db, _, headers, _ = context
    apps = await apps_for(context, 1)
    previous = await client.delete(
        f"/api/v1/bin/applications/{apps[0]['id']}", headers=headers[0]
    )
    old = previous.json()["data"]["id"]
    bid = await bin_account(context)
    await db.bin_entries.update_one(
        {"_id": ObjectId(bid)}, {"$set": {"purge_at": utc_now() - timedelta(days=1)}}
    )
    with pytest.raises(ConflictError, match="retention period"):
        await registered_accounts.purge(db, bid)
    assert await db.bin_entries.find_one({"_id": ObjectId(old), "purged_at": None})
    assert await db.applications.find_one({"_id": ObjectId(apps[0]["id"])})
