"""Owned real MongoDB, result parity and deterministic cursor failure checks."""

import asyncio
import json
import time
import tracemalloc
from pathlib import Path

import pytest
from app.features.customer.ownership import CustomerOwnership
from app.features.customer.ownership_reads import OwnershipReadBatch
from app.middleware.read_scope import OwnershipReadScopeMiddleware, reuse_scope
from app.shared.bounded_reads import batches
from bson import ObjectId
from pymongo.errors import CursorNotFound
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture

mock_db = mongo_fixture
partner_replica_db = replica_fixture


class Cursor:
    def __init__(self, rows, fail=False):
        self.rows, self.fail, self.closed = rows, fail, False

    def sort(self, *_args):
        return self

    def limit(self, *_args):
        return self

    def batch_size(self, *_args):
        return self

    async def to_list(self, **_kwargs):
        if self.fail:
            raise CursorNotFound("synthetic lost cursor", 43)
        return self.rows

    async def close(self):
        self.closed = True


async def test_keysets_close_before_processing_and_retry_only_unemitted_page():
    cursors, queries = [], []

    class Collection:
        def find(self, query, projection):
            queries.append(query)
            number = len(queries)
            cursor = Cursor([{"_id": value} for value in ([1, 2] if number <= 2 else [3])], fail=number == 1)
            cursors.append(cursor)
            return cursor

    output = []
    async for rows in batches(Collection(), {"is_deleted": False}, {"_id": 1}, size=2):
        assert all(cursor.closed for cursor in cursors)
        output += [row["_id"] for row in rows]
    assert output == [1, 2, 3]
    assert queries[0] == queries[1]
    assert queries[2] == {"$and": [{"is_deleted": False}, {"_id": {"$gt": 2}}]}


async def test_persistent_cursor_failure_propagates_and_closes():
    cursors = []

    class Collection:
        def find(self, *_args):
            cursor = Cursor([], fail=True)
            cursors.append(cursor)
            return cursor

    with pytest.raises(CursorNotFound):
        async for _rows in batches(Collection(), {}, {"_id": 1}):
            pytest.fail("Failure must not be reported as a successful truncated page")
    assert len(cursors) == 2 and all(cursor.closed for cursor in cursors)


async def test_scope_reuse_is_per_get_employee_database_and_request():
    calls = []

    class Service:
        def __init__(self, db):
            self.db = db

        @reuse_scope
        async def read(self, employee):
            calls.append(employee)
            return {"values": [employee]}

    database = object()

    async def app(scope, receive, send):
        service = Service(database)
        first = await service.read(scope["employee"])
        first["values"].append("mutated")
        second = await service.read(scope["employee"])
        if scope["method"] == "GET":
            assert second == {"values": [scope["employee"]]}
        await service.read("different-employee")

    middleware = OwnershipReadScopeMiddleware(app)
    await asyncio.gather(*(middleware({"type": "http", "method": "GET", "employee": employee}, None, None) for employee in ["a", "b"]))
    assert len(calls) == 4
    await middleware({"type": "http", "method": "POST", "employee": "a"}, None, None)
    assert len(calls) == 7
    await middleware({"type": "http", "method": "GET", "employee": "a"}, None, None)
    assert len(calls) == 9


async def test_batch_matches_existing_inspection_and_query_count_is_bounded(mock_db, monkeypatch):
    db = mock_db
    employees = [str(ObjectId()), str(ObjectId())]
    rows = []
    for index in range(125):
        uid, cid = ObjectId(), ObjectId()
        await db.users.insert_one({"_id": uid, "mobile": f"970050{index:04d}", "role": "customer", "is_deleted": False})
        await db.customers.insert_one({"_id": cid, "customer_code": f"SYN-CUS-{index}", "user_id": str(uid), "is_deleted": False, **({"primary_employee_id": employees[0]} if index < 120 else {})})
        for number in range(3):
            row = {"_id": ObjectId(), "user_id": str(uid), "customer_id": str(cid), "assigned_to": employees[0] if index != 124 or number == 0 else employees[1], "is_deleted": False, "application_code": f"SYNTHETIC-{index}-{number}"}
            if index == 123 and number == 0:
                row.update(assignment_origin="employee_transfer", active_work_transfer_id=str(ObjectId()), assigned_to=employees[1])
            await db.applications.insert_one(row)
            rows.append(row)
    sample = rows[::3]
    reference = CustomerOwnership(db)
    started = time.perf_counter()
    expected = [await reference.project(row) for row in sample]
    before_ms = (time.perf_counter() - started) * 1000
    query_count = 0
    collection_type = type(db.applications)
    find = collection_type.find

    def counted(collection, *args, **kwargs):
        nonlocal query_count
        query_count += 1
        return find(collection, *args, **kwargs)

    monkeypatch.setattr(collection_type, "find", counted)
    tracemalloc.start()
    started = time.perf_counter()
    resolver = await OwnershipReadBatch(db).load(sample)
    actual = [resolver.project(row) for row in sample]
    after_ms = (time.perf_counter() - started) * 1000
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    assert actual == expected
    assert query_count < 25, query_count
    assert peak < 16 * 1024 * 1024
    directory = Path("frontend/node_modules/.cache/performance-stabilization")
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "ownership-benchmark.json").write_text(json.dumps({"customers": len(sample), "applications": len(rows), "before_ms": before_ms, "after_ms": after_ms, "batch_find_queries": query_count, "python_peak_bytes": peak}, indent=2))


async def test_proposed_index_explain_and_repeat_plan(mock_db):
    from app.features.customer.performance_indexes import INDEXES, inspect_index

    employee = str(ObjectId())
    docs = [{"_id": ObjectId(), "user_id": str(ObjectId()), "customer_code": f"EXPLAIN-{index}", "primary_employee_id": employee if index < 20 else str(ObjectId()), "is_deleted": False} for index in range(1500)]
    await mock_db.customers.insert_many(docs)
    query = {"primary_employee_id": employee, "is_deleted": False}

    async def explain():
        return (await mock_db.command("explain", {"find": "customers", "filter": query, "sort": {"_id": 1}, "projection": {"_id": 1}}, verbosity="executionStats"))["executionStats"]

    before = await explain()
    name = "perf_customer_owner"
    collection, keys, matches = await inspect_index(mock_db, name)
    assert matches == []
    await mock_db[collection].create_index(keys, name=name)
    _, _, matches = await inspect_index(mock_db, name)
    assert matches == [name]
    after = await explain()
    assert before["nReturned"] == after["nReturned"] == 20
    assert after["totalDocsExamined"] < before["totalDocsExamined"]
    assert after["totalKeysExamined"] <= 21
    assert INDEXES[name][1] == keys
    directory = Path("frontend/node_modules/.cache/performance-stabilization")
    directory.mkdir(parents=True, exist_ok=True)
    fields = ["nReturned", "totalDocsExamined", "totalKeysExamined", "executionTimeMillis"]
    (directory / "index-explain.json").write_text(json.dumps({"before": {key: before[key] for key in fields}, "after": {key: after[key] for key in fields}}, indent=2))


async def test_missing_case_selection_crosses_old_thousand_limit_and_preserves_bin(mock_db):
    from app.features.customer.models import Application
    from app.features.workflow_engine.sync_reads import missing_applications

    rows = []
    for index in range(1005):
        app = Application(application_code=f"SYNC-{index}", user_id=str(ObjectId()), customer_id=str(ObjectId()), product_category="loan", product_id=str(ObjectId()), form_definition_id=str(ObjectId()), status="submitted")
        rows.append({"_id": ObjectId(), **app.model_dump(by_alias=True, exclude={"id"})})
    await mock_db.applications.insert_many(rows)
    # A deleted case remains deliberately excluded from repair.
    await mock_db.application_workflows.insert_one({"application_id": str(rows[0]["_id"]), "case_code": "SYNC-BIN", "case_type": "loan", "is_deleted": True})
    selected_ids = [row.require_id() async for row in missing_applications(mock_db, "loan")]
    assert len(selected_ids) == len(set(selected_ids)) == 1004
    assert selected_ids == [str(row["_id"]) for row in rows[1:]]
    assert await mock_db.application_workflows.count_documents({}) == 1
    assert await mock_db.applications.count_documents({}) == 1005


async def test_real_killed_cursor_retries_only_unemitted_keyset_page(mock_db):
    assert mock_db.name == "afs_partner_creation_test"
    collection = mock_db.performance_cursor_fixture
    ids = [(await collection.insert_one({"sequence": index})).inserted_id for index in range(15)]
    state = {"killed": False, "closed": 0}

    class RealCursor:
        def __init__(self, cursor):
            self.cursor = cursor

        def sort(self, *args):
            self.cursor = self.cursor.sort(*args)
            return self

        def limit(self, size):
            self.cursor = self.cursor.limit(size)
            return self

        def batch_size(self, _size):
            self.cursor = self.cursor.batch_size(1)
            return self

        async def to_list(self, length):
            if not state["killed"]:
                await self.cursor.next()
                cursor_id = self.cursor.cursor_id
                assert cursor_id
                await mock_db.command({"killCursors": collection.name, "cursors": [cursor_id]})
                state["killed"] = True
                # Forces a real server getMore against the killed cursor (code 43).
            return await self.cursor.to_list(length=length)

        async def close(self):
            state["closed"] += 1
            await self.cursor.close()

    class ReadCollection:
        name = collection.name

        def find(self, *args):
            return RealCursor(collection.find(*args))

    emitted = []
    async for rows in batches(ReadCollection(), {}, {"_id": 1}, size=7):
        emitted.extend(row["_id"] for row in rows)
    assert emitted == ids and state["killed"]
    assert state["closed"] == 4  # failed page + its retry + two later pages


async def test_portal_primary_hydrates_one_preserving_existing_selection_window(mock_db, monkeypatch):
    from datetime import timedelta

    from app.features.auth.models import User
    from app.features.customer.models import Application, Customer
    from app.features.customer.service import CustomerService
    from app.utils.datetime import utc_now

    actor = User(id=str(ObjectId()), mobile="9700699999", role="customer")
    customer = Customer(customer_code="PERF-PORTAL", user_id=actor.require_id(), full_name="Synthetic Portal", mobile=actor.mobile, primary_employee_id=str(ObjectId()))
    cid = (await mock_db.customers.insert_one(customer.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    await mock_db.users.insert_one({"_id": ObjectId(actor.require_id()), **actor.model_dump(by_alias=True, exclude={"id"})})
    rows = []
    for index in range(205):
        app = Application(application_code=f"PORTAL-{index}", user_id=actor.require_id(), customer_id=str(cid), product_category="loan", product_id=str(ObjectId()), form_definition_id=str(ObjectId()), status="submitted" if index == 0 else "draft", created_at=utc_now() + timedelta(seconds=index), form_data={"synthetic_payload": "x" * 1000})
        rows.append({"_id": ObjectId(), **app.model_dump(by_alias=True, exclude={"id"})})
    await mock_db.applications.insert_many(rows)
    service = CustomerService(mock_db, None)
    hydrations = 0
    find = service._applications.find_by_id

    async def counted(*args, **kwargs):
        nonlocal hydrations
        hydrations += 1
        return await find(*args, **kwargs)

    monkeypatch.setattr(service._applications, "find_by_id", counted)
    primary = await service._resolve_primary_application(actor)
    assert primary.require_id() == str(rows[-1]["_id"])
    await mock_db.applications.update_one({"_id": rows[100]["_id"]}, {"$set": {"status": "submitted"}})
    primary = await service._resolve_primary_application(actor)
    assert primary.require_id() == str(rows[100]["_id"])
    assert hydrations == 2


async def test_missing_case_preserves_effective_customer_employee(mock_db):
    from app.features.customer.models import Application, Customer
    from app.features.workflow_engine.sync_reads import missing_applications

    uid, employee, stale = str(ObjectId()), str(ObjectId()), str(ObjectId())
    customer = Customer(customer_code="SYNC-OWNER", user_id=uid, full_name="Synthetic Owner", mobile="9700699998", primary_employee_id=employee)
    cid = str((await mock_db.customers.insert_one(customer.model_dump(by_alias=True, exclude={"id"}))).inserted_id)
    app = Application(application_code="SYNC-STALE", user_id=uid, customer_id=cid, product_category="loan", product_id=str(ObjectId()), form_definition_id=str(ObjectId()), status="submitted", assigned_to=stale)
    aid = (await mock_db.applications.insert_one(app.model_dump(by_alias=True, exclude={"id"}))).inserted_id
    rows = [row async for row in missing_applications(mock_db, "loan")]
    assert len(rows) == 1 and rows[0].assigned_to == employee
    assert (await mock_db.applications.find_one({"_id": aid}))["assigned_to"] == stale


async def test_name_reads_use_page_ids_and_preserve_legacy_advisor_default(mock_db, monkeypatch):
    from types import SimpleNamespace

    from app.features.insurance_management.service import InsuranceCaseService
    from app.features.loan_management.service import LoanCaseService
    from app.features.recruitment.models import Advisor

    cid, employee, product = ObjectId(), ObjectId(), ObjectId()
    await mock_db.customers.insert_one({"_id": cid, "user_id": str(ObjectId()), "customer_code": "PAGE-NAME", "full_name": "Only this customer", "is_deleted": False})
    await mock_db.employees.insert_one({"_id": employee, "display_name": "Legacy employee", "is_deleted": False})
    await mock_db.advisors.insert_one({"_id": employee, "advisor_code": "LEGACY-DEFAULT", "recruitment_lead_id": str(ObjectId()), "full_name": "Approved Advisor", "mobile": "9700699988", "is_deleted": False})
    await mock_db.loan_products.insert_one({"_id": product, "name": "Selected loan", "is_deleted": False})
    await mock_db.insurance_products.insert_one({"_id": product, "name": "Selected insurance", "is_deleted": False})
    captured = []
    find = type(mock_db.customers).find

    def counted(collection, query, projection=None, **kwargs):
        captured.append((collection.name, query, projection))
        return find(collection, query, projection, **kwargs)

    monkeypatch.setattr(type(mock_db.customers), "find", counted)
    cases = [SimpleNamespace(customer_id=str(cid), product_id=str(product), assigned_to=str(employee))]
    customer_names, _, employee_names = await LoanCaseService(mock_db).resolve_names(cases)
    assert customer_names == {str(cid): "Only this customer"} and employee_names == {str(employee): "Legacy employee"}
    _, _, advisor_names, channels = await InsuranceCaseService(mock_db).resolve_names(cases)
    assert advisor_names == {str(employee): "Approved Advisor"}
    assert channels == {str(employee): Advisor.model_fields["channel"].default}
    assert len(captured) == 7
    assert all("_id" in query and projection and "form_data" not in projection for _, query, projection in captured)


async def test_dashboard_sum_preserves_actual_zero_fallback_and_reports_invalid_data(mock_db):
    from datetime import timedelta

    from app.core.exceptions import ValidationError
    from app.features.auth.models import User
    from app.features.dashboard.filters import DashboardFilters
    from app.features.dashboard.widget_providers import _filtered_disbursed_amount
    from app.utils.datetime import utc_now

    now = utc_now()
    actor = User(id=str(ObjectId()), mobile="9700699977", role="owner")
    filters = DashboardFilters(start=now - timedelta(days=1), end=now + timedelta(days=1), date_range="custom")
    base = {"case_type": "loan", "is_deleted": False, "current_status": "disbursed"}
    for index, details in enumerate([{"disbursed_amount": 40000}, {"offered_amount": 20000}, {"disbursed_amount": 0, "offered_amount": 5000}]):
        await mock_db.application_workflows.insert_one({**base, "case_code": f"SUM-{index}", "application_id": str(ObjectId()), "loan_details": {"disbursed_at": now, **details}})
    assert (await _filtered_disbursed_amount(mock_db, actor, filters))["value"] == 60000
    await mock_db.application_workflows.insert_one({**base, "case_code": "SUM-INVALID", "application_id": str(ObjectId()), "loan_details": {"disbursed_at": now, "disbursed_amount": "40000"}})
    with pytest.raises(ValidationError, match="total is unavailable"):
        await _filtered_disbursed_amount(mock_db, actor, filters)
    assert await mock_db.application_workflows.count_documents({}) == 4


async def test_portal_message_index_explain_uses_recipient_and_recent_sort(mock_db):
    from app.features.customer.performance_indexes import INDEXES
    from app.utils.datetime import utc_now

    now = utc_now()
    await mock_db.communication_history.insert_many([{"queue_item_id": str(ObjectId()), "recipient": "synthetic-recipient" if index < 10 else f"other-{index}", "is_deleted": False, "created_at": now, "channel": "sms", "status": "sent"} for index in range(1500)])
    query = {"recipient": {"$in": ["synthetic-recipient"]}, "is_deleted": False}

    async def explain():
        return (await mock_db.command("explain", {"find": "communication_history", "filter": query, "sort": {"created_at": -1}, "limit": 5}, verbosity="executionStats"))["executionStats"]

    before = await explain()
    collection, keys = INDEXES["perf_portal_messages"]
    await mock_db[collection].create_index(keys, name="perf_portal_messages")
    after = await explain()
    assert before["nReturned"] == after["nReturned"] == 5
    assert after["totalDocsExamined"] <= 5 < before["totalDocsExamined"]
    directory = Path("frontend/node_modules/.cache/performance-stabilization")
    directory.mkdir(parents=True, exist_ok=True)
    fields = ["nReturned", "totalDocsExamined", "totalKeysExamined", "executionTimeMillis"]
    (directory / "portal-message-index.json").write_text(json.dumps({"before": {key: before[key] for key in fields}, "after": {key: after[key] for key in fields}}, indent=2))
