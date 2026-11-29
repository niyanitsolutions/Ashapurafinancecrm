"""Opt-in real HTTP tests against an isolated loopback S3-compatible service."""

import asyncio
import os
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import boto3
import httpx
import pytest
from app.features.customer import service as customer_service
from app.services.storage import client as storage
from app.utils.datetime import utc_now
from botocore.config import Config
from bson import ObjectId
from test_customer import _create_employee, _grant_customer_permission
from test_customer_documents import _seed_rich_product_and_form, _start_application
from test_leads import _login


async def test_application_versions_in_private_object_store(client, mock_db, owner_headers, master_data, monkeypatch):
    endpoint = os.environ.get("AFS_S3_TEST_ENDPOINT")
    if not endpoint:
        pytest.skip("Set AFS_S3_TEST_ENDPOINT to a disposable loopback object store")
    parsed = urlsplit(endpoint)
    assert parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and not parsed.username
    bucket = "afs-doc-fixture-" + uuid4().hex
    s3 = boto3.client("s3", endpoint_url=endpoint, region_name="us-east-1",
                      aws_access_key_id="afs-local-fixture", aws_secret_access_key="afs-local-fixture-only-key",
                      config=Config(signature_version="s3v4", s3={"addressing_style": "path"}))
    s3.create_bucket(Bucket=bucket)
    monkeypatch.setattr(storage, "get_s3_client", lambda **_: s3)
    monkeypatch.setattr(storage, "get_storage_config", lambda: type("Config", (), {"bucket_name": bucket})())
    monkeypatch.setattr(customer_service, "get_object_size", storage.get_object_size)
    keys = []
    try:
        product = await _seed_rich_product_and_form(mock_db)
        headers, application_id = await _start_application(client, product, mobile="9800000591")
        _, other_id = await _start_application(client, product, mobile="9800000592")
        other_headers, _ = await _start_application(client, product, mobile="9800000593")
        path = f"/api/v1/applications/{application_id}/documents"
        payload = {"document_type_id": product["pan_doc_id"], "file_name": "same.pdf", "content_type": "application/pdf"}
        async with httpx.AsyncClient(timeout=10) as http:
            records = []
            for body in (b"synthetic version one", b"synthetic version two"):
                issued = await client.post(path + "/upload-url", headers=headers, json=payload)
                assert issued.status_code == 200, issued.text
                grant = issued.json()["data"]
                keys.append(grant["s3_key"])
                signed = grant["upload_url"]
                assert urlsplit(signed).netloc == parsed.netloc
                put_headers = {"If-None-Match": "*", "Content-Type": "application/pdf"}
                uploaded = await http.put(signed, content=body, headers=put_headers)
                assert uploaded.status_code in {200, 201}, uploaded.text
                replay = await http.put(signed, content=b"overwritten", headers=put_headers)
                assert replay.status_code == 412, replay.text
                anonymous = await http.get(signed.split("?")[0])
                assert anonymous.status_code == 403
                confirmed = await client.post(path, headers=headers, json={**payload, "s3_key": keys[-1]})
                assert confirmed.status_code == 200, confirmed.text
                record = confirmed.json()["data"]
                records.append(record["id"])
                reused = await client.post(path, headers=headers, json={**payload, "s3_key": keys[-1]})
                assert reused.status_code == 422
                assert s3.head_object(Bucket=bucket, Key=keys[-1])["ContentLength"] == len(body)
            assert len(set(keys)) == 2
            for index, original in enumerate((b"synthetic version one", b"synthetic version two")):
                route = f"{path}/{records[index]}/access/preview"
                assert (await client.get(route, headers=other_headers)).status_code == 403
                assert (await client.get(f"/api/v1/applications/{other_id}/documents/{records[index]}/access/preview", headers=owner_headers)).status_code == 404
                allowed = await client.get(route, headers=headers)
                assert allowed.status_code == 200, allowed.text
                signed = allowed.json()["data"]["url"]
                assert urlsplit(signed).netloc == parsed.netloc
                retrieved = await http.get(signed)
                assert retrieved.status_code == 200 and retrieved.content == original
            assert await mock_db.audit_logs.count_documents({"event_type": "application_document_preview", "metadata.result": "authorized"}) == 2
            assert await mock_db.audit_logs.count_documents({"event_type": "application_document_preview", "metadata.result": "denied"}) == 4
            assignee = await _create_employee(client, owner_headers, master_data, mobile="9500000591", email="assigned-storage@example.com")
            reporter = await _create_employee(client, owner_headers, master_data, mobile="9500000592", email="report-storage@example.com")
            await mock_db.employees.update_one({"_id": ObjectId(reporter["id"])}, {"$set": {"reporting_team_leads": [assignee["id"]]}})
            assignment = await client.post(f"/api/v1/applications/{application_id}/assign", headers=owner_headers,
                                           json={"employee_id": assignee["id"]})
            assert assignment.status_code == 200, assignment.text
            employee_headers = await _login(client, "9500000591", "InitialPass1!")
            reporter_headers = await _login(client, "9500000592", "InitialPass1!")
            await _grant_customer_permission(client, owner_headers, assignee["id"], ["view"], resource="application_documents")
            await _grant_customer_permission(client, owner_headers, reporter["id"], ["view", "download"],
                                             role_name="Reporter Documents", resource="application_documents")
            destination = f"{path}/{records[0]}/access"
            assert (await client.get(destination + "/preview", headers=reporter_headers)).status_code == 403
            assert (await client.get(destination + "/download", headers=employee_headers)).status_code == 403
            preview = await client.get(destination + "/preview", headers=employee_headers)
            assert preview.status_code == 200, preview.text
            assert (await http.get(preview.json()["data"]["url"])).content == b"synthetic version one"
            await _grant_customer_permission(client, owner_headers, assignee["id"], ["view", "download"],
                                             role_name="Assignee Download", resource="application_documents")
            download = await client.get(destination + "/download", headers=employee_headers)
            assert download.status_code == 200, download.text
            downloaded = await http.get(download.json()["data"]["url"])
            assert downloaded.status_code == 200 and downloaded.content == b"synthetic version one"
            assert downloaded.headers["content-disposition"].startswith("attachment;")
            assert await mock_db.audit_logs.count_documents({"event_type": "application_document_download", "metadata.result": "denied"}) == 1
            assert await mock_db.audit_logs.count_documents({"event_type": "application_document_download", "metadata.result": "authorized"}) == 1
            expired = await client.post(path + "/upload-url", headers=headers, json=payload)
            assert expired.status_code == 200, expired.text
            expired_key = expired.json()["data"]["s3_key"]
            missing = await client.post(path, headers=headers, json={**payload, "s3_key": expired_key})
            assert missing.status_code == 422
            assert "Upload did not complete" in missing.json()["error"]["message"]
            for sensitive in (endpoint, expired_key, "X-Amz-", "afs-local-fixture"):
                assert sensitive not in missing.text
            await mock_db.application_document_upload_tickets.update_one({"_id": expired_key}, {"$set": {
                "expires_at": utc_now() - timedelta(seconds=1),
            }})
            rejected = await client.post(path, headers=headers, json={**payload, "s3_key": expired_key})
            assert rejected.status_code == 422
            expiring = storage.generate_presigned_download_url(keys[0], expires_in=1)
            await asyncio.sleep(3)
            assert (await http.get(expiring)).status_code == 403
    finally:
        for key in keys:
            s3.delete_object(Bucket=bucket, Key=key)
        s3.delete_bucket(Bucket=bucket)
