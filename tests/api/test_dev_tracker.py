"""Dev Tracker integrity on an owned disposable real MongoDB replica set."""

import asyncio
import io
from uuid import uuid4

import pytest
import test_partner_account_creation_mongo as replica
from app.config.database import get_database
from app.features.access_control.models import EmployeeRole, Role, RolePermission
from app.features.auth.models import User
from app.features.auth.service import AuthService, RequestContext
from app.features.dev_tracker.catalog import install
from app.features.dev_tracker.schemas import STAGES, overall
from app.features.employee.models import Employee
from app.features.owner.models import OwnerProfile
from app.security.password import hash_password
from app.utils.datetime import utc_now
from bson import ObjectId
from openpyxl import load_workbook

partner_replica_db = replica.partner_replica_db
BASE = "/api/v1/dev-tracker"


@pytest.fixture
async def tracker_context(client, partner_replica_db, mock_redis):
    db = partner_replica_db
    await install(db)
    client._transport.app.dependency_overrides[get_database] = lambda: db
    users = []
    headers = []
    employees = []
    for index, role in enumerate(
        ["owner", "employee", "employee", "employee", "customer"]
    ):
        user = User(
            mobile=f"980088000{index}",
            role=role,
            password_hash=hash_password("InitialPass1!"),
        )
        user.id = str(
            (await db.users.insert_one(user.model_dump(exclude={"id"}))).inserted_id
        )
        users.append(user)
        if role == "owner":
            await db.owner_profiles.insert_one(
                OwnerProfile(
                    user_id=user.id,
                    full_name="Dev Tracker Owner",
                    mobile=user.mobile,
                    email="tracker-owner@example.test",
                ).model_dump(exclude={"id"})
            )
        if role == "employee":
            employee = Employee(
                user_id=user.id,
                employee_code=f"DEV-{index}",
                first_name="Dummy",
                last_name=str(index),
                display_name=f"Developer {index}",
                mobile=user.mobile,
                email=f"dev{index}@example.test",
                department_id=str(ObjectId()),
                designation_id=str(ObjectId()),
                branch_id=str(ObjectId()),
                joining_date=utc_now(),
                employment_type="full_time",
            )
            employee.id = str(
                (
                    await db.employees.insert_one(employee.model_dump(exclude={"id"}))
                ).inserted_id
            )
            employees.append(employee)
        session = await AuthService(db, mock_redis).issue_session(
            user=user,
            ctx=RequestContext(ip_address="127.0.0.1", user_agent="dev-tracker-test"),
            login_method="password",
        )
        headers.append({"Authorization": "Bearer " + session.access_token})

    async def grant(index, resources):
        role = Role(name=f"Synthetic Dev {uuid4()}")
        rid = str(
            (await db.roles.insert_one(role.model_dump(exclude={"id"}))).inserted_id
        )
        await db.employee_roles.insert_one(
            EmployeeRole(employee_id=employees[index - 1].id, role_id=rid).model_dump(
                exclude={"id"}
            )
        )
        for resource, actions in resources.items():
            permission = await db.permissions.find_one(
                {"module": "dev_tracker", "resource": resource}
            )
            await db.role_permissions.insert_one(
                RolePermission(
                    role_id=rid,
                    permission_id=str(permission["_id"]),
                    granted_actions=actions,
                ).model_dump(exclude={"id"})
            )

    await grant(
        1,
        {
            "tasks": ["view", "create", "edit", "export"],
            "development": ["edit"],
            "unit_testing": ["edit"],
            "comments": ["create"],
        },
    )
    await grant(
        2,
        {"tasks": ["view"], "developer_approval": ["approve"], "comments": ["create"]},
    )
    return client, db, users, headers, grant


async def create(context, **changes):
    client, _, _, headers, _ = context
    response = await client.post(
        BASE,
        headers=headers[0],
        json={
            "name": "Customer Portal Development",
            "request_key": str(uuid4()),
            **changes,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["data"]


async def update(context, task, stage_type, index=0, **changes):
    client, _, _, headers, _ = context
    stage = next(row for row in task["stages"] if row["type"] == stage_type)
    response = await client.patch(
        f"{BASE}/{task['id']}/stages/{stage_type}",
        headers=headers[index],
        json={
            "status": stage["status"],
            "due_date": stage["due_date"][:10] if stage["due_date"] else None,
            "completed_date": stage["completed_date"][:10]
            if stage["completed_date"]
            else None,
            "responsible_id": stage["responsible_id"],
            "version": stage["version"],
            **changes,
        },
    )
    return response


async def test_create_defaults_validation_idempotence_and_catalog(tracker_context):
    client, db, _, headers, _ = tracker_context
    before = await db.role_permissions.find({}).to_list(None)
    await install(db)
    assert await db.role_permissions.find({}).to_list(None) == before
    key = str(uuid4())
    task = await create(tracker_context, request_key=key)
    repeated = await create(tracker_context, request_key=key)
    assert task["id"] == repeated["id"]
    assert len(task["stages"]) == 5
    assert {row["type"] for row in task["stages"]} == set(STAGES)
    assert [row["status"] for row in task["stages"]] == [
        "Not Started",
        "Not Started",
        "Pending",
        "Pending",
        "Pending",
    ]
    assert await db.development_tasks.count_documents({}) == 1
    assert await db.development_stages.count_documents({}) == 5
    for payload in [
        {"request_key": str(uuid4())},
        {"name": " ", "request_key": str(uuid4())},
        {"name": "Other", "request_key": key},
        {
            "name": "Invalid",
            "request_key": str(uuid4()),
            "due_dates": {"unknown": "2026-12-10"},
        },
        {
            "name": "Invalid",
            "request_key": str(uuid4()),
            "due_dates": {"development": "2026-02-30"},
        },
    ]:
        assert (
            await client.post(BASE, headers=headers[0], json=payload)
        ).status_code in {409, 422}
    assert (await client.get(BASE)).status_code == 401
    assert (
        await client.post(
            BASE,
            headers=headers[3],
            json={"name": "Denied", "request_key": str(uuid4())},
        )
    ).status_code == 403
    assert (await client.get(BASE, headers=headers[4])).status_code == 403


@pytest.mark.parametrize("stage_type", list(STAGES))
async def test_independent_stage_dates_history_and_stale_update(
    tracker_context, stage_type
):
    client, db, users, headers, _ = tracker_context
    task = await create(tracker_context)
    old = {row["type"]: row for row in task["stages"]}
    result = await update(
        tracker_context,
        task,
        stage_type,
        status="In Progress",
        due_date="2026-12-10",
        completed_date="2026-12-09",
    )
    assert result.status_code == 200, result.text
    saved = result.json()["data"]
    for row in saved["stages"]:
        if row["type"] != stage_type:
            assert row == old[row["type"]]
        else:
            assert row["due_date"].startswith("2026-12-10") and row[
                "completed_date"
            ].startswith("2026-12-09")
            assert row["updated_by"] == users[0].require_id()
    assert (
        await update(tracker_context, task, stage_type, status="Failed")
    ).status_code == 409
    assert (
        await update(
            tracker_context,
            saved,
            stage_type,
            status="In Progress",
            completed_date=None,
        )
    ).status_code == 422
    clear = await update(
        tracker_context,
        saved,
        stage_type,
        status="In Progress",
        completed_date=None,
        clear_completed_date=True,
    )
    assert clear.status_code == 200
    invalid = await client.patch(
        f"{BASE}/{task['id']}/stages/{stage_type}",
        headers=headers[0],
        json={"status": "Wrong", "version": 3, "due_date": "2026-15-01"},
    )
    assert invalid.status_code == 422
    assert (
        await client.patch(
            f"{BASE}/{task['id']}/stages/wrong",
            headers=headers[0],
            json={"status": "Pending", "version": 1},
        )
    ).status_code == 422
    events = await db.development_activity_logs.find({"task_id": task["id"]}).to_list(
        None
    )
    assert {
        "stage_status_changed",
        "due_date_changed",
        "completed_date_changed",
    }.issubset({event["action"] for event in events})


async def test_approval_final_delivery_reopen_and_employee_boundaries(tracker_context):
    client, db, users, headers, _ = tracker_context
    task = await create(tracker_context, developer_id=users[1].id)
    assert (
        await update(
            tracker_context,
            task,
            "developer_approval",
            1,
            status="Approved",
            completed_date="2026-12-12",
        )
    ).status_code == 403
    assert (
        await update(
            tracker_context,
            task,
            "owner_approval",
            1,
            status="Approved",
            completed_date="2026-12-12",
        )
    ).status_code == 403
    assert (
        await update(
            tracker_context,
            task,
            "final_result",
            0,
            status="Completed",
            completed_date="2026-12-12",
        )
    ).status_code == 422
    for stage_type in ["development", "unit_testing"]:
        result = await update(
            tracker_context,
            task,
            stage_type,
            1,
            status="Completed",
            completed_date="2026-12-12",
        )
        assert result.status_code == 200, result.text
        task = result.json()["data"]
    assert task["overall_status"] == "Pending Approval"
    task = (
        await update(
            tracker_context, task, "developer_approval", responsible_id=users[2].id
        )
    ).json()["data"]
    review = await update(
        tracker_context,
        task,
        "developer_approval",
        2,
        status="Approved",
        completed_date="2026-12-12",
    )
    assert review.status_code == 200, review.text
    task = review.json()["data"]
    assert (
        await update(
            tracker_context,
            task,
            "owner_approval",
            2,
            status="Approved",
            completed_date="2026-12-12",
        )
    ).status_code == 403
    for stage_type in ["owner_approval", "final_result"]:
        result = await update(
            tracker_context,
            task,
            stage_type,
            status="Approved" if stage_type.endswith("approval") else "Completed",
            completed_date="2026-12-12",
        )
        assert result.status_code == 200, result.text
        task = result.json()["data"]
    assert task["overall_status"] == "Completed"
    reopened = await update(
        tracker_context, task, "unit_testing", 1, status="In Progress"
    )
    assert (
        reopened.status_code == 200
        and reopened.json()["data"]["overall_status"] != "Completed"
    )
    events = await db.development_activity_logs.find({"task_id": task["id"]}).to_list(
        None
    )
    assert {"approval_granted", "task_completed", "task_reopened"}.issubset(
        {entry["action"] for entry in events}
    )
    assert any(
        entry["actor_id"] == users[0].require_id()
        and entry["actor_name"] == "Dev Tracker Owner"
        for entry in events
    )
    assert all(
        entry["actor_id"] and entry["actor_name"] and entry["created_at"]
        for entry in events
    )
    assert (
        await client.get(f"{BASE}/{task['id']}", headers=headers[3])
    ).status_code == 403


async def test_comments_append_idempotence_concurrency_order_and_no_edit(
    tracker_context,
):
    client, db, users, headers, _ = tracker_context
    task = await create(tracker_context, developer_id=users[1].id)
    original = task["stages"]
    path = f"{BASE}/{task['id']}/stages/development/comments"
    first = {"text": "  First <comment> & unchanged\n  ", "request_key": str(uuid4())}
    assert (
        await client.post(
            path, headers=headers[1], json={"text": "   ", "request_key": str(uuid4())}
        )
    ).status_code == 422
    for _ in range(2):
        assert (
            await client.post(path, headers=headers[1], json=first)
        ).status_code == 200
    responses = await asyncio.gather(
        *(
            client.post(
                path,
                headers=headers[1],
                json={"text": f"Concurrent {index}", "request_key": str(uuid4())},
            )
            for index in range(4)
        )
    )
    assert all(response.status_code == 200 for response in responses), [
        response.text for response in responses
    ]
    listing = (await client.get(path, headers=headers[1])).json()["data"]
    assert listing["total"] == 5
    assert listing["items"][-1]["text"] == first["text"]
    assert len({row["id"] for row in listing["items"]}) == 5
    assert all(
        row["author_id"] == users[1].id
        and row["author_name"] == "Developer 1"
        and row["created_at"]
        for row in listing["items"]
    )
    current = (await client.get(f"{BASE}/{task['id']}", headers=headers[0])).json()[
        "data"
    ]
    for row in current["stages"]:
        previous = next(item for item in original if item["type"] == row["type"])
        assert {k: v for k, v in row.items() if k != "comment_count"} == {
            k: v for k, v in previous.items() if k != "comment_count"
        }
    assert (
        await client.patch(
            path + "/" + listing["items"][0]["id"],
            headers=headers[2],
            json={"text": "overwrite"},
        )
    ).status_code in {404, 405}
    assert (
        await client.delete(path + "/" + listing["items"][0]["id"], headers=headers[0])
    ).status_code in {404, 405}
    assert await db.development_comments.count_documents({}) == 5


async def test_parallel_stages_and_duplicate_submission(tracker_context):
    client, db, users, headers, _ = tracker_context
    task = await create(tracker_context, developer_id=users[1].id)
    results = await asyncio.gather(
        *(
            update(tracker_context, task, stage_type, 1, status="In Progress")
            for stage_type in ["development", "unit_testing"]
        )
    )
    assert [result.status_code for result in results] == [200, 200], [
        result.text for result in results
    ]
    saved = (await client.get(f"{BASE}/{task['id']}", headers=headers[1])).json()[
        "data"
    ]
    assert [row["status"] for row in saved["stages"][:2]] == [
        "In Progress",
        "In Progress",
    ]
    payload = {"name": "One double-click task", "request_key": str(uuid4())}
    repeated = await asyncio.gather(
        *(client.post(BASE, headers=headers[1], json=payload) for _ in range(2))
    )
    assert all(result.status_code == 200 for result in repeated), [
        result.text for result in repeated
    ]
    assert repeated[0].json()["data"]["id"] == repeated[1].json()["data"]["id"]
    assert await db.development_stages.count_documents({}) == 10


async def test_scope_filter_summary_pagination_and_exports(tracker_context):
    client, db, users, headers, _ = tracker_context
    task = await create(
        tracker_context,
        developer_id=users[1].id,
        due_dates={"development": "2020-01-01"},
        name="=Formula safe",
    )
    await create(tracker_context, name="Other task")
    foreign = {
        **await db.development_tasks.find_one({"_id": ObjectId(task["id"])}),
        "_id": ObjectId(),
        "scope_id": "untrusted-other-database",
        "request_key": str(uuid4()),
    }
    await db.development_tasks.insert_one(foreign)
    assert (
        await client.get(f"{BASE}/{foreign['_id']}", headers=headers[0])
    ).status_code == 404
    assert (
        await client.patch(
            f"{BASE}/{foreign['_id']}",
            headers=headers[0],
            json={"name": "Illegal", "version": 1},
        )
    ).status_code == 404
    result = await client.get(
        BASE + "?search=Formula&overdue=true&page_size=1", headers=headers[1]
    )
    assert result.status_code == 200, result.text
    listing = result.json()["data"]
    assert listing["total"] == 1 and listing["summary"]["overdue"] == 1
    assert (await client.get(BASE + "?page_size=1&page=2", headers=headers[0])).json()[
        "data"
    ]["total"] == 2
    assert (await client.get(BASE + "?tab=completed", headers=headers[0])).json()[
        "data"
    ]["total"] == 0
    assert (
        await client.get(
            BASE + "?date_from=2026-12-12&date_to=2020-01-01", headers=headers[0]
        )
    ).status_code == 422
    excel = await client.get(
        BASE + "/export?format=xlsx&include_history=true", headers=headers[1]
    )
    assert excel.status_code == 200, excel.text[:300]
    book = load_workbook(io.BytesIO(excel.content))
    assert book.active.cell(2, 1).value == "'=Formula safe"
    assert book.sheetnames == ["Dev Tracker", "Comments", "Activity"]
    assert book.active.max_row == 2
    pdf = await client.get(
        BASE + "/export?format=pdf&include_history=true", headers=headers[0]
    )
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert (
        await client.get(BASE + "/export?format=xlsx", headers=headers[2])
    ).status_code == 403
    assert (
        await client.post(
            BASE,
            headers=headers[0],
            json={
                "name": "Forged tenant",
                "scope_id": "other",
                "request_key": str(uuid4()),
            },
        )
    ).status_code == 422


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        (
            ["Not Started", "Not Started", "Pending", "Pending", "Pending"],
            "Not Started",
        ),
        (
            ["In Progress", "Not Started", "Pending", "Pending", "Pending"],
            "In Progress",
        ),
        (
            ["Completed", "Completed", "Pending", "Pending", "Pending"],
            "Pending Approval",
        ),
        (["Completed", "Completed", "Approved", "Approved", "Completed"], "Completed"),
        (["Failed", "Completed", "Approved", "Approved", "Completed"], "Failed"),
        (["Completed", "Completed", "Rejected", "Pending", "Pending"], "Rejected"),
        (["On Hold", "Not Started", "Pending", "Pending", "Pending"], "On Hold"),
        (
            ["In Progress", "Completed", "Approved", "Approved", "Completed"],
            "In Progress",
        ),
    ],
)
def test_overall_rules(statuses, expected):
    assert (
        overall(
            [
                {"type": stage_type, "status": status}
                for stage_type, status in zip(STAGES, statuses, strict=True)
            ]
        )
        == expected
    )


@pytest.mark.skipif(
    __import__("os").environ.get("AFS_DEV_TRACKER_BROWSER") != "1",
    reason="Dedicated local Chrome acceptance process",
)
@pytest.mark.parametrize("width", [390, 768, 1366])
async def test_actual_browser(tracker_context, width):
    import json
    import os
    from pathlib import Path

    import uvicorn
    from app.features.daily_operations.catalog import install_catalog
    from app.features.dashboard.models import NavItem

    client, db, users, _, _ = tracker_context
    await install_catalog(db)
    await db.nav_items.insert_one(
        NavItem(key="dashboard", label="Dashboard", route="/dashboard").model_dump(
            exclude={"id"}
        )
    )
    grants = await db.role_permissions.find({}).to_list(None)
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=18801,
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
        root = Path(__file__).resolve().parents[2]
        seed = {
            "widths": [width],
            "mobiles": [user.mobile for user in users],
            "userIds": [user.require_id() for user in users],
        }
        process = await asyncio.create_subprocess_exec(
            str(root / "frontend/node_modules/.cache/voice-node22/node.exe"),
            str(root / "scripts/dev-tracker-ui-check.mjs"),
            cwd=root,
            env={**os.environ, "AFS_DEV_TRACKER_SEED": json.dumps(seed)},
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        output, _ = await asyncio.wait_for(process.communicate(), 300)
        print(output.decode(errors="replace"), flush=True)
        assert process.returncode == 0, output.decode(errors="replace")
        assert await db.development_tasks.count_documents({}) == 1
        assert await db.development_stages.count_documents({}) == 5
        assert await db.development_comments.count_documents({}) == 3
        assert (
            await db.development_tasks.count_documents({"overall_status": "Completed"})
            == 1
        )
        assert await db.role_permissions.find({}).to_list(None) == grants
    finally:
        if process and process.returncode is None:
            process.kill()
            await process.wait()
        server.should_exit = True
        await asyncio.wait_for(running, 15)


async def test_task_edit_filters_and_nonimplicit_grants(tracker_context):
    client, db, users, headers, grant = tracker_context
    task = await create(
        tracker_context,
        developer_id=users[1].id,
        due_dates={"development": "2026-12-15"},
    )
    result = await client.patch(
        BASE + "/" + task["id"],
        headers=headers[0],
        json={
            "name": "Renamed tracker work",
            "description": "Corrected description",
            "developer_id": users[2].id,
            "version": task["version"],
        },
    )
    assert result.status_code == 200, result.text
    saved = result.json()["data"]
    assert (
        saved["stages"] == task["stages"] and saved["developer_name"] == "Developer 2"
    )
    for query in [
        "search=Renamed",
        "developer_id=" + users[2].id,
        "status=Not%20Started",
        "tab=pending",
        "date_from=2026-12-14&date_to=2026-12-16",
    ]:
        filtered = await client.get(BASE + "?" + query, headers=headers[0])
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["data"]["total"] == 1
    events = (
        await client.get(BASE + "/" + task["id"] + "/activity", headers=headers[0])
    ).json()["data"]["items"]
    assert {"task_name_changed", "developer_changed", "description_changed"}.issubset(
        {event["action"] for event in events}
    )
    await grant(3, {"tasks": ["create", "edit"], "owner_approval": ["approve"]})
    assert (
        await client.post(
            BASE,
            headers=headers[3],
            json={"name": "No View", "request_key": str(uuid4())},
        )
    ).status_code == 403
    assert (
        await update(
            tracker_context,
            saved,
            "owner_approval",
            3,
            status="Approved",
            completed_date="2026-12-12",
        )
    ).status_code == 403
    await db.employees.update_one(
        {"user_id": users[1].id}, {"$set": {"status": "inactive"}}
    )
    assert (await client.get(BASE, headers=headers[1])).status_code == 403


async def test_audit_failure_rolls_back_five_stage_creation_and_updates(
    tracker_context, monkeypatch
):
    from motor.motor_asyncio import AsyncIOMotorCollection

    client, db, _, headers, _ = tracker_context
    original = AsyncIOMotorCollection.insert_one

    async def fail(self, document, *args, **kwargs):
        if self.name == "development_activity_logs":
            raise OSError("Synthetic tracker audit outage")
        return await original(self, document, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(OSError):
            await client.post(
                BASE,
                headers=headers[0],
                json={"name": "Rolled back task", "request_key": str(uuid4())},
            )
    assert await db.development_tasks.count_documents({}) == 0
    assert await db.development_stages.count_documents({}) == 0
    task = await create(tracker_context)
    stored = await db.development_tasks.find_one({"_id": ObjectId(task["id"])})
    stages = (
        await db.development_stages.find({"task_id": task["id"]})
        .sort("type", 1)
        .to_list(None)
    )
    with monkeypatch.context() as patch:
        patch.setattr(AsyncIOMotorCollection, "insert_one", fail)
        with pytest.raises(OSError):
            await update(tracker_context, task, "development", status="In Progress")
    assert await db.development_tasks.find_one({"_id": ObjectId(task["id"])}) == stored
    assert (
        await db.development_stages.find({"task_id": task["id"]})
        .sort("type", 1)
        .to_list(None)
        == stages
    )


async def test_export_spans_pages_with_large_descriptions(tracker_context):
    client, db, _, headers, _ = tracker_context
    task = await create(
        tracker_context, description="Synthetic long task description. " * 300
    )
    template = await db.development_tasks.find_one({"_id": ObjectId(task["id"])})
    stages = await db.development_stages.find({"task_id": task["id"]}).to_list(None)
    tasks = []
    children = []
    for index in range(1500):
        task_id = ObjectId()
        tasks.append(
            {
                **template,
                "_id": task_id,
                "name": f"Large description task {index}",
                "request_key": str(uuid4()),
            }
        )
        children.extend(
            {**stage, "_id": ObjectId(), "task_id": str(task_id)} for stage in stages
        )
    await db.development_tasks.insert_many(tasks)
    await db.development_stages.insert_many(children)
    response = await client.get(
        BASE + "/export?format=xlsx&page=2&page_size=20", headers=headers[0]
    )
    assert response.status_code == 200, response.text[:300]
    book = load_workbook(io.BytesIO(response.content), read_only=True)
    assert book.active.max_row == 1502
    assert book.active.max_column == 18


async def test_developer_name_filter_is_case_insensitive_literal_and_paginated(
    tracker_context,
):
    client, db, users, headers, _ = tracker_context
    first = await create(
        tracker_context,
        name="Matching first",
        developer_id=users[1].id,
        due_dates={"development": "2020-01-01"},
    )
    second = await create(
        tracker_context,
        name="Matching second",
        developer_id=users[1].id,
        due_dates={"development": "2020-01-01"},
    )
    await create(tracker_context, name="Other developer", developer_id=users[2].id)
    before = await db.development_tasks.find({}).sort("_id", 1).to_list(None)
    for value in ["Developer 1", "developer 1", "dEvElOpEr 1", "VELOPER 1", "1"]:
        result = await client.get(
            BASE,
            headers=headers[0],
            params={"developer_name": value, "page_size": 1, "page": 1},
        )
        assert result.status_code == 200, result.text
        listing = result.json()["data"]
        assert listing["total"] == 2 and len(listing["items"]) == 1
        assert listing["summary"]["total"] == 2
        next_page = (
            await client.get(
                BASE,
                headers=headers[0],
                params={"developer_name": value, "page_size": 1, "page": 2},
            )
        ).json()["data"]
        assert {listing["items"][0]["id"], next_page["items"][0]["id"]} == {
            first["id"],
            second["id"],
        }
    combined = (
        await client.get(
            BASE,
            headers=headers[0],
            params={
                "developer_name": "dEvElOpEr 1",
                "search": "Matching",
                "status": "Not Started",
                "overdue": "true",
                "date_to": "2020-01-02",
            },
        )
    ).json()["data"]
    assert combined["total"] == 2
    for value in ["Unknown", ".*", "Developer [1]"]:
        assert (
            await client.get(BASE, headers=headers[0], params={"developer_name": value})
        ).json()["data"]["total"] == 0
    assert (
        await client.get(BASE, headers=headers[0], params={"developer_name": "X" * 201})
    ).status_code == 422
    legacy = (
        await client.get(BASE, headers=headers[0], params={"developer_id": users[1].id})
    ).json()["data"]
    assert legacy["total"] == 2
    exported = await client.get(
        BASE + "/export",
        headers=headers[0],
        params={"developer_name": "vElOpEr 1", "format": "xlsx"},
    )
    assert exported.status_code == 200
    book = load_workbook(io.BytesIO(exported.content))
    assert book.active.max_row == 3
    assert {book.active.cell(i, 1).value for i in [2, 3]} == {
        "Matching first",
        "Matching second",
    }
    assert await db.development_tasks.find({}).sort("_id", 1).to_list(None) == before


async def test_plain_names_do_not_resolve_employees_and_preserve_exact_text(
    tracker_context, monkeypatch
):
    from app.features.dev_tracker.service import Tracker

    client, db, _, headers, _ = tracker_context
    employees = await db.employees.find({}).sort("_id", 1).to_list(None)
    grants = await db.role_permissions.find({}).sort("_id", 1).to_list(None)

    async def forbidden(*args, **kwargs):
        raise AssertionError("Plain names must not resolve CRM employee references")

    monkeypatch.setattr(Tracker, "reference", forbidden)
    for value in [
        "Vijay",
        "External contractor",
        "  Vijay  ",
        "",
        "   ",
        "Contractor \u03a9",
    ]:
        task = await create(tracker_context, developer_name=value)
        assert task["developer_name"] == value and task["developer_id"] is None
        assert all(stage["responsible_id"] is None for stage in task["stages"])
        stored = await db.development_tasks.find_one({"_id": ObjectId(task["id"])})
        assert stored["developer_name"] == value
        reread = await client.get(BASE + "/" + task["id"], headers=headers[0])
        assert reread.json()["data"]["developer_name"] == value
    assert (
        await client.get(BASE, headers=headers[0], params={"developer_name": "vIj"})
    ).json()["data"]["total"] == 2
    assert (
        await client.get(
            BASE, headers=headers[0], params={"developer_name": "CONTRACTOR"}
        )
    ).json()["data"]["total"] == 2
    export = await client.get(
        BASE + "/export?format=xlsx&developer_name=vij", headers=headers[0]
    )
    assert export.status_code == 200
    book = load_workbook(io.BytesIO(export.content))
    assert {book.active.cell(row, 3).value for row in [2, 3]} == {"Vijay", "  Vijay  "}
    assert await db.employees.find({}).sort("_id", 1).to_list(None) == employees
    assert await db.role_permissions.find({}).sort("_id", 1).to_list(None) == grants


async def test_legacy_links_and_request_keys_remain_compatible(
    tracker_context, monkeypatch
):
    import hashlib
    import json

    from app.features.dev_tracker.service import Tracker

    client, db, users, headers, _ = tracker_context
    key = str(uuid4())
    task = await create(tracker_context, developer_id=users[1].id, request_key=key)
    stored = await db.development_tasks.find_one({"_id": ObjectId(task["id"])})
    # This is the pre-change fingerprint, without the new optional request field.
    legacy_payload = {
        "name": task["name"],
        "description": "",
        "developer_id": users[1].id,
        "due_dates": {},
    }
    assert (
        stored["fingerprint"]
        == hashlib.sha256(
            json.dumps(legacy_payload, sort_keys=True).encode()
        ).hexdigest()
    )
    repeated = await create(tracker_context, developer_id=users[1].id, request_key=key)
    assert repeated["id"] == task["id"]

    async def forbidden(*args, **kwargs):
        raise AssertionError(
            "Editing a stored display name must not require an employee lookup"
        )

    monkeypatch.setattr(Tracker, "reference", forbidden)
    saved = await client.patch(
        BASE + "/" + task["id"],
        headers=headers[0],
        json={
            "name": task["name"],
            "description": "Metadata edit",
            "developer_name": task["developer_name"],
            "version": task["version"],
        },
    )
    assert saved.status_code == 200, saved.text
    unchanged = saved.json()["data"]
    assert (
        unchanged["developer_id"] == users[1].id
        and unchanged["stages"] == task["stages"]
    )
    changed = await client.patch(
        BASE + "/" + task["id"],
        headers=headers[0],
        json={
            "name": task["name"],
            "developer_name": "  External Vijay  ",
            "version": unchanged["version"],
        },
    )
    assert changed.status_code == 200, changed.text
    independent = changed.json()["data"]
    assert (
        independent["developer_id"] is None
        and independent["developer_name"] == "  External Vijay  "
    )
    assert independent["stages"] == task["stages"]
    events = await db.development_activity_logs.find(
        {"task_id": task["id"], "action": "developer_name_changed"}
    ).to_list(None)
    assert events[-1]["after"] == "  External Vijay  "
