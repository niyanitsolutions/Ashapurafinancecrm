# ruff: noqa: F811
"""Targeted read models and follow-up date contracts on disposable MongoDB."""
from datetime import UTC, datetime

from app.core.pagination import PageParams
from app.features.auth.models import User
from app.features.referral_partner_management.finance_router import owner_rules
from bson import ObjectId
from test_daily_operations import BASE, create, follow_payload  # noqa: F401
from test_partner_daily_commission_workflow import mock_db as mongo_fixture
from test_partner_daily_commission_workflow import partner_replica_db as replica_fixture
from test_partner_daily_commission_workflow import private_store as store_fixture

mock_db = mongo_fixture
partner_replica_db = replica_fixture
private_store = store_fixture

async def test_commission_grouping_identity_defaults_and_pagination(mock_db):
    from types import SimpleNamespace
    partners = [str(ObjectId()),str(ObjectId())]
    for index,pid in enumerate(partners):
        await mock_db.referral_partners.insert_one({"_id":ObjectId(pid),"user_id":str(ObjectId()),"full_name":"Same Name","partner_code":f"P{index}"})
    for partner in [*partners,None]:
        for index in range(5):
            await mock_db.commission_rules.insert_one({"request_key":str(ObjectId()),"portal_rule":True,"is_deleted":False,"partner_id":partner,"product_id":str(ObjectId()),"status":"inactive" if index==0 else "active","created_at":datetime.now(UTC)})
    owner=User(id=str(ObjectId()),mobile="9000000001",role="owner")
    result=await owner_rules(SimpleNamespace(db=mock_db),owner,PageParams(1,2,None,"asc",None),True,None,"","")
    assert result.meta.pagination.total==3
    assert len(result.data)==2
    assert all(row["versions"]==5 and row["product_count"]==5 for row in result.data)
    second=await owner_rules(SimpleNamespace(db=mock_db),owner,PageParams(2,2,None,"asc",None),True,None,"","")
    assert len({row["id"] for row in [*result.data,*second.data]})==3
    filtered=await owner_rules(SimpleNamespace(db=mock_db),owner,PageParams(1,20,None,"asc",None),True,None,"p0","inactive")
    assert filtered.meta.pagination.total==1 and filtered.data[0]["id"]==partners[0]
    assert filtered.data[0]["versions"]==1

async def test_followup_remarks_date_changes_only_on_successful_content_save(client,mock_db,owner_headers,follow_payload,monkeypatch):
    record=await create(client,owner_headers,"follow-ups",follow_payload)
    monkeypatch.setattr("app.features.daily_operations.service.utc_now",lambda:datetime(2026,12,18,19,0,tzinfo=UTC))
    endpoint=f"{BASE}/follow-ups/{record['id']}"
    before=await mock_db.daily_follow_ups.find_one({"_id":ObjectId(record["id"])})
    unchanged=await client.patch(endpoint,json={**follow_payload,"version":record["version"]},headers=owner_headers)
    assert unchanged.status_code==200,unchanged.text
    after=await mock_db.daily_follow_ups.find_one({"_id":before["_id"]})
    assert after==before
    updated=await client.patch(endpoint,json={**follow_payload,"remarks":"Changed remarks","version":record["version"]},headers=owner_headers)
    assert updated.status_code==200,updated.text
    saved=updated.json()["data"]
    assert saved["remarks_date"] == "2026-12-19" # UTC rollover uses IST
    assert len(saved["history"])==len(record["history"])+1
    invalid=await client.patch(endpoint,json={**follow_payload,"status":"REJECTED","version":saved["version"]},headers=owner_headers)
    assert invalid.status_code>=400
    stable=await mock_db.daily_follow_ups.find_one({"_id":before["_id"]})
    await client.get(endpoint,headers=owner_headers)
    assert await mock_db.daily_follow_ups.find_one({"_id":before["_id"]})==stable


async def test_collection_groups_exact_user_links_without_profile_reference(mock_db):
    from app.features.leads.document_collection import CollectionFilters, grouped
    from test_unified_operations import seed_identity
    customer, application = await seed_identity(mock_db,"Same Name")
    for index in range(6):
        row=application.model_dump(exclude={"id"})
        row.update(customer_id=None,application_code=f"MISSING-PROFILE-{index}",status="draft" if index%2 else "submitted")
        await mock_db.applications.insert_one(row)
    other_user=str(ObjectId())
    await mock_db.users.insert_one({"_id":ObjectId(other_user),"mobile":"9000070002","role":"customer","is_deleted":False})
    other=application.model_dump(exclude={"id"})
    other.update(user_id=other_user,customer_id=None,application_code="SAME-NAME-OTHER")
    await mock_db.applications.insert_one(other)
    actor=User(id=str(ObjectId()),mobile="9000000001",role="owner")
    result=await grouped(mock_db,actor,CollectionFilters(),1,200,None)
    assert result.data["total"]==2
    parent=next(row for row in result.data["items"] if row["id"]==customer.require_id())
    assert parent["application_count"]==7
    ids=[]
    for page in range(1,5):
        children=await grouped(mock_db,actor,CollectionFilters(),page,2,customer.require_id())
        assert children.data["total"]==7
        ids.extend(row["id"] for row in children.data["items"])
    assert len(set(ids))==7
    # Without any submitted profile, exact authentication identity still groups drafts.
    await mock_db.customers.delete_one({"_id":ObjectId(customer.require_id())})
    await mock_db.applications.update_many({"user_id":application.user_id},{"$set":{"customer_id":None}})
    result=await grouped(mock_db,actor,CollectionFilters(),1,200,None)
    assert result.data["total"]==2
    parent=next(row for row in result.data["items"] if row["id"]=="account:"+application.user_id)
    assert parent["application_count"]==7


async def test_followup_status_and_next_date_are_real_changes(client,mock_db,owner_headers,follow_payload,monkeypatch):
    payload={**follow_payload,"due_date":"2027-01-30"}
    row=await create(client,owner_headers,"follow-ups",payload)
    for day,change in [(19,{"due_date":"2027-02-01"}),(20,{"status":"REJECTED","rejection_reason":"Synthetic reason","due_date":None}),(21,{"remarks":"Later remarks","next_action":"Owner review"})]:
        monkeypatch.setattr("app.features.daily_operations.service.utc_now",lambda day=day:datetime(2026,12,day,1,tzinfo=UTC))
        payload.update(change)
        response=await client.patch(f"{BASE}/follow-ups/{row['id']}",json={**payload,"version":row["version"]},headers=owner_headers)
        assert response.status_code==200,response.text
        updated=response.json()["data"]
        assert updated["remarks_date"]==f"2026-12-{day}"
        assert len(updated["history"])==len(row["history"])+1
        row=updated

async def test_grouped_rules_retain_owner_authorization(client,employee_headers):
    response=await client.get("/api/v1/referral-partners/portal/financial-rules?grouped=true",headers=employee_headers)
    assert response.status_code==403
