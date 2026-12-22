"""Publishing recovery on an owned real replica; no production data/config edits."""

import asyncio
from uuid import uuid4

import pytest
from app.features.referral_partner_management.kyc_schemas import default_fields
from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorClientSession, AsyncIOMotorCollection
from pymongo.errors import OperationFailure
from test_partner_daily_commission_workflow import mock_db as db_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_kyc import configured_kyc
from test_partner_kyc import private_store as store_fixture

mock_db = db_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
PATH = "/api/v1/referral-partners/kyc/configuration"


def payload(base=None, **changes):
    return {
        "fields": [f.model_dump() for f in default_fields()],
        "agreement_required": False,
        "retention_days": 365,
        "retention_policy": "Disposable policy, not a production configuration",
        "retention_policy_approved": True,
        "request_key": str(uuid4()),
        "base_form_version_id": base,
        **changes,
    }


async def publish(client, headers, body):
    response = await client.post(PATH, headers=headers, json=body)
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.parametrize("change", ["reorder", "add", "edit", "unchanged"])
async def test_exact_draft_immutable_versions_and_receipt_retry(
    client, mock_db, owner_headers, change
):
    first = await publish(client, owner_headers, payload())
    original = await mock_db.partner_kyc_forms.find_one({"_id": ObjectId(first["id"])})
    fields = [dict(f) for f in first["fields"]]
    if change == "reorder":
        upi = next(f for f in fields if f["key"] == "upi_id")
        fields.remove(upi)
        fields.insert(
            next(i for i, f in enumerate(fields) if f["key"] == "aadhaar_pdf"), upi
        )
    elif change == "add":
        fields.append(
            {
                "key": "customer_experience",
                "label": "Dummy optional question",
                "field_type": "text",
                "required": False,
            }
        )
    elif change == "edit":
        fields[0] = {
            **fields[0],
            "help_text": "Dummy help text changed in disposable draft",
        }
    body = payload(first["id"], fields=fields)
    second = await publish(client, owner_headers, body)
    assert second["form_version"] == first["form_version"] + 1
    assert [f["key"] for f in second["fields"]] == [f["key"] for f in fields]
    assert (
        await mock_db.partner_kyc_forms.find_one({"_id": original["_id"]}) == original
    )
    assert (await publish(client, owner_headers, body))["id"] == second["id"]
    assert await mock_db.partner_kyc_forms.count_documents({}) == 2


async def test_cold_concurrent_same_and_different_operations(
    client, mock_db, owner_headers
):
    # Receipt collection intentionally does not exist before the first transaction.
    assert "partner_kyc_publish_requests" not in await mock_db.list_collection_names()
    body = payload()
    results = await asyncio.gather(
        *(client.post(PATH, headers=owner_headers, json=body) for _ in range(6))
    )
    assert all(r.status_code == 200 for r in results), [r.text for r in results]
    base = results[0].json()["data"]["id"]
    results = await asyncio.gather(
        *(
            client.post(
                PATH, headers=owner_headers, json=payload(base, retention_days=d)
            )
            for d in (100, 200)
        )
    )
    assert sorted(r.status_code for r in results) == [200, 409]
    assert await mock_db.partner_kyc_forms.count_documents({}) == 2


async def test_uncertain_commit_retries_commit_not_body(
    client, mock_db, owner_headers, monkeypatch
):
    original = AsyncIOMotorClientSession.commit_transaction
    calls = 0

    async def uncertain(session):
        nonlocal calls
        await original(session)
        calls += 1
        if calls <= 5:
            raise OperationFailure(
                "Synthetic lost commit acknowledgement",
                91,
                {"errorLabels": ["UnknownTransactionCommitResult"]},
            )

    monkeypatch.setattr(AsyncIOMotorClientSession, "commit_transaction", uncertain)
    body = payload()
    form = await publish(client, owner_headers, body)
    assert calls == 6
    assert await mock_db.partner_kyc_forms.count_documents({}) == 1
    assert await mock_db.partner_kyc_publish_requests.count_documents({}) == 1
    assert (await publish(client, owner_headers, body))["id"] == form["id"]


async def test_unknown_commit_after_budget_reconciles_completed_receipt(
    client, mock_db, owner_headers, monkeypatch
):
    from types import SimpleNamespace

    from app.features.referral_partner_management import kyc_publish_transaction

    ticks = iter([0, 16])
    monkeypatch.setattr(
        kyc_publish_transaction,
        "time",
        SimpleNamespace(monotonic=lambda: next(ticks, 16)),
    )
    original = AsyncIOMotorClientSession.commit_transaction
    calls = 0

    async def lost_ack(session):
        nonlocal calls
        await original(session)
        calls += 1
        raise OperationFailure(
            "Synthetic lost acknowledgement",
            91,
            {"errorLabels": ["UnknownTransactionCommitResult"]},
        )

    monkeypatch.setattr(AsyncIOMotorClientSession, "commit_transaction", lost_ack)
    body = payload()
    form = await publish(client, owner_headers, body)
    assert calls == 1
    assert (await publish(client, owner_headers, body))["id"] == form["id"]
    assert calls == 1  # receipt reconciliation needs no new transaction/commit
    assert await mock_db.partner_kyc_forms.count_documents({}) == 1


async def test_foreign_database_version_cannot_be_read_or_used_as_base(
    client, mock_db, owner_headers
):
    assert mock_db.client.address[0] in {"localhost", "127.0.0.1", "::1"}
    foreign = mock_db.client["afs_schema_kyc_foreign_test"]
    try:
        source = payload()
        row = {
            "fields": source["fields"],
            "published": True,
            "form_version": 1,
            "retention_policy": "Foreign disposable policy",
        }
        fid = str((await foreign.partner_kyc_forms.insert_one(row)).inserted_id)
        baseline = await publish(client, owner_headers, payload())
        read = await client.get(PATH, headers=owner_headers, params={"version_id": fid})
        assert read.status_code == 409
        assert "Foreign disposable policy" not in read.text
        response = await client.post(PATH, headers=owner_headers, json=payload(fid))
        assert response.status_code == 409
        assert (await client.get(PATH, headers=owner_headers)).json()["data"][
            "id"
        ] == baseline["id"]
        assert await foreign.partner_kyc_forms.count_documents({}) == 1
    finally:
        await mock_db.client.drop_database(foreign.name)


async def test_failure_rolls_back_and_same_operation_recovers(
    client, mock_db, owner_headers, monkeypatch
):
    original = AsyncIOMotorCollection.insert_one
    body = payload()

    async def failed(collection, doc, *args, **kwargs):
        if (
            collection.name == "audit_logs"
            and doc.get("event_type") == "partner_kyc_form_published"
        ):
            raise RuntimeError("Synthetic process interruption before commit")
        return await original(collection, doc, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", failed)
    with pytest.raises(RuntimeError):
        await client.post(PATH, headers=owner_headers, json=body)
    assert await mock_db.partner_kyc_forms.count_documents({}) == 0
    assert await mock_db.partner_kyc_publish_requests.count_documents({}) == 0
    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", original)
    assert (await publish(client, owner_headers, body))["form_version"] == 1


async def test_persistent_constraint_is_not_a_running_lock(
    client, mock_db, owner_headers, caplog
):
    first = await publish(client, owner_headers, payload())
    # Reproduce a persistent index conflict without touching any deployment index.
    await mock_db.partner_kyc_forms.create_index("published", unique=True)
    response = await client.post(PATH, headers=owner_headers, json=payload(first["id"]))
    assert response.status_code == 409
    details = response.json()["error"]["details"]
    assert details["retry_same_request"] is False and details["database_code"] == 11000
    assert "being updated" not in response.text
    assert await mock_db.partner_kyc_forms.count_documents({}) == 1
    assert "partner_kyc_publish_constraint" in caplog.text
    assert "Disposable policy" not in caplog.text


async def test_cancelled_publisher_rolls_back_owned_transaction(
    client, mock_db, owner_headers, monkeypatch
):
    original = AsyncIOMotorCollection.insert_one
    reached = asyncio.Event()

    async def paused(collection, doc, *args, **kwargs):
        if (
            collection.name == "audit_logs"
            and doc.get("event_type") == "partner_kyc_form_published"
        ):
            reached.set()
            await asyncio.Event().wait()
        return await original(collection, doc, *args, **kwargs)

    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", paused)
    body = payload()
    task = asyncio.create_task(client.post(PATH, headers=owner_headers, json=body))
    await asyncio.wait_for(reached.wait(), 10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await mock_db.partner_kyc_forms.count_documents({}) == 0
    assert await mock_db.partner_kyc_publish_requests.count_documents({}) == 0
    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", original)
    assert (await publish(client, owner_headers, body))["form_version"] == 1


async def test_abort_ack_failure_does_not_create_half_published_version(
    client, mock_db, owner_headers, monkeypatch
):
    original_insert = AsyncIOMotorCollection.insert_one
    original_abort = AsyncIOMotorClientSession.abort_transaction

    async def failed_insert(collection, doc, *args, **kwargs):
        if (
            collection.name == "audit_logs"
            and doc.get("event_type") == "partner_kyc_form_published"
        ):
            raise RuntimeError("Synthetic pre-commit failure")
        return await original_insert(collection, doc, *args, **kwargs)

    async def failed_abort(session):
        await original_abort(session)
        raise OperationFailure("Synthetic lost abort acknowledgement", 91)

    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", failed_insert)
    monkeypatch.setattr(AsyncIOMotorClientSession, "abort_transaction", failed_abort)
    body = payload()
    response = await client.post(PATH, headers=owner_headers, json=body)
    assert response.status_code == 500
    assert await mock_db.partner_kyc_forms.count_documents({}) == 0
    assert await mock_db.partner_kyc_publish_requests.count_documents({}) == 0
    monkeypatch.setattr(AsyncIOMotorCollection, "insert_one", original_insert)
    monkeypatch.setattr(AsyncIOMotorClientSession, "abort_transaction", original_abort)
    assert (await publish(client, owner_headers, body))["form_version"] == 1


async def test_old_submission_stays_pinned_new_session_gets_new_version(
    client, mock_db, owner_headers, private_store
):
    _, headers, first, submission = await configured_kyc(
        client, owner_headers, agreement_required=False
    )
    saved = await client.post(
        "/api/v1/referral-partners/me/kyc/submit", headers=headers, json=submission
    )
    assert saved.status_code == 200, saved.text
    old = await mock_db.partner_kyc_submissions.find_one({})
    fields = list(reversed(first["fields"]))
    second = await publish(client, owner_headers, payload(first["id"], fields=fields))
    assert await mock_db.partner_kyc_submissions.find_one({"_id": old["_id"]}) == old
    active = await client.get(
        "/api/v1/referral-partners/me/kyc/configuration", headers=headers
    )
    assert active.headers["cache-control"] == "no-store"
    assert active.json()["data"]["id"] == second["id"]
    old_form = await client.get(
        PATH, headers=owner_headers, params={"version_id": first["id"]}
    )
    assert old_form.json()["data"]["fields"] == first["fields"]
