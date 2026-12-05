"""Disposable release rehearsals. Never connect to a configured application DB."""

import asyncio
import hashlib
import json
import os
import time
from pathlib import Path
from uuid import uuid4

from bson import ObjectId
from test_partner_account_creation_mongo import partner_replica_db  # noqa: F401
from test_partner_finance import disburse, ready_case, rule
from test_partner_kyc import private_store  # noqa: F401
from test_referral_partner_management import _create_and_approve_partner

from app.security.encryption import decrypt, encrypt


async def test_real_quiesced_dump_restore_and_restored_partner_login(
    partner_replica_db, client, mock_db, owner_headers, tmp_path,
):
    from app.config.database import get_database
    from app.features.referral_partner_management.indexes import (
        ensure_referral_partner_management_indexes,
    )

    root = Path(__file__).resolve().parents[2]
    tools = Path(os.environ.get("AFS_MONGO_TOOLS_DIR", str(root / "frontend/node_modules/.cache/partner-release-tools/mongodb-database-tools-windows-x86_64-100.20.1/bin")))
    dump, restore = tools / "mongodump.exe", tools / "mongorestore.exe"
    assert dump.is_file() and restore.is_file(), "BLOCKED: install verified MongoDB tools in the isolated rehearsal tool directory"
    db = partner_replica_db
    host, port = db.client.address
    assert host in {"127.0.0.1", "localhost", "::1"}
    assert db.name == "afs_partner_creation_test"
    await ensure_referral_partner_management_indexes(db)
    for name in await mock_db.list_collection_names():
        rows = await mock_db[name].find({}).to_list(None)
        if rows:
            await db[name].insert_many(rows)
    client._transport.app.dependency_overrides[get_database] = lambda: db
    created = await client.post("/api/v1/referral-partners", headers=owner_headers, json={
        "full_name": "Synthetic restore Partner", "mobile": "9700099901",
        "initial_password": "RestorePass1!", "confirm_password": "RestorePass1!", "temporary_password": True,
    })
    assert created.status_code == 200, created.text
    partner_id = created.json()["data"]["id"]
    await db.partner_kyc.insert_one({"partner_id": partner_id, "answers_encrypted": encrypt("synthetic-private-evidence"), "status": "pending"})
    await db.commission_entries.insert_one({"partner_id": partner_id, "case_id": "synthetic-restore-case", "earned_minor": 1000000, "paid_minor": 500000, "postings": [{"event_id": "synthetic-confirmed-event", "amount_minor": 1000000}], "payments": [{"reference": "synthetic-confirmed-payment", "amount_minor": 500000}]})
    before = {name: await db[name].find({}).sort("_id", 1).to_list(None) for name in await db.list_collection_names()}
    indexes = {name: await db[name].index_information() for name in before}
    target_name = "afs_partner_restore_" + uuid4().hex
    target = db.client[target_name]
    assert await target.list_collection_names() == []
    archive = tmp_path / "synthetic-backup.archive.gz"
    uri = f"mongodb://{host}:{port}/?replicaSet=afsPartnerTest"
    started = time.monotonic()

    async def run_tool(executable, *arguments):
        process = await asyncio.create_subprocess_exec(str(executable), *arguments, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        await asyncio.wait_for(process.communicate(), timeout=120)
        assert process.returncode == 0, "Disposable MongoDB tool failed; do not print connection arguments or secret-bearing stderr"

    # No writer operates during this scoped dump. This is not an oplog/PITR test.
    await run_tool(dump, "--uri", uri, "--db", db.name, "--archive=" + str(archive), "--gzip")
    assert archive.stat().st_size > 0
    await run_tool(restore, "--uri", uri, "--archive=" + str(archive), "--gzip", "--nsInclude", db.name + ".*", "--nsFrom", db.name + ".*", "--nsTo", target_name + ".*")
    assert set(await target.list_collection_names()) == set(before)
    for name, documents in before.items():
        assert await target[name].find({}).sort("_id", 1).to_list(None) == documents
        assert await target[name].index_information() == indexes[name]
    restored = await target.partner_kyc.find_one({"partner_id": partner_id})
    assert decrypt(restored["answers_encrypted"]) == "synthetic-private-evidence"
    client._transport.app.dependency_overrides[get_database] = lambda: target
    login = await client.post("/api/v1/auth/login", json={"mobile": "9700099901", "password": "RestorePass1!"})
    assert login.status_code == 200, login.text
    headers = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 403
    changed = await client.post("/api/v1/auth/change-password", headers=headers, json={"current_password": "RestorePass1!", "new_password": "RestoredPass2!"})
    assert changed.status_code == 200, changed.text
    assert (await client.get("/api/v1/referral-partners/me", headers=headers)).status_code == 200
    evidence = {"synthetic_only": True, "method": "quiesced_mongodump_mongorestore", "archive_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "collections_verified": len(before), "indexes_verified": True, "encrypted_field_decrypts": True, "restored_authentication_passed": True, "elapsed_seconds": round(time.monotonic() - started, 3), "production_restore_verified": False}
    (root / "frontend/node_modules/.cache/partner-portal-review/final-restore-evidence.json").write_text(json.dumps(evidence, indent=2) + "\n")


def test_nginx_partner_upload_override_is_scoped():
    config = (Path(__file__).resolve().parents[2] / "docker/nginx/nginx.conf").read_text(encoding="utf-8")
    assert 'location ~ "^/api/v1/referral-partners/' in config
    assert "client_max_body_size 11m;" in config
    assert "/employees" not in config
    assert 'location ~ "^/api/v1/partner-links/"' in config and "access_log off;" in config


async def test_partner_link_tokens_are_redacted_without_changing_employee_request_logging(client, caplog):
    import logging

    caplog.set_level(logging.INFO, logger="afs.access")
    token = "synthetic-private-referral-token"
    assert (await client.get(f"/api/v1/partner-links/{token}")).status_code == 404
    await client.get("/api/v1/employees")
    messages = [record.getMessage() for record in caplog.records if record.name == "afs.access"]
    assert all(token not in message for message in messages)
    assert any("/api/v1/partner-links/[redacted]" in message for message in messages)
    assert any("/api/v1/employees" in message for message in messages)


async def test_partner_backend_access_matrix(client, mock_db, owner_headers, employee_headers, private_store, monkeypatch):
    first, first_headers, _product, case_id = await ready_case(client, mock_db, owner_headers, private_store, monkeypatch)
    assert (await rule(client, owner_headers))[0].status_code == 200
    assert (await disburse(client, owner_headers, case_id)).status_code == 200
    case = await mock_db.application_workflows.find_one({"_id": ObjectId(case_id)})
    application_id = case["application_id"]
    ledger = await mock_db.commission_entries.find_one({"case_id": case_id})
    _, second_headers = await _create_and_approve_partner(client, mock_db, owner_headers, mobile="9700099902")
    for path in [f"/referral-partners/{first['id']}", "/referral-partners/portal/ledger", "/referral-partners/kyc/configuration", "/employees"]:
        assert (await client.get("/api/v1" + path, headers=second_headers)).status_code == 403
    assert (await client.get(f"/api/v1/referral-partners/me/referrals/{application_id}", headers=second_headers)).status_code == 404
    mutation = await client.patch(f"/api/v1/referral-partners/me/referrals/{application_id}", headers=second_headers, json={"version": 1, "form_data": {}})
    assert mutation.status_code == 404
    own_ledger = await client.get("/api/v1/referral-partners/me/ledger", headers=second_headers)
    assert own_ledger.status_code == 200 and own_ledger.json()["data"] == []
    assert (await client.get(f"/api/v1/referral-partners/me/ledger/{ledger['_id']}/statement", headers=second_headers)).status_code == 404
    documents = await mock_db.application_documents.find({"application_id": application_id}).to_list(None)
    for document in documents:
        assert (await client.get(f"/api/v1/referral-partners/me/referrals/{application_id}/documents/{document['_id']}", headers=second_headers)).status_code == 404
    kyc = await mock_db.partner_kyc.find_one({"partner_id": first["id"]})
    for document_id in kyc["document_ids"].values():
        assert (await client.get(f"/api/v1/referral-partners/me/kyc/documents/{document_id}/content", headers=second_headers)).status_code == 404
        assert (await client.get(f"/api/v1/referral-partners/kyc/documents/{document_id}/content", headers=employee_headers)).status_code == 403
    assert (await client.get("/api/v1/referral-partners/me/ledger", headers=first_headers)).json()["data"][0]["id"] == str(ledger["_id"])
