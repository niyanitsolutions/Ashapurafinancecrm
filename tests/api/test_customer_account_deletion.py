"""Customer closure and portal start regression on disposable real MongoDB only."""

import asyncio
from uuid import uuid4

import pytest
import test_partner_account_creation_mongo as replica
from app.config.database import get_database
from app.features.auth.models import User
from app.features.auth.service import AuthService, RequestContext
from app.features.customer.indexes import ensure_customer_indexes
from app.features.customer.models import Customer
from app.security.password import hash_password
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorCollection
from test_customer import _seed_product_and_form, _seed_workflow_definitions

partner_replica_db = replica.partner_replica_db
BASE = "/api/v1/customer-account-deletion"
CONFIRM = {"confirmation": "DELETE", "reason": "Synthetic test request"}


@pytest.fixture
async def context(client, partner_replica_db, mock_redis):
    db = partner_replica_db
    client._transport.app.dependency_overrides[get_database] = lambda: db
    await ensure_customer_indexes(db)
    await db.company_settings.create_index("singleton_key", unique=True)
    await _seed_workflow_definitions(db)
    users, headers, customers = [], [], []
    for i, role in enumerate(
        ["owner", "customer", "customer", "employee", "referral_partner"]
    ):
        user = User(
            mobile=f"980045600{i}",
            role=role,
            password_hash=hash_password("InitialPass1!"),
        )
        user.id = str(
            (await db.users.insert_one(user.model_dump(exclude={"id"}))).inserted_id
        )
        users.append(user)
        token = await AuthService(db, mock_redis).issue_session(
            user=user,
            ctx=RequestContext(ip_address="127.0.0.1", user_agent="isolated-test"),
            login_method="password",
        )
        headers.append({"Authorization": "Bearer " + token.access_token})
        if role == "customer":
            profile = Customer(
                customer_code=f"TEST-CUSTOMER-{i}",
                full_name=f"Dummy Customer {i}",
                mobile=user.mobile,
                user_id=user.id,
            )
            profile.id = str(
                (
                    await db.customers.insert_one(profile.model_dump(exclude={"id"}))
                ).inserted_id
            )
            customers.append(profile)
    return client, db, users, headers, customers


async def call_start(client, headers, product):
    response = await client.post(
        "/api/v1/applications",
        headers=headers,
        json={
            "resume_draft": True,
            "product_category": "loan",
            "product_id": product["product_id"],
            "request_key": str(uuid4()),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def test_all_ten_products_customer_scope_draft_resume_and_tombstone_recovery(
    context,
):
    client, db, users, headers, profiles = context
    # Reproduce the exact deterministic-key conflict for an onboarding account.
    await db.customers.delete_one({"_id": ObjectId(profiles[0].id)})
    await db.users.update_one(
        {"_id": ObjectId(users[1].id)},
        {"$set": {"registration_method": "mobile_pin", "is_mobile_verified": True}},
    )
    products = []
    for name in [
        "Personal Loan",
        "Business Loan",
        "Property Loan",
        "Home Loan",
        "Used Bike Loan",
        "Used Car Loan",
        "New Car Loan",
        "Machinery Loan",
        "FD Based Credit Card",
        "Education Loan",
    ]:
        product = await _seed_product_and_form(db, product_name=name)
        products.append(product)
        first = await call_start(client, headers[1], product)
        second = await call_start(client, headers[2], product)
        assert first["id"] != second["id"]
        assert first["product_id"] == second["product_id"] == product["product_id"]
        assert first["form_definition_id"] == second["form_definition_id"]
        assert (await call_start(client, headers[1], product))["id"] == first["id"]
        forbidden = await client.get(
            f"/api/v1/applications/{first['id']}", headers=headers[2]
        )
        assert forbidden.status_code in (403, 404)
        # Exercise the existing form save, synthetic upload and submission pipeline
        # for every configured product, with storage stubbed by the test fixture.
        url = f"/api/v1/applications/{second['id']}"
        saved = await client.patch(
            url, headers=headers[2], json={"form_data": {"loan_amount": 50000}}
        )
        assert saved.status_code == 200, saved.text
        upload = await client.post(
            url + "/documents/upload-url",
            headers=headers[2],
            json={
                "document_type_id": product["document_type_id"],
                "file_name": "dummy.pdf",
            },
        )
        assert upload.status_code == 200, upload.text
        document = await client.post(
            url + "/documents",
            headers=headers[2],
            json={
                "document_type_id": product["document_type_id"],
                "file_name": "dummy.pdf",
                "s3_key": upload.json()["data"]["s3_key"],
            },
        )
        assert document.status_code == 200, document.text
        submitted = await client.post(url + "/submit", headers=headers[2], json={})
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["data"]["status"] == "submitted"
    product = products[0]
    original = await call_start(client, headers[1], product)
    # Dummy soft-deletion only: keep the original row and unique creation key.
    await db.applications.update_one(
        {"_id": ObjectId(original["id"])},
        {"$set": {"is_deleted": True, "status": "deleted"}},
    )
    replacements = await asyncio.gather(
        *(call_start(client, headers[1], product) for _ in range(6))
    )
    assert len({row["id"] for row in replacements}) == 1
    assert replacements[0]["id"] != original["id"]
    assert (
        await db.applications.count_documents(
            {
                "user_id": users[1].id,
                "product_id": product["product_id"],
                "is_deleted": False,
            }
        )
        == 1
    )
    assert await db.applications.find_one(
        {"_id": ObjectId(original["id"]), "is_deleted": True}
    )
    assert (
        await client.get("/api/v1/customers/me", headers=headers[2])
    ).status_code == 200
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "status": "active"})


async def test_settings_default_off_ownership_confirmation_and_nonowners(context):
    client, _db, users, headers, _ = context
    assert (await client.get(BASE + "/settings", headers=headers[0])).json()[
        "data"
    ] == {"enabled": False}
    assert (
        await client.post(
            "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
        )
    ).status_code == 403
    for h in headers[1:]:
        assert (
            await client.put(BASE + "/settings", headers=h, json={"enabled": True})
        ).status_code == 403
        assert (await client.get(BASE + "/requests", headers=h)).status_code == 403
        assert (
            await client.get(BASE + f"/accounts/{users[1].id}", headers=h)
        ).status_code == 403
        assert (
            await client.post(
                BASE + f"/accounts/{users[1].id}", headers=h, json=CONFIRM
            )
        ).status_code == 403
    assert (
        await client.put(
            BASE + "/settings", headers=headers[0], json={"enabled": "true"}
        )
    ).status_code == 422
    assert (
        await client.post(
            BASE + f"/accounts/{users[1].id}", headers=headers[0], json={}
        )
    ).status_code == 422
    await client.put(BASE + "/settings", headers=headers[0], json={"enabled": True})
    bad = await client.post(
        "/api/v1/me/account-deletion",
        headers=headers[1],
        json=CONFIRM | {"user_id": users[2].id},
    )
    assert bad.status_code == 422
    result = await client.post(
        "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["user_id"] == users[1].id
    other = (
        await client.get("/api/v1/me/account-deletion", headers=headers[2])
    ).json()["data"]
    assert other["request"] is None
    assert (
        await client.post(
            BASE + f"/requests/{users[1].id}/review",
            headers=headers[1],
            json=CONFIRM | {"decision": "approve", "version": 1},
        )
    ).status_code == 403


async def test_concurrent_requests_rejection_resubmission_approval_and_retention(
    context,
):
    client, db, users, headers, profiles = context
    await client.put(BASE + "/settings", headers=headers[0], json={"enabled": True})
    responses = await asyncio.gather(
        *(
            client.post("/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM)
            for _ in range(5)
        )
    )
    assert all(response.status_code == 200 for response in responses), [
        r.text for r in responses
    ]
    assert await db.customer_account_deletion_requests.count_documents({}) == 1
    listing = (await client.get(BASE + "/requests", headers=headers[0])).json()["data"]
    assert listing["total"] == 1
    request = listing["items"][0]
    url = BASE + f"/requests/{users[1].id}/review"
    assert (
        await client.post(
            url,
            headers=headers[0],
            json=CONFIRM
            | {"decision": "reject", "version": request["version"], "reason": ""},
        )
    ).status_code == 422
    rejected = await client.post(
        url,
        headers=headers[0],
        json=CONFIRM
        | {
            "decision": "reject",
            "version": request["version"],
            "reason": "Retention review requested",
        },
    )
    assert rejected.status_code == 200, rejected.text
    assert (
        await client.get("/api/v1/customers/me", headers=headers[1])
    ).status_code == 200
    request = (
        await client.post(
            "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
        )
    ).json()["data"]
    assert request["version"] == 3 and len(request["history"]) == 3
    linked = {
        "customer_id": profiles[0].id,
        "user_id": users[1].id,
        "amount": 75000,
        "is_deleted": False,
    }
    retained = {}
    for collection in (
        "applications",
        "application_documents",
        "application_workflows",
        "invoices",
        "payments",
        "loan_disbursements",
        "messages",
        "customer_kyc_documents",
    ):
        row = linked | {"_id": ObjectId(), "application_id": "dummy-app"}
        await db[collection].insert_one(row)
        retained[collection] = row
    preview = await client.get(BASE + f"/accounts/{users[1].id}", headers=headers[0])
    assert (
        preview.status_code == 200
        and preview.json()["data"]["retained_counts"]["payments"] == 1
    )
    approved = await client.post(
        url,
        headers=headers[0],
        json=CONFIRM | {"decision": "approve", "version": request["version"]},
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["data"]["status"] == "Completed"
    for collection, row in retained.items():
        assert await db[collection].find_one({"_id": row["_id"]}) == row
    user = await db.users.find_one({"_id": ObjectId(users[1].id)})
    assert (
        user["status"] == "disabled"
        and user["password_hash"]
        and user.get("account_deleted_at") is None
        and user["account_bin_batch"]
        and user["is_deleted"]
    )
    assert (
        await db.sessions.count_documents({"user_id": users[1].id, "status": "active"})
        == 0
    )
    assert (
        await client.get("/api/v1/customers/me", headers=headers[1])
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"mobile": users[1].mobile, "password": "InitialPass1!"},
        )
    ).status_code == 401
    assert (
        await client.post(
            "/api/v1/applications",
            headers=headers[1],
            json={"product_category": "loan", "product_id": str(ObjectId())},
        )
    ).status_code == 401
    assert (
        await client.get("/api/v1/customers/me", headers=headers[2])
    ).status_code == 200
    assert (
        await client.post(
            url,
            headers=headers[0],
            json=CONFIRM | {"decision": "approve", "version": request["version"]},
        )
    ).status_code == 409
    assert (
        (
            await client.post(
                BASE + f"/accounts/{users[1].id}", headers=headers[0], json=CONFIRM
            )
        ).status_code
        == 404
    )  # Recoverable Bin is separate from irreversible account closure.
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "registered_customer_moved_to_bin"}
        )
        == 1
    )
    assert (
        await db.notifications.count_documents(
            {
                "recipient_user_id": users[1].id,
                "notification_type": "customer_account_deletion",
            }
        )
        == 2
    )
    active_list = await client.get("/api/v1/customers", headers=headers[0])
    assert active_list.status_code == 200 and profiles[0].id not in [
        c["id"] for c in active_list.json()["data"]
    ]
    assert (
        await client.get(f"/api/v1/customers/{profiles[0].id}", headers=headers[0])
    ).status_code == 200


async def test_direct_owner_closure_setting_off_and_audit_failure_rolls_back(
    context, monkeypatch
):
    client, db, users, headers, profiles = context
    original = AsyncIOMotorCollection.insert_one

    async def fail_audit(self, *args, **kwargs):
        if self.name == "audit_logs":
            raise RuntimeError("Synthetic audit failure")
        return await original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail_audit)
        # The test client's ASGI transport deliberately propagates server exceptions.
        with pytest.raises(RuntimeError, match="Synthetic audit failure"):
            await client.post(
                BASE + f"/accounts/{users[1].id}", headers=headers[0], json=CONFIRM
            )
    assert await db.users.find_one(
        {"_id": ObjectId(users[1].id), "status": "active", "account_deleted_at": None}
    )
    assert await db.customers.find_one(
        {"_id": ObjectId(profiles[0].id), "status": "active"}
    )
    assert (
        await db.sessions.count_documents({"user_id": users[1].id, "status": "active"})
        == 1
    )
    result = await client.post(
        BASE + f"/accounts/{users[1].id}", headers=headers[0], json=CONFIRM
    )
    assert result.status_code == 200, result.text
    assert result.json()["data"]["account_deleted"] is True
    assert (
        await db.audit_logs.count_documents({"event_type": "customer_account_deleted"})
        == 1
    )


async def test_shared_customer_employee_identity_is_never_disabled(context):
    client, db, users, headers, _ = context
    await db.users.update_one(
        {"_id": ObjectId(users[1].id)}, {"$set": {"employee_access": {"enabled": True}}}
    )
    response = await client.post(
        BASE + f"/accounts/{users[1].id}", headers=headers[0], json=CONFIRM
    )
    assert response.status_code == 409
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "status": "active"})
    assert await db.audit_logs.find_one(
        {
            "event_type": "customer_account_deletion_failed",
            "metadata.customer_user_id": users[1].id,
        }
    )
    await client.put(BASE + "/settings", headers=headers[0], json={"enabled": True})
    requested = await client.post(
        "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
    )
    assert requested.status_code == 200, requested.text
    preview = await client.get(BASE + f"/accounts/{users[1].id}", headers=headers[0])
    assert (
        preview.status_code == 200 and preview.json()["data"]["closure_blocked_reason"]
    )
    rejected = await client.post(
        BASE + f"/requests/{users[1].id}/review",
        headers=headers[0],
        json=CONFIRM
        | {"decision": "reject", "version": requested.json()["data"]["version"]},
    )
    assert rejected.status_code == 200, rejected.text


async def test_individual_application_purge_preserves_customer_and_other_applications(
    context,
):
    client, db, users, headers, _ = context
    applications = []
    for name in ("Personal Loan", "Business Loan", "Home Loan"):
        applications.append(
            await call_start(
                client, headers[1], await _seed_product_and_form(db, product_name=name)
            )
        )
    selected = applications[1]["id"]
    removed = await client.delete(
        f"/api/v1/bin/applications/{selected}", headers=headers[0]
    )
    assert removed.status_code == 200, removed.text
    entry = removed.json()["data"]["id"]
    result = await client.post(
        f"/api/v1/bin/{entry}/permanent-delete",
        headers=headers[0],
        json={"confirm": True},
    )
    assert result.status_code == 200, result.text
    assert await db.applications.find_one({"_id": ObjectId(selected)}) is None
    assert await db.applications.count_documents({"user_id": users[1].id}) == 2
    assert (
        await client.get("/api/v1/customers/me", headers=headers[1])
    ).status_code == 200
    login = await client.post(
        "/api/v1/auth/login",
        json={"mobile": users[1].mobile, "password": "InitialPass1!"},
    )
    assert login.status_code == 200, login.text


async def test_concurrent_owner_decisions_have_one_winner_and_keep_history(context):
    client, db, users, headers, _ = context
    await client.put(BASE + "/settings", headers=headers[0], json={"enabled": True})
    request = (
        await client.post(
            "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
        )
    ).json()["data"]
    url = BASE + f"/requests/{users[1].id}/review"
    responses = await asyncio.gather(
        *(
            client.post(
                url,
                headers=headers[0],
                json=CONFIRM | {"decision": decision, "version": request["version"]},
            )
            for decision in ("approve", "reject")
        )
    )
    assert sorted(response.status_code for response in responses) == [200, 409]
    final = await db.customer_account_deletion_requests.find_one({"_id": users[1].id})
    assert final["version"] == 2 and len(final["history"]) == 2
    user = await db.users.find_one({"_id": ObjectId(users[1].id)})
    assert user["status"] == (
        "disabled" if final["status"] == "Completed" else "active"
    )


async def test_approval_failure_is_retryable_with_original_version(
    context, monkeypatch
):
    client, db, users, headers, _ = context
    await client.put(BASE + "/settings", headers=headers[0], json={"enabled": True})
    request = (
        await client.post(
            "/api/v1/me/account-deletion", headers=headers[1], json=CONFIRM
        )
    ).json()["data"]
    url = BASE + f"/requests/{users[1].id}/review"
    original = AsyncIOMotorCollection.insert_one

    async def fail_notification(self, *args, **kwargs):
        if self.name == "notifications":
            raise RuntimeError("Synthetic notification failure")
        return await original(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail_notification)
        with pytest.raises(RuntimeError, match="Synthetic notification failure"):
            await client.post(
                url,
                headers=headers[0],
                json=CONFIRM | {"decision": "approve", "version": request["version"]},
            )
    assert await db.users.find_one({"_id": ObjectId(users[1].id), "status": "active"})
    assert await db.customer_account_deletion_requests.find_one(
        {"_id": users[1].id, "status": "Pending", "version": request["version"]}
    )
    retry = await client.post(
        url,
        headers=headers[0],
        json=CONFIRM | {"decision": "approve", "version": request["version"]},
    )
    assert retry.status_code == 200, retry.text
    assert (
        await db.audit_logs.count_documents(
            {"event_type": "registered_customer_moved_to_bin"}
        )
        == 1
    )


async def test_additive_indexes_and_existing_company_setting_are_preserved(context):
    client, db, _, headers, _ = context
    await db.company_settings.insert_one(
        {
            "singleton_key": "default",
            "company_name": "Existing company",
            "invoice_config": {"kept": True},
            "is_deleted": False,
        }
    )
    await ensure_customer_indexes(db)
    await ensure_customer_indexes(db)
    assert (await client.get(BASE + "/settings", headers=headers[0])).json()[
        "data"
    ] == {"enabled": False}
    await client.put(BASE + "/settings", headers=headers[0], json={"enabled": True})
    settings = await db.company_settings.find_one({"singleton_key": "default"})
    assert settings["company_name"] == "Existing company" and settings[
        "invoice_config"
    ] == {"kept": True}
    assert settings["allow_customer_deletion_requests"] is True
    indexes = await db.customer_account_deletion_requests.index_information()
    assert indexes["_id_"]["key"] == [("_id", 1)]
    assert "account_deletion_review_queue" in indexes


async def test_old_otp_password_reset_tickets_cannot_reactivate_closed_identity(
    context,
):
    from app.security.jwt import create_otp_verified_token

    client, db, users, headers, _ = context
    tickets = [
        create_otp_verified_token(
            users[1].mobile, claims={"purpose": purpose, "jti": str(uuid4())}
        )
        for purpose in ("signup", "forgot_password")
    ]
    result = await client.post(
        BASE + f"/accounts/{users[1].id}", headers=headers[0], json=CONFIRM
    )
    assert result.status_code == 200, result.text
    for ticket in tickets:
        reset = await client.post(
            "/api/v1/auth/reset-password",
            json={"otp_verified_token": ticket, "new_password": "ChangedPass1!"},
        )
        assert reset.status_code in (400, 401, 403), reset.text
        row = await db.users.find_one({"_id": ObjectId(users[1].id)})
        assert row["status"] == "disabled" and "password_hash" not in row
        assert row["is_deleted"] is True
    assert (
        await client.post(
            "/api/v1/auth/login",
            json={"mobile": users[1].mobile, "password": "ChangedPass1!"},
        )
    ).status_code == 401


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_CUSTOMER_DELETION_BROWSER") != "1",
    reason="Opt-in local Chrome journey",
)
@pytest.mark.parametrize("width", [390, 768, 1366])
async def test_actual_browser(context, mock_redis, width):
    import json
    import os
    from pathlib import Path

    import uvicorn
    from app.security.pin import hash_pin

    client, db, users, _, profiles = context
    await db.users.update_one(
        {"_id": ObjectId(users[1].id)},
        {"$set": {"pin_hash": hash_pin("0472"), "is_mobile_verified": True}},
    )
    products = []
    for name in [
        "Personal Loan",
        "Business Loan",
        "Property Loan",
        "Home Loan",
        "Used Bike Loan",
        "Used Car Loan",
        "New Car Loan",
        "Machinery Loan",
        "FD Based Credit Card",
        "Education Loan",
    ]:
        product = await _seed_product_and_form(db, product_name=name)
        products.append({"id": product["product_id"], "name": name})
    pending = User(mobile="9800456099", role="customer", is_mobile_verified=True)
    pending.id = str(
        (
            await db.users.insert_one(
                pending.model_dump(exclude={"id"})
                | {"registration_method": "mobile_pin"}
            )
        ).inserted_id
    )
    tokens = []
    for user in [*users[:2], pending]:
        result = await AuthService(db, mock_redis).issue_session(
            user=user,
            ctx=RequestContext(ip_address="127.0.0.1", user_agent="browser-fixture"),
            login_method="password",
        )
        tokens.append(result.refresh_token)
    seed = {
        "tokens": tokens,
        "width": width,
        "products": products,
        "mobile": users[1].mobile,
        "otherCustomerId": profiles[1].id,
    }
    root = Path(__file__).resolve().parents[2]
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=18811,
            log_level="error",
            lifespan="off",
            timeout_graceful_shutdown=3,
        )
    )
    running = asyncio.create_task(server.serve())
    process = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/customer-account-deletion-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_CUSTOMER_DELETION_SEED": json.dumps(seed)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 240)
        print(output.decode(errors="replace"), flush=True)
        assert process.returncode == 0, output.decode(errors="replace")
        assert await db.users.find_one(
            {"_id": ObjectId(users[1].id), "status": "disabled"}
        )
        assert await db.users.find_one(
            {"_id": ObjectId(users[2].id), "status": "active"}
        )
        assert await db.applications.count_documents({"user_id": users[1].id}) == 10
        assert (
            await db.customer_account_deletion_requests.count_documents(
                {"status": "Completed"}
            )
            == 1
        )
        assert (
            await db.customer_account_deletion_requests.count_documents(
                {"_id": pending.id, "status": "Pending"}
            )
            == 1
        )
        assert await db.customers.count_documents({"user_id": pending.id}) == 0
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await asyncio.wait_for(running, 15)
