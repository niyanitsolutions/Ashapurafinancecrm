"""Real Mongo proof for canonical multi-role employee assignment identity."""

import json

import pytest
import test_auto_assignment_final_rebuild as prior
from app.features.auth.models import User
from app.features.auth.role_context import effective_user
from app.features.leads.assignment_policy import employee_eligibility
from bson import ObjectId

partner_replica_db = prior.partner_replica_db
pin_mongo = prior.pin_mongo
registration = prior.registration
onboarding = prior.onboarding
intake_context = prior.intake_context


async def shared_identity(context, redis, role="customer"):
    service, pool, fresh, document = await prior.named_pool(context, redis)
    db = context[1]
    _employee, user = context[3][0]
    from app.security.password import hash_password

    await db.users.update_one(
        {"_id": ObjectId(user.require_id())},
        {
            "$set": {
                "role": role,
                "password_hash": None,
                "employee_access": {
                    "enabled": True,
                    "password_hash": hash_password("InitialPass1!"),
                    "must_change_password": False,
                },
            }
        },
    )
    await db.employees.update_one(
        {"_id": ObjectId(pool[0])},
        {"$set": {"onboarding.status": "pending_verification"}},
    )
    return service, pool, fresh, document, user.require_id()


async def test_working_employee_session_matches_assignment_identity(
    intake_context, mock_redis
):
    _, pool, _, _, uid = await shared_identity(intake_context, mock_redis)
    client, db, _, _, _headers, _, _ = intake_context
    user = User.model_validate(await db.users.find_one({"_id": ObjectId(uid)}))
    effective = await effective_user(db, user, "employee")
    assert effective.role == "employee" and effective.require_id() == uid
    response = await client.post(
        "/api/v1/auth/login",
        json={
            "mobile": user.mobile,
            "password": "InitialPass1!",
            "login_role": "employee",
        },
    )
    assert response.status_code == 200, response.text
    token = response.json()["data"]["access_token"]
    profile = await client.get(
        "/api/v1/auth/profile", headers={"Authorization": "Bearer " + token}
    )
    assert profile.status_code == 200, profile.text
    assert profile.json()["data"]["role"] == "employee"
    assert profile.json()["data"]["user_id"] == uid
    decisions = await employee_eligibility(
        db, pool, {"product_category": "loan", "stage": "fresh"}, "leads"
    )
    print(
        "IDENTITY_BASELINE",
        json.dumps(
            {
                "employee_id": pool[0],
                "user_id": uid,
                "stored_role": user.role,
                "authenticated_role": effective.role,
                "decision": decisions[0],
                "comparison": decisions,
            }
        ),
        flush=True,
    )
    assert decisions[0]["eligible"], decisions[0]


@pytest.mark.parametrize(
    "failure,reason",
    [
        ("missing_link", "login_not_linked"),
        ("disabled_account", "login_unavailable"),
        ("disabled_employee_access", "employee_access_disabled"),
        ("inactive", "employee_inactive"),
        ("ambiguous_link", "employee_identity_conflict"),
        ("wrong_id", "login_not_linked"),
        ("customer_view", "customer_view_required"),
        ("fresh", "fresh_view_required"),
        ("document_collection", "document_collection_view_required"),
        ("product", "product_module_view_required"),
        ("scope", "product_module_view_required"),
        ("department", "product_module_view_required"),
        ("wrong_role", "employee_role_unavailable"),
    ],
)
async def test_specific_reasons_match_status_and_persisted_skip(
    intake_context, mock_redis, failure, reason
):
    from app.features.access_control.models import Permission, RolePermission

    _, pool, fresh, document, uid = await shared_identity(intake_context, mock_redis)
    client, db, _, _, headers, _, _ = intake_context
    target = {"_id": ObjectId(pool[0])}
    if failure in {"missing_link", "wrong_id"}:
        await db.employees.update_one(
            target,
            {"$set": {"user_id": str(ObjectId()) if failure == "wrong_id" else ""}},
        )
    elif failure == "disabled_account":
        await db.users.update_one(
            {"_id": ObjectId(uid)}, {"$set": {"status": "disabled"}}
        )
    elif failure == "disabled_employee_access":
        await db.users.update_one(
            {"_id": ObjectId(uid)}, {"$set": {"employee_access.enabled": False}}
        )
    elif failure == "wrong_role":
        await db.users.update_one({"_id": ObjectId(uid)}, {"$set": {"role": "owner"}})
    elif failure == "inactive":
        await db.employees.update_one(target, {"$set": {"status": "inactive"}})
    elif failure == "ambiguous_link":
        clone = await db.employees.find_one(target)
        clone.pop("_id")
        clone["employee_code"] = "AMBIGUOUS-DUMMY"
        clone["email"] = "ambiguous@example.invalid"
        await db.employees.insert_one(clone)
    elif failure == "customer_view":
        await prior.block_customer_view(db, pool[0])
    else:
        role = await db.employee_roles.find_one({"employee_id": pool[0]})
        if failure in {"fresh", "document_collection"}:
            permission = Permission(
                module="leads",
                resource=f"leads.{failure}",
                parent_resource="leads",
                node_type="tab",
                actions=["view"],
            )
            pid = str(
                (
                    await db.permissions.insert_one(
                        permission.model_dump(exclude={"id"})
                    )
                ).inserted_id
            )
            await db.role_permissions.insert_one(
                RolePermission(
                    role_id=role["role_id"], permission_id=pid, denied_actions=["view"]
                ).model_dump(exclude={"id"})
            )
        else:
            p = await db.permissions.find_one(
                {
                    "module": "loan_management",
                    "resource": "applications",
                    "is_deleted": False,
                }
            )
            change = (
                {"granted_actions": [], "denied_actions": ["view"]}
                if failure == "product"
                else {
                    "department_ids" if failure == "department" else "branch_ids": [
                        str(ObjectId())
                    ]
                }
            )
            await db.role_permissions.update_one(
                {"role_id": role["role_id"], "permission_id": str(p["_id"])},
                {"$set": change},
            )
    snapshots = {
        name: await db[name].find({}).to_list(None)
        for name in ["employees", "users", "employee_roles", "role_permissions"]
    }
    status = (
        await client.get("/api/v1/leads/auto-assignment/status", headers=headers)
    ).json()["data"]
    collection = "leads" if failure == "fresh" else "applications"
    stream = "fresh_leads" if collection == "leads" else "document_collection"
    decision = status["streams"][stream]["employees"][0]
    assert reason in decision["reasons"], decision
    assert "employee_login_required" not in decision["reasons"]
    assert status["streams"][stream]["next_employee_id"] == pool[1]
    if failure == "fresh":
        assert status["streams"]["document_collection"]["employees"][0]["eligible"]
    if failure in {"document_collection", "customer_view"}:
        assert status["streams"]["fresh_leads"]["employees"][0]["eligible"]
    created = await (fresh(0) if collection == "leads" else document(0))
    stored = await db[collection].find_one({"_id": ObjectId(created["id"])})
    assert stored["assigned_to"] == pool[1]
    assert stored["assignment_decision"]["skipped"][0] == decision
    for name, before in snapshots.items():
        # Actual application creation adds an unrelated dummy customer identity.
        assert (
            await db[name]
            .find({"_id": {"$in": [r["_id"] for r in before]}})
            .to_list(None)
            == before
        )


@pytest.mark.parametrize("role", ["customer", "referral_partner"])
async def test_shared_identity_seven_each_interleaved_then_concurrent_and_replay(
    intake_context, mock_redis, role
):
    import asyncio

    service, pool, fresh, document, uid = await shared_identity(
        intake_context, mock_redis, role
    )
    db = intake_context[1]
    grants = {
        name: await db[name].find({}).to_list(None)
        for name in ["permissions", "roles", "employee_roles", "role_permissions"]
    }
    for i in range(7):
        await fresh(i)
        assert (await service.settings())["document_collection_sequence"] == i
        await document(i)
    first = await prior.previous.verify_records(intake_context, pool, 7, 7)
    print(
        "SHARED_IDENTITY_ROTATIONS",
        json.dumps(
            {
                "primary_role": role,
                "employee_id": pool[0],
                "user_id": uid,
                "pool": pool,
                "records": {
                    name: [
                        {
                            "id": str(r["_id"]),
                            "employee_id": r["assigned_to"],
                            "sequence": r["assignment_sequence"],
                            "receipt": r["assignment_rotation_operation"],
                        }
                        for r in rows
                    ]
                    for name, rows in first.items()
                },
            }
        ),
        flush=True,
    )
    await asyncio.gather(*[call(i) for i in range(7, 14) for call in [fresh, document]])
    await prior.previous.verify_records(intake_context, pool, 14, 14)
    before = await service.settings()
    repeated = await asyncio.gather(*[document(0) for _ in range(8)])
    assert len({r["id"] for r in repeated}) == 1
    assert await service.settings() == before
    for name, rows in first.items():
        for row in rows:
            assert await db[name].find_one({"_id": row["_id"]}) == row
    for name, before in grants.items():
        assert await db[name].find({}).to_list(None) == before


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_EMPLOYEE_IDENTITY_BROWSER") != "1",
    reason="Opt-in actual identity Owner browser",
)
async def test_shared_identity_owner_browser(intake_context, mock_redis, monkeypatch):
    # Reuse the real browser journey and its exact Mongo ownership/receipt postconditions.
    original = prior.named_pool

    async def seed(context, redis, count=2):
        result = await original(context, redis, count)
        db = context[1]
        employee, user = context[3][0]
        from app.security.password import hash_password

        await db.users.update_one(
            {"_id": ObjectId(user.require_id())},
            {
                "$set": {
                    "role": "customer",
                    "password_hash": None,
                    "employee_access": {
                        "enabled": True,
                        "password_hash": hash_password("InitialPass1!"),
                        "must_change_password": False,
                    },
                }
            },
        )
        await db.employees.update_one(
            {"_id": ObjectId(employee.require_id())},
            {"$set": {"onboarding.status": "pending_verification"}},
        )
        return result

    monkeypatch.setattr(prior, "named_pool", seed)
    await prior.test_final_owner_browser_and_persisted_sources(
        intake_context, mock_redis
    )
