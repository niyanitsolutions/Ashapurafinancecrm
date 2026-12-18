"""Read-only production-bundle page loading against owned local data."""

import asyncio
import json
import os
import socket
from pathlib import Path

import pytest
from test_global_financial_visibility import global_world as world_fixture
from test_portal_sync_visibility import mock_db as mongo_fixture
from test_portal_sync_visibility import partner_replica_db as replica_fixture
from test_portal_sync_visibility import private_store as store_fixture

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture
sync_world = world_fixture


@pytest.mark.skipif(
    os.environ.get("AFS_UNIFIED_TRANSFER_BROWSER_CHECK") != "1",
    reason="Opt-in isolated synchronization browser journey",
)
async def test_transfer_round_trips_and_badges_at_four_widths(
    client, sync_world, mock_redis, mock_db, monkeypatch
):
    import uvicorn

    root = Path(__file__).resolve().parents[2]
    node = root / "frontend/node_modules/.cache/voice-node22/node.exe"
    assert (root / "frontend/dist/index.html").is_file()
    ports = []
    for _ in range(2):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            ports.append(listener.getsockname()[1])
    api_port, ui_port = ports
    server = uvicorn.Server(
        uvicorn.Config(
            client._transport.app,
            host="127.0.0.1",
            port=api_port,
            log_level="error",
            lifespan="off",
        )
    )
    task = asyncio.create_task(server.serve())
    ui = await asyncio.create_subprocess_exec(
        str(node),
        "node_modules/vite/bin/vite.js",
        "preview",
        "--host",
        "127.0.0.1",
        "--port",
        str(ui_port),
        "--strictPort",
        cwd=root / "frontend",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    browser = None
    eligibility_worker = None
    try:
        for _ in range(100):
            if server.started:
                break
            await asyncio.sleep(0.05)
        assert server.started
        from app.features.auth.models import User
        from app.features.customer.models import ApplicationDocument
        from app.features.daily_operations.schemas import FollowUpInput
        from app.features.daily_operations.service import DailyOperationsService
        from bson import ObjectId
        from test_daily_operations import grant

        employees = await mock_db.employees.find({"employee_code": {"$in": ["TEST-0","TEST-1","TEST-2"]}}).to_list(3)
        by_code = {row["employee_code"]:row for row in employees}
        a_employee,b_employee = by_code["TEST-0"],by_code["TEST-1"]
        for employee in [a_employee,b_employee]:
            await grant(mock_db,{"id":str(employee["_id"])},"follow-ups",["view","create","edit","export"])
        owner = User.model_validate(await mock_db.users.find_one({"mobile":"9000000001"}))
        worlds=[]
        for index in range(4):
            original=await mock_db.applications.find_one({"_id":ObjectId(sync_world["apps"][index*2]["id"])})
            draft={key:value for key,value in original.items() if key!="_id"}
            draft.update(application_code=f"TRANSFER-UI-{index}",creation_key=str(ObjectId()),status="submitted",submitted_at=None)
            draft["partner_attribution"]={**draft["partner_attribution"],"request_key":str(ObjectId())}
            inserted=await mock_db.applications.insert_one(draft)
            doc=ApplicationDocument(application_id=str(inserted.inserted_id),document_type_id=str(ObjectId()),file_name=f"transfer-proof-{index}.pdf",s3_key=f"synthetic-transfer/{inserted.inserted_id}/proof.pdf",content_type="application/pdf",verification_status="verified")
            result=await mock_db.application_documents.insert_one(doc.model_dump(by_alias=True,exclude={"id"}))
            row=await DailyOperationsService(mock_db).save("follow-ups",FollowUpInput(date="2026-12-18",remarks_date="2026-12-18",customer_name=f"Browser Daily {index}",customer_number=f"98300990{index:02}",loan_type="Personal Loan",bank="Synthetic Global Bank",remarks="Original daily remarks",next_action="Call customer",status="NEXT FOLLOW UP",due_date="2027-02-01",assigned_to=str(a_employee["_id"]),employee_name=a_employee["display_name"]),owner)
            worlds.append({"app_id":str(inserted.inserted_id),"app_code":draft["application_code"],"customer_id":original["customer_id"],"daily_id":row["id"],"daily_name":row["customer_name"],"a_id":str(a_employee["_id"]),"b_id":str(b_employee["_id"]),"doc_id":str(result.inserted_id),"financial_app_id":original["_id"].__str__()})
        # An owned signed-object test double: real document authorization remains
        # on the existing API, while synthetic object bytes never contact AWS.
        import base64
        import hashlib
        import hmac
        import secrets
        import time
        from urllib.parse import urlencode

        from fastapi.responses import Response
        secret = secrets.token_bytes(32)
        def signature(key, expiry):
            return hmac.new(secret, f"{key}:{expiry}".encode(), hashlib.sha256).hexdigest()
        def private_download(key, **kwargs):
            expiry = int(time.time()) + 300
            return f"http://127.0.0.1:{ui_port}/api/v1/test-transfer-storage?" + urlencode({"key":key,"expiry":expiry,"signature":signature(key,expiry)})
        async def object_content(key: str, expiry: int, signature: str):
            expected = hmac.new(secret, f"{key}:{expiry}".encode(), hashlib.sha256).hexdigest()
            if expiry < time.time() or not hmac.compare_digest(expected, signature):
                return Response(status_code=403)
            if key.lower().endswith(".pdf"):
                return Response(b"%PDF-1.4\n% synthetic test document\n%%EOF",media_type="application/pdf")
            return Response(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="),media_type="image/png")
        client._transport.app.add_api_route("/api/v1/test-transfer-storage",object_content,methods=["GET"])
        monkeypatch.setattr("app.features.customer.service.generate_presigned_download_url",private_download)
        async def run_eligibility_worker():
            from app.features.daily_operations.reeligible import reconcile_reeligible
            while True:
                await reconcile_reeligible(mock_db)
                await asyncio.sleep(0.2)
        eligibility_worker = asyncio.create_task(run_eligibility_worker())
        apps=sync_world["apps"]
        for index, width in enumerate([390, 768, 1366, 1920]):
            # Each viewport uses that Partner's own two existing ledgers.
            env_apps = apps[index * 2 : index * 2 + 2]
            # Only test-double rate-limit counters are reset between independent
            # viewport journeys; the production limiter remains enabled.
            await mock_redis.delete("rate_limit:/api/v1/auth/login:127.0.0.1")
            # Each width is an independent journey with four logins per mobile.
            # Avoid accumulating all four journeys in the same 15-minute bucket.
            # This collection belongs exclusively to the disposable fixture DB.
            await mock_db.auth_pin_limits.delete_many({})
            env = dict(
                os.environ,
                AFS_SYNC_API_PORT=str(api_port),
                AFS_SYNC_UI_PORT=str(ui_port),
                AFS_SYNC_WIDTH=str(width),
                AFS_SYNC_APPS=json.dumps([{key:item[key] for key in ["id","application_code","mobile","name","customer_id"]} for item in env_apps]),
                AFS_TRANSFER_WORLD=json.dumps(worlds[index]),
            )
            browser = await asyncio.create_subprocess_exec(
                str(node),
                str(root / "scripts/unified-transfer-workflows-check.mjs"),
                cwd=root,
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
            output, _ = await asyncio.wait_for(browser.communicate(), 540)
            assert browser.returncode == 0, output.decode(errors="replace")
            result = json.loads(output)
            assert result["journeys"] == 6 and result["width"] == width
    finally:
        if eligibility_worker:
            eligibility_worker.cancel()
            try:
                await eligibility_worker
            except asyncio.CancelledError:
                pass
        if browser and browser.returncode is None:
            browser.kill()
            await browser.wait()
        ui.terminate()
        await ui.wait()
        server.should_exit = True
        await task
