"""Reusable token lifecycle and attribution on disposable replica MongoDB."""
from datetime import timedelta
from uuid import uuid4

import pytest
import test_partner_shared_workflow as shared
from app.features.auth.models import User
from app.features.auth.repository import UserRepository
from app.features.customer.schemas import CompleteProfileRequest
from app.features.customer.service import CustomerService
from app.security.password import hash_password
from app.utils.datetime import utc_now
from bson import ObjectId
from test_partner_kyc import private_store as store_fixture
from test_partner_referrals import setup_referral

mock_db=shared.mock_db
partner_replica_db=shared.partner_replica_db
private_store=store_fixture
BASE="/api/v1/referral-partners/me/customer-links"

async def customer(client,db,index):
    user=User(mobile=f"98005500{index:02}",role="customer",password_hash=hash_password("InitialPass1!"))
    user.id=await UserRepository(db).insert(user)
    await CustomerService(db,None)._create_customer_from_profile(CompleteProfileRequest(full_name=f"Customer {index}"),user,converted_from_lead_id=None)
    login=await client.post("/api/v1/auth/login",json={"mobile":user.mobile,"password":"InitialPass1!"})
    assert login.status_code==200,login.text
    return user,{"Authorization":"Bearer "+login.json()["data"]["access_token"]}

async def create(client,headers,product):
    result=await client.post(BASE,headers=headers,json={"product_id":product["product_id"]})
    assert result.status_code==200,result.text
    row=result.json()["data"]
    return row,row["path"].split("/")[-1]

async def action(client,headers,row,value):
    return await client.post(BASE+f"/{row['id']}/action",headers=headers,json={"action":value,"version":row.get("lifecycle_version",0)})

async def test_reusable_lifecycle_keeps_history_and_original_deadline(client,mock_db,owner_headers,private_store,monkeypatch):
    partner,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    link,token=await create(client,headers,product)
    listing=(await client.get(BASE,headers=headers)).json()["data"]
    assert listing[0]["path"]==link["path"]
    assert "token_hash" not in str(listing) and "token_encrypted" not in str(listing)
    originals=[]
    for index in (1,2):
        user,auth=await customer(client,mock_db,index)
        claim=await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json={"request_key":str(uuid4()),"customer_consent":True})
        assert claim.status_code==200,claim.text
        aid=claim.json()["data"]["application_id"]
        again=await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json={"request_key":str(uuid4()),"customer_consent":True})
        assert again.json()["data"]["application_id"]==aid
        row=await mock_db.applications.find_one({"_id":ObjectId(aid)})
        assert row["user_id"]==user.id and row["product_id"]==product["product_id"]
        assert row["partner_attribution"]["partner_id"]==partner["id"] and row["partner_attribution"]["link_id"]==link["id"]
        originals.append(row)
    assert await mock_db.applications.count_documents({})==2
    ledger={"partner_id":partner["id"],"application_id":str(originals[0]["_id"]),"amount":123}
    ledger["_id"]=(await mock_db.commission_entries.insert_one(ledger)).inserted_id
    expired=await action(client,headers,link,"expire");assert expired.status_code==200,expired.text
    expired=expired.json()["data"];assert expired["status"]=="expired"
    assert (await action(client,headers,link,"reactivate")).status_code==409
    assert (await client.get(f"/api/v1/partner-links/{token}")).status_code==404
    user,auth=await customer(client,mock_db,3)
    assert (await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json={"request_key":str(uuid4()),"customer_consent":True})).status_code==404
    reactivated=await action(client,headers,expired,"reactivate");assert reactivated.status_code==200,reactivated.text
    active=reactivated.json()["data"];assert active["expires_at"]==link["expires_at"] and active["path"]==link["path"]
    assert (await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json={"request_key":str(uuid4()),"customer_consent":True})).status_code==200
    deleted=await action(client,headers,active,"delete");assert deleted.status_code==200
    assert (await client.get(f"/api/v1/partner-links/{token}")).status_code==404
    assert (await action(client,headers,deleted.json()["data"],"reactivate")).status_code==409
    assert any(row["status"]=="deleted" for row in (await client.get(BASE,headers=headers)).json()["data"])
    for row in originals:
        assert await mock_db.applications.find_one({"_id":row["_id"]})==row
    assert await mock_db.commission_entries.find_one({"_id":ledger["_id"]})==ledger

@pytest.mark.parametrize("change",["deadline","revoked","blocked","suspended","kyc","agreements"])
async def test_unusable_tokens_and_reactivation_never_bypass_policy(client,mock_db,owner_headers,private_store,monkeypatch,change):
    partner,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    link,token=await create(client,headers,product)
    if change=="deadline":
        await mock_db.partner_customer_links.update_one({"_id":ObjectId(link["id"])},{"$set":{"expires_at":utc_now()-timedelta(seconds=1)}})
    elif change=="revoked":
        assert (await client.post(f"/api/v1/referral-partners/portal/customer-links/{link['id']}/revoke",headers=owner_headers)).status_code==200
    elif change=="blocked":
        await mock_db.referral_partners.update_one({"_id":ObjectId(partner["id"])},{"$set":{"referral_activity_blocked":True}})
    elif change=="suspended":
        assert (await client.post(f"/api/v1/referral-partners/{partner['id']}/deactivate",headers=owner_headers)).status_code==200
    elif change=="kyc":
        await mock_db.referral_partners.update_one({"_id":ObjectId(partner["id"])},{"$set":{"kyc_status":"pending"}})
    else:
        await mock_db.partner_agreement_acceptances.delete_many({"partner_id":partner["id"]})
    assert (await client.get(f"/api/v1/partner-links/{token}")).status_code==404
    assert (await action(client,headers,link,"reactivate")).status_code in (403,409)
    assert await mock_db.applications.count_documents({})==0

async def test_legacy_hash_only_links_and_cross_partner_ownership(client,mock_db,owner_headers,private_store,monkeypatch):
    _partner,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    link,token=await create(client,headers,product)
    _user,auth=await customer(client,mock_db,1)
    await mock_db.partner_customer_links.update_one({"_id":ObjectId(link["id"])},{"$unset":{"token_encrypted":"","lifecycle_version":""},"$set":{"status":"used","used_by":"historical-customer"}})
    assert (await client.get(BASE,headers=headers)).json()["data"][0]["path"] is None
    assert (await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json={"request_key":str(uuid4()),"customer_consent":True})).status_code==200
    from test_referral_partner_management import _create_and_approve_partner
    _,other=await _create_and_approve_partner(client,mock_db,owner_headers,mobile="9700096611")
    assert (await action(client,other,link,"delete")).status_code==404
    assert not (await mock_db.partner_customer_links.find_one({"_id":ObjectId(link["id"])}))["is_deleted"]
    assert (await client.post(BASE+f"/{link['id']}/action",headers=auth,json={"action":"delete","version":0})).status_code==403


async def test_concurrent_customers_retry_without_duplicates_or_context_spoofing(client,mock_db,owner_headers,private_store,monkeypatch):
    import asyncio
    _,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    link,token=await create(client,headers,product)
    users=[await customer(client,mock_db,index) for index in (1,2)]
    bodies=[{"request_key":str(uuid4()),"customer_consent":True,"partner_id":str(ObjectId()),"product_id":str(ObjectId())} for _ in users]
    async def apply(index):
        response=await client.post(f"/api/v1/partner-links/{token}/claim",headers=users[index][1],json=bodies[index])
        for attempt in range(8):
            if response.status_code!=409:break
            await asyncio.sleep(.05 * (attempt + 1))
            response=await client.post(f"/api/v1/partner-links/{token}/claim",headers=users[index][1],json=bodies[index])
        assert response.status_code==200,response.text
        return response.json()["data"]["application_id"]
    ids=await asyncio.gather(apply(0),apply(1),return_exceptions=True)
    assert all(isinstance(aid,str) for aid in ids),ids
    assert len(set(ids))==2 and await mock_db.applications.count_documents({})==2
    for index,aid in enumerate(ids):
        app=await mock_db.applications.find_one({"_id":ObjectId(aid)})
        assert app["user_id"]==users[index][0].id and app["product_id"]==product["product_id"]
        assert app["partner_attribution"]["link_id"]==link["id"]

async def test_inline_consent_is_stored_and_false_submission_is_rejected(client,mock_db,owner_headers,private_store,monkeypatch):
    _,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    _,token=await create(client,headers,product)
    _,auth=await customer(client,mock_db,1)
    resolved=(await client.get(f"/api/v1/partner-links/{token}")).json()["data"]
    assert resolved["product_id"]==product["product_id"] and resolved["partner_name"]
    body={"request_key":str(uuid4()),"customer_consent":False}
    denied=await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json=body)
    assert denied.status_code==422
    assert await mock_db.applications.count_documents({})==0
    body["customer_consent"]=True
    accepted=await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json=body)
    aid=accepted.json()["data"]["application_id"]
    row=await mock_db.applications.find_one({"_id":ObjectId(aid)})
    assert row["partner_attribution"]["customer_authorized"] is True
    assert row["partner_attribution"]["customer_consent_at"]
    detail=(await client.get(f"/api/v1/applications/{aid}",headers=auth)).json()["data"]
    assert detail["referral_authorization"] is True
    await mock_db.applications.update_one({"_id":ObjectId(aid)},{"$set":{"customer_id":None,"pending_profile":{"full_name":"Preserved draft name","pan_number":"never expose"}}})
    refreshed=(await client.get(f"/api/v1/applications/{aid}",headers=auth)).json()["data"]
    assert refreshed["pending_profile"]=={"full_name":"Preserved draft name"}
    denied=await client.post(f"/api/v1/applications/{aid}/submit",headers=auth,json={"referral_consent":False})
    assert denied.status_code==422 and "authorization" in denied.text.lower()
    await mock_db.applications.update_one({"_id":ObjectId(aid)},{"$set":{"partner_attribution.customer_authorized":False}})
    denied=await client.post(f"/api/v1/applications/{aid}/submit",headers=auth,json={"referral_consent":True})
    assert denied.status_code==422
    assert (await mock_db.applications.find_one({"_id":ObjectId(aid)}))["status"]=="draft"

async def test_legacy_draft_requires_real_consent_instead_of_defaulting_true(client,mock_db,owner_headers,private_store,monkeypatch):
    _,headers,product=await setup_referral(client,mock_db,owner_headers,private_store,monkeypatch)
    _,token=await create(client,headers,product)
    _,auth=await customer(client,mock_db,1)
    accepted=await client.post(f"/api/v1/partner-links/{token}/claim",headers=auth,json={"request_key":str(uuid4()),"customer_consent":True})
    aid=accepted.json()["data"]["application_id"]
    row=await mock_db.applications.find_one({"_id":ObjectId(aid)})
    await mock_db.application_form_definitions.update_one({"_id":ObjectId(row["form_definition_id"])},{"$set":{"required_documents":[]}})
    await mock_db.applications.update_one({"_id":ObjectId(aid)},{"$unset":{"partner_attribution.customer_authorized":"","partner_attribution.customer_consent_at":""},"$set":{"form_data":{"loan_amount":100000}}})
    detail=(await client.get(f"/api/v1/applications/{aid}",headers=auth)).json()["data"]
    assert detail["referral_authorization"] is False
    denied=await client.post(f"/api/v1/applications/{aid}/submit",headers=auth,json={})
    assert denied.status_code==422
    result=await client.post(f"/api/v1/applications/{aid}/submit",headers=auth,json={"referral_consent":True})
    assert result.status_code==200,result.text
    saved=await mock_db.applications.find_one({"_id":ObjectId(aid)})
    assert saved["partner_attribution"]["customer_authorized"] is True and saved["partner_attribution"]["customer_consent_at"]
