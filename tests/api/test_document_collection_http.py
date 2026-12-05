# ruff: noqa: F811
"""HTTP read contracts against a disposable local MongoDB, including serialization."""

import pytest
from app.config.database import get_database
from app.features.auth.models import User
from app.features.leads.document_collection import CollectionFilters, grouped
from bson import ObjectId
from test_invoice_mongo_integration import real_invoice_db  # noqa: F401
from test_unified_operations import seed_identity


@pytest.mark.parametrize("group_key", [None, "application:test"])
@pytest.mark.parametrize("document_status", [None, "missing"])
@pytest.mark.parametrize("search", ["", "test"])
async def test_grouped_pipeline_stage_budget(
    mock_db, monkeypatch, group_key, document_status, search,
):
    captured = []

    class Cursor:
        async def to_list(self, length):
            return [{"items": [], "count": []}]

    def aggregate(self, stages, **kwargs):
        captured.extend(stages)
        return Cursor()

    monkeypatch.setattr(type(mock_db.applications), "aggregate", aggregate)
    actor = User(id=str(ObjectId()), mobile="9000000001", role="owner")
    await grouped(
        mock_db, actor, CollectionFilters(search=search, document_status=document_status),
        1, 200, group_key,
    )
    assert len(captured) <= 50


async def test_grouped_http_records_empty_pagination_filters_and_counts(
    client, mock_db, owner_headers, real_invoice_db, monkeypatch,
):
    db = real_invoice_db
    aggregate = type(db.applications).aggregate

    def capped_aggregate(collection, stages, **kwargs):
        assert len(stages) <= 50
        return aggregate(collection, stages, **kwargs)

    monkeypatch.setattr(type(db.applications), "aggregate", capped_aggregate)
    # Keep real token authentication; use only the fixture's synthetic owner.
    owner = await mock_db.users.find_one({"role": "owner"})
    await db.users.insert_one(owner)
    await db.sessions.insert_many(await mock_db.sessions.find({}).to_list(None))
    client._transport.app.dependency_overrides[get_database] = lambda: db

    async def read(path, **params):
        response = await client.get(path, params=params, headers=owner_headers)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    path = "/api/v1/leads/document-collection/grouped"
    empty = await read(path, page=1, page_size=200)
    assert empty == {"items": [], "total": 0, "page": 1, "page_size": 200}
    customer, application = await seed_identity(db, "Collection HTTP Customer")
    # A second application in the same group exercises child pagination.
    second = application.model_dump(exclude={"id"})
    second["application_code"] = "SECOND-HTTP-APP"
    await db.applications.insert_one(second)
    other = application.model_dump(exclude={"id"})
    other.update(customer_id=None, application_code="UNLINKED-HTTP-APP")
    await db.applications.insert_one(other)

    first = await read(path, page=1, page_size=1)
    next_page = await read(path, page=2, page_size=1)
    assert first["total"] == next_page["total"] == 2
    assert first["items"][0]["id"] != next_page["items"][0]["id"]
    grouped = await read(path, search="Collection HTTP Customer", product_category="loan")
    assert grouped["total"] == 1
    assert grouped["items"][0]["id"] == customer.require_id()
    assert grouped["items"][0]["application_count"] == 2
    assert grouped["items"][0]["primary"]["created_at"]
    child = await read(path, group_key=customer.require_id(), page_size=1, page=1)
    child_next = await read(path, group_key=customer.require_id(), page_size=1, page=2)
    assert child["total"] == child_next["total"] == 2
    assert child["items"][0]["id"] != child_next["items"][0]["id"]
    assert (await read(path, search="no matching collection record"))["total"] == 0
    assert (await read(path, application_status="draft"))["total"] == 0
    assert (await read(path, product_id=str(ObjectId())))["total"] == 0
    # The existing badge counts records, while the grouped list counts customers.
    before = await read("/api/v1/leads/counts")
    await read(path)
    assert await read("/api/v1/leads/counts") == before
    assert before["document_collection"] == 2


async def test_collection_routes_deny_user_without_leads_view(client, employee_headers):
    for path in ("grouped", "filter-options"):
        response = await client.get(
            f"/api/v1/leads/document-collection/{path}", headers=employee_headers,
        )
        assert response.status_code == 403, response.text
