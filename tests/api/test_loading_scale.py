"""Opt-in complete-permitted-dataset measurements on an owned MongoDB replica set."""

import asyncio
import json
import os
import time
from datetime import timedelta
from pathlib import Path

import pytest
from app.features.access_control.models import RolePermission
from app.features.auth.models import User
from app.features.customer.models import Application, Customer
from app.features.daily_operations.schemas import FollowUpInput
from app.features.daily_operations.service import stored_values
from app.shared.audit_log import AuditLog
from app.utils.datetime import utc_now
from bson import ObjectId
from pymongo.errors import ExecutionTimeout
from test_customer import _seed_product_and_form
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_unified_operations import seed_team
from test_workflow import _login

mock_db = mongo_fixture
partner_replica_db = replica_fixture


@pytest.mark.skipif(
    os.environ.get("AFS_LOADING_SCALE") != "1",
    reason="Opt-in disposable loading scale measurements",
)
@pytest.mark.parametrize("size", [100, 1000, 5000, 10000])
async def test_loading_scale(client, mock_db, owner_headers, monkeypatch, size):
    owner, team = await seed_team(mock_db)
    permission = await mock_db.permissions.find_one(
        {"module": "daily_operations", "resource": "follow-ups"}
    )
    for employee, _ in team:
        role = await mock_db.employee_roles.find_one(
            {"employee_id": employee.require_id()}
        )
        grant = RolePermission(
            role_id=role["role_id"],
            permission_id=str(permission["_id"]),
            granted_actions=["view"],
        )
        await mock_db.role_permissions.insert_one(grant.model_dump(exclude={"id"}))
    employee_headers = await _login(client, team[0][1].mobile, "InitialPass1!")
    products = [await _seed_product_and_form(mock_db) for _ in range(2)]
    forms = [
        await mock_db.application_form_definitions.find_one(
            {"product_id": p["product_id"]}
        )
        for p in products
    ]
    rows = {
        key: []
        for key in (
            "users",
            "customers",
            "applications",
            "daily_follow_ups",
            "audit_logs",
        )
    }
    now = utc_now()
    expected_collection = 0
    for index in range(size):
        uid, cid, aid = ObjectId(), ObjectId(), ObjectId()
        eid = team[index % 3][0].require_id()
        mobile, name = f"97008{index:05d}", f"Synthetic Loading Customer {index:05d}"
        user = User(mobile=mobile, role="customer")
        rows["users"].append(
            {
                "_id": uid,
                **user.model_dump(exclude={"id"}),
                "registration_primary_employee_id": eid,
            }
        )
        profiled = index % 10 != 0
        if profiled:
            customer = Customer(
                customer_code=f"LOAD-CUS-{index:05d}",
                user_id=str(uid),
                full_name=name,
                mobile=mobile,
                primary_employee_id=eid,
            )
            rows["customers"].append(
                {"_id": cid, **customer.model_dump(exclude={"id"})}
            )
        status = "submitted" if index % 4 == 0 else "draft"
        expected_collection += status in {"draft", "submitted"}
        app = Application(
            application_code=f"LOAD-APP-{index:05d}",
            user_id=str(uid),
            customer_id=str(cid) if profiled else None,
            product_category="loan",
            product_id=products[index % 2]["product_id"],
            form_definition_id=str(forms[index % 2]["_id"]),
            assigned_to=eid,
            status=status,
            created_at=now - timedelta(seconds=index),
            form_data={"notes": "Synthetic test content " * 50},
        )
        rows["applications"].append(
            {
                "_id": aid,
                **app.model_dump(exclude={"id"}),
                "assigned_by": owner.require_id(),
                "assigned_at": now,
                "pending_profile": {
                    "full_name": name,
                    "email": f"load{index}@example.test",
                },
            }
        )
        follow = FollowUpInput(
            date="2026-12-18",
            remarks_date="2026-12-18",
            customer_name=name,
            customer_number=mobile,
            assigned_to=eid,
            status="FOLLOW-UP PENDING",
            remarks="Synthetic loading measurement",
        )
        rows["daily_follow_ups"].append(
            {
                "_id": ObjectId(),
                **stored_values(follow),
                "is_deleted": False,
                "version": 1,
                "created_at": now - timedelta(seconds=index),
                "updated_at": now,
                "application_id": str(aid),
                "application_oid": aid,
                "customer_id": str(cid) if profiled else None,
                "customer_oid": cid if profiled else None,
                "user_id": str(uid),
                "working_key": f"application:{aid}",
                "activity_key": f"scale:{aid}",
                "import_key": f"scale-import:{aid}",
                "history": [
                    {"source": "synthetic", "remarks": "Preserved synthetic history"}
                    for _ in range(8)
                ],
            }
        )
        entry = AuditLog(
            event_type="application_assigned",
            user_id=owner.require_id(),
            metadata={"application_id": str(aid), "employee_id": eid},
        )
        rows["audit_logs"].append(entry.model_dump(exclude={"id"}))
    for name, documents in rows.items():
        if documents:
            await mock_db[name].insert_many(documents)
    if os.environ.get("AFS_LOADING_PHASE", "before") not in {"before", "candidate"}:
        # Explicitly scoped to the disposable fixture. Production application is
        # a separately approved operation through performance_indexes.py.
        await mock_db.daily_follow_ups.create_index(
            "application_id", name="perf_followup_application_string"
        )

    output = Path("frontend/node_modules/.cache/loading-scale")
    output.mkdir(parents=True, exist_ok=True)
    phase = os.environ.get("AFS_LOADING_PHASE", "before")
    if phase == "before":
        # Replay trusted local HEAD without altering the working tree. This makes
        # the original pre-edit measurements reproducible after implementation.
        from app.features.daily_operations.service import DailyOperationsService
        from test_performance_endpoints import baseline_module

        previous_daily = baseline_module(
            "backend/app/features/daily_operations/service.py"
        )
        monkeypatch.setattr(
            DailyOperationsService,
            "list_records",
            previous_daily.DailyOperationsService.list_records,
        )
        previous_collection = baseline_module(
            "backend/app/features/leads/document_collection.py"
        )
        patched = 0
        for route in client._transport.app.routes:
            candidates = (
                route.effective_route_contexts()
                if hasattr(route, "effective_route_contexts")
                else [route]
            )
            for candidate in candidates:
                if (
                    getattr(candidate, "path", None)
                    == "/api/v1/leads/document-collection/grouped"
                ):
                    monkeypatch.setattr(
                        candidate.dependant, "call", previous_collection.grouped
                    )
                    patched += 1
        assert patched == 1
    result = {"phase": phase, "size": size, "measurements": [], "indexes": {}}
    for name in rows:
        result["indexes"][name] = {
            key: dict(value)
            for key, value in (await mock_db[name].index_information()).items()
        }
    collection_type = type(mock_db.applications)
    original = collection_type.aggregate
    query_count = 0
    pipelines = []

    def measured(collection, pipeline, **kwargs):
        nonlocal query_count
        query_count += 1
        pipelines.append((collection.name, pipeline))
        # A test-only bound records slow baselines without letting them run forever.
        return original(collection, pipeline, **{**kwargs, "maxTimeMS": 15000})

    monkeypatch.setattr(collection_type, "aggregate", measured)
    for role, headers in [("owner", owner_headers), ("employee", employee_headers)]:
        for page_name, path in [
            ("daily", "/daily-operations/follow-ups?customer_view=true&page_size=200"),
            ("collection", "/leads/document-collection/grouped?page_size=200"),
        ]:
            for cache in ["first", "repeat"]:
                query_count = 0
                start = time.perf_counter()
                try:
                    response = await client.get("/api/v1" + path, headers=headers)
                    assert response.status_code == 200, response.text
                    body = response.json()["data"]
                    record = {
                        "role": role,
                        "page": page_name,
                        "sample": cache,
                        "ms": round((time.perf_counter() - start) * 1000, 2),
                        "bytes": len(response.content),
                        "rows": len(body["items"]),
                        "total": body["total"],
                        "aggregate_calls": query_count,
                    }
                    if role == "owner":
                        assert body["total"] == (
                            size if page_name == "daily" else expected_collection
                        )
                    else:
                        assert body["total"] == (size + 2) // 3
                except ExecutionTimeout:
                    record = {
                        "role": role,
                        "page": page_name,
                        "sample": cache,
                        "ms": round((time.perf_counter() - start) * 1000, 2),
                        "test_query_timeout_ms": 15000,
                    }
                result["measurements"].append(record)
                (output / f"{phase}-{size}.json").write_text(
                    json.dumps(result, indent=2, default=str)
                )
    # Record real explain output, not an assumed index recommendation.
    for index in (0, 2):
        name, pipeline = pipelines[index]
        key = "explain" if index == 0 else "explain_collection"
        try:
            plan = await mock_db.command(
                {
                    "explain": {
                        "aggregate": name,
                        "pipeline": pipeline,
                        "cursor": {},
                        "maxTimeMS": 15000,
                    },
                    "verbosity": "executionStats",
                }
            )
            result[key] = plan
        except ExecutionTimeout:
            result[key] = {"test_query_timeout_ms": 15000}
    (output / f"{phase}-{size}.json").write_text(
        json.dumps(result, indent=2, default=str)
    )
    if os.environ.get("AFS_LOADING_VERIFY") == "1":
        # Correctness traversal is separate from deadline-bounded latency samples.
        monkeypatch.setattr(collection_type, "aggregate", original)
        result["accessibility"] = []
        for role, headers in [("owner", owner_headers), ("employee", employee_headers)]:
            expected_ids = {
                str(row["_id"])
                for row in rows["applications"]
                if role == "owner" or row["assigned_to"] == team[0][0].require_id()
            }
            for label, path in [
                ("daily", "/daily-operations/follow-ups?customer_view=true"),
                ("collection", "/leads/document-collection/grouped?"),
            ]:
                semaphore = asyncio.Semaphore(4)
                expected_total = len(expected_ids)

                async def read_page(
                    page,
                    semaphore=semaphore,
                    path=path,
                    headers=headers,
                    total=expected_total,
                    label=label,
                ):
                    async with semaphore:
                        response = await client.get(
                            f"/api/v1{path}&page_size=200&page={page}", headers=headers
                        )
                        assert response.status_code == 200, response.text
                        data = response.json()["data"]
                        assert data["total"] == total
                        return [
                            item["application_id"]
                            if label == "daily"
                            else item["primary"]["id"]
                            for item in data["items"]
                        ]

                pages = await asyncio.gather(
                    *(
                        read_page(page)
                        for page in range(1, (len(expected_ids) + 199) // 200 + 1)
                    )
                )
                ids = [value for page in pages for value in page]
                assert len(ids) == len(set(ids)) == len(expected_ids)
                assert set(ids) == expected_ids
                start = time.perf_counter()
                await read_page((len(expected_ids) + 199) // 200)
                last_page_ms = round((time.perf_counter() - start) * 1000, 2)
                # Search the far end of the permitted cohort, outside page one.
                index = size - 1 - (size - 1) % 3
                search_ms = []
                for search in [f"97008{index:05d}", f"CUSTOMER {index:05d}"]:
                    start = time.perf_counter()
                    response = await client.get(
                        f"/api/v1{path}&search={search}&page_size=200", headers=headers
                    )
                    assert response.status_code == 200, response.text
                    assert response.json()["data"]["total"] == 1
                    search_ms.append(round((time.perf_counter() - start) * 1000, 2))
                result["accessibility"].append(
                    {
                        "role": role,
                        "page": label,
                        "unique_applications": len(ids),
                        "last_page_ms": last_page_ms,
                        "search_ms": search_ms,
                        "tail_searches": 2,
                    }
                )
                (output / f"{phase}-{size}.json").write_text(
                    json.dumps(result, indent=2, default=str)
                )
    if os.environ.get("AFS_LOADING_BROWSER") == "1":
        from loading_browser_support import measure_browser

        # Browser journeys exercise the normal API, not the benchmark deadline.
        monkeypatch.setattr(collection_type, "aggregate", original)
        result["browser"] = await measure_browser(client, size, team[0][1].mobile)
        (output / f"{phase}-{size}.json").write_text(
            json.dumps(result, indent=2, default=str)
        )
    if os.environ.get("AFS_LOADING_DASHBOARD") == "1":
        monkeypatch.setattr(collection_type, "aggregate", original)
        result["dashboard"] = []
        for path in ["/dashboard/analytics", "/dashboard/analytics/performance"]:
            start = time.perf_counter()
            try:
                response = await client.get("/api/v1" + path, headers=owner_headers)
                entry = {
                    "path": path,
                    "ms": round((time.perf_counter() - start) * 1000, 2),
                    "status": response.status_code,
                    "bytes": len(response.content),
                }
            except ExecutionTimeout:
                entry = {
                    "path": path,
                    "ms": round((time.perf_counter() - start) * 1000, 2),
                    "product_query_timeout": True,
                }
            result["dashboard"].append(entry)
            (output / f"{phase}-{size}.json").write_text(
                json.dumps(result, indent=2, default=str)
            )
        assert all(row.get("status") == 200 for row in result["dashboard"]), result[
            "dashboard"
        ]


@pytest.mark.skipif(
    os.environ.get("AFS_LOADING_PROJECTION") != "1",
    reason="Opt-in owned projection query plan",
)
async def test_dashboard_ownership_loading_plan(mock_db):
    from app.features.dashboard.ownership_projection import ownership_stages

    size = 1000
    employee = str(ObjectId())
    documents = {"users": [], "customers": [], "applications": []}
    for index in range(size):
        uid, cid, aid = ObjectId(), ObjectId(), ObjectId()
        mobile = f"97009{index:05d}"
        user = User(mobile=mobile, role="customer")
        customer = Customer(
            customer_code=f"PLAN-CUS-{index}",
            user_id=str(uid),
            full_name="Synthetic projection customer",
            mobile=mobile,
            primary_employee_id=employee,
        )
        application = Application(
            application_code=f"PLAN-APP-{index}",
            user_id=str(uid),
            customer_id=str(cid),
            assigned_to=employee,
            product_category="loan",
            product_id=str(ObjectId()),
            form_definition_id=str(ObjectId()),
        )
        for collection, identifier, model in [
            ("users", uid, user),
            ("customers", cid, customer),
            ("applications", aid, application),
        ]:
            documents[collection].append(
                {"_id": identifier, **model.model_dump(exclude={"id"})}
            )
    for collection, rows in documents.items():
        await mock_db[collection].insert_many(rows)
    plan = [
        *ownership_stages(),
        {"$group": {"_id": "$assigned_to", "count": {"$sum": 1}}},
    ]
    started = time.perf_counter()
    result = await mock_db.command(
        {
            "explain": {
                "aggregate": "applications",
                "pipeline": plan,
                "cursor": {},
                "maxTimeMS": 20000,
            },
            "verbosity": "executionStats",
        }
    )
    explain_ms = round((time.perf_counter() - started) * 1000, 2)
    started = time.perf_counter()
    rows = await mock_db.applications.aggregate(plan, maxTimeMS=20000).to_list(2)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    assert rows == [{"_id": employee, "count": size}]
    directory = Path("frontend/node_modules/.cache/loading-scale")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dashboard-ownership-plan.json").write_text(
        json.dumps(
            {
                "size": size,
                "ms": elapsed_ms,
                "explain_ms": explain_ms,
                "explain": result,
            },
            indent=2,
            default=str,
        )
    )
