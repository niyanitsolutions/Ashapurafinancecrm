"""Opt-in production-build browser: lifecycle, common link, real PIN/OTP context."""
import asyncio
import json
import os
import socket
from pathlib import Path

import pytest
import test_partner_link_management as links
from app.features.auth import pin_service
from app.features.auth.models import User
from app.features.auth.repository import UserRepository
from app.features.customer.schemas import CompleteProfileRequest
from app.features.customer.service import CustomerService
from app.features.integrations.airtel_iq import DEFAULTS
from app.features.referral_partner_management.indexes import (
    ensure_referral_partner_management_indexes,
)
from app.security.encryption import encrypt
from app.security.pin import hash_pin
from test_partner_referrals import setup_referral

mock_db=links.mock_db
partner_replica_db=links.partner_replica_db
private_store=links.private_store

def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1",0));return listener.getsockname()[1]

@pytest.mark.skipif(os.environ.get("AFS_LINK_BROWSER_CHECK")!="1",reason="Opt-in isolated local Chrome")
@pytest.mark.parametrize("width",[360,390,768,1366])
async def test_common_link_login_registration_and_lifecycle(client,mock_db,owner_headers,private_store,monkeypatch,width):
    import uvicorn
    await ensure_referral_partner_management_indexes(mock_db)
    partner,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    await mock_db.application_form_definitions.update_one({"product_id":product["product_id"]},{"$set":{"required_documents":[]}})
    common,_token=await links.create(client,headers,product)
    expired,_=await links.create(client,headers,product)
    assert (await links.action(client,headers,expired,"expire")).status_code==200
    deleted,_=await links.create(client,headers,product)
    assert (await links.action(client,headers,deleted,"delete")).status_code==200
    inactive,_=await links.create(client,headers,product)
    assert (await client.post(f"/api/v1/referral-partners/portal/customer-links/{inactive['id']}/revoke",headers=owner_headers)).status_code==200
    user=User(mobile="9800557791",role="customer",pin_hash=hash_pin("2468"),is_mobile_verified=True)
    user.id=await UserRepository(mock_db).insert(user)
    await CustomerService(mock_db,None)._create_customer_from_profile(CompleteProfileRequest(full_name="Existing Link Customer"),user,converted_from_lead_id=None)
    await mock_db.integration_configs.insert_one({"integration_type":"sms","provider":"airtel_iq","is_active":True,"is_enabled":True,"is_deleted":False,"config_encrypted":encrypt(json.dumps(DEFAULTS|{"customer_id":"dummy","username":"dummy","password":"dummy","contract_confirmed":"true"}))})
    sent=[]
    async def send(db, config, mobile, otp, reference):
        sent.append(otp);return {"success": True, "status": "accepted", "error": None}
    monkeypatch.setattr(pin_service,"submit",send)
    api_port,ui_port=port(),port();root=Path(__file__).resolve().parents[2];node=root/"frontend/node_modules/.cache/voice-node22/node.exe"
    server=uvicorn.Server(uvicorn.Config(client._transport.app,host="127.0.0.1",port=api_port,log_level="error",lifespan="off",timeout_graceful_shutdown=3))
    serving=asyncio.create_task(server.serve())
    ui=await asyncio.create_subprocess_exec(str(node),"node_modules/vite/bin/vite.js","preview","--host","127.0.0.1","--port",str(ui_port),"--strictPort",cwd=root/"frontend",stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.DEVNULL)
    browser=None
    try:
        for _ in range(100):
            if server.started:break
            await asyncio.sleep(.05)
        assert server.started
        seed={"width":width,"api":api_port,"ui":ui_port,"common":common,"expired":expired,"deleted":deleted,"inactive":inactive,"product":product["product_id"],"existing":user.mobile,"newMobile":"9800557792"}
        browser=await asyncio.create_subprocess_exec(str(node),str(root/"scripts/partner-link-management-ui-check.mjs"),cwd=root,env={**os.environ,"AFS_LINK_SEED":json.dumps(seed)},stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT)
        async def journey():
            output=[]
            while line:=await browser.stdout.readline():
                if line.startswith(b"NEED_MOCK_OTP"):
                    assert sent, "Registration must use the isolated mocked OTP transport"
                    otp=sent[-1]
                    browser.stdin.write((otp+"\n").encode());await browser.stdin.drain()
                else:output.append(line.decode(errors="replace"))
            await browser.wait();return "".join(output)
        output=await asyncio.wait_for(journey(),240)
        assert browser.returncode==0,output
        print(output,flush=True)
        applications=await mock_db.applications.find({"partner_attribution.link_id":common["id"]}).to_list(None)
        assert len(applications)==2 and len({row["user_id"] for row in applications})==2
        assert all(row["product_id"]==product["product_id"] and row["partner_attribution"]["partner_id"]==partner["id"] and row["status"]=="submitted" for row in applications)
        assert await mock_db.customers.count_documents({})==2
        assert {row["full_name"] async for row in mock_db.customers.find({})}=={"Existing Link Customer","New Link Customer"}
        assert await mock_db.users.count_documents({"role":"customer"})==2
    finally:
        if browser and browser.returncode is None:browser.kill();await browser.wait()
        ui.terminate();await ui.wait();server.should_exit=True;await asyncio.wait_for(serving,15)
