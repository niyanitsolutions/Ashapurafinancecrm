"""Real loopback MongoDB transfer placement, complete-data and badge contracts."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.features.auth.models import User
from app.features.daily_operations.catalog import install_catalog
from app.features.daily_operations.router import Filters, follow_up_counts
from app.features.daily_operations.schemas import FollowUpInput
from app.features.daily_operations.service import DailyOperationsService
from app.features.employee_transfers import views
from app.features.employee_transfers.schemas import Record, Save
from app.features.employee_transfers.service import Transfers
from app.features.leads.repository import LeadRepository
from bson import ObjectId
from test_daily_operations import grant
from test_employee_transfers import mock_db as db_fixture
from test_employee_transfers import partner_replica_db as replica_fixture
from test_employee_transfers import request, seed, update

mock_db = db_fixture
partner_replica_db = replica_fixture


async def daily(db, owner, employee, index=0):
    await install_catalog(db)
    return await DailyOperationsService(db).save("follow-ups", FollowUpInput(
        date="2026-12-18", remarks_date="2026-12-18", customer_name=f"Daily Prospect {index}",
        customer_number=f"98300000{index:02}", bank="Test Bank", loan_type="Personal Loan",
        status="NEXT FOLLOW UP", remarks="Original remarks", next_action="Call customer",
        due_date="2027-01-01", assigned_to=employee, employee_name="Employee 0",
    ), owner)


@pytest.mark.parametrize("stage,module", [("fresh", "fresh_leads"), ("assigned", "my_leads"), ("document_collection", "document_collection")])
async def test_owner_employee_round_trip_preserves_source_and_history(mock_db, stage, module):
    people, refs = await seed(mock_db)
    (a, aid), (b, bid), _, _ = people
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    await mock_db.leads.update_one({"_id": ObjectId(refs[0].record_id)}, {"$set": {"stage": stage}})
    service = Transfers(mock_db)
    tid = (await service.create(request(refs[:1], bid), owner))["transfer_ids"][0]
    assert (await service.work(tid, b))["lead_id"] == refs[0].record_id
    assert (await views.listing(mock_db, b))["items"] == (await views.listing(mock_db, b, daily=True))["items"]
    assert (await views.listing(mock_db, b, active_only=True, count_only=True))["total"] == 1
    assert await LeadRepository(mock_db).count_filtered(assigned_to=bid, stage=stage) == 0
    saved = await service.save(tid, update(refs[0]), b)
    current = await mock_db.leads.find_one({"_id": ObjectId(refs[0].record_id)})
    returned = (await service.create(request([Record(entity="lead", record_id=refs[0].record_id, version=current["version"])], aid), b))["transfer_ids"][0]
    row = await mock_db.employee_work_transfers.find_one({"_id": ObjectId(returned)})
    assert row["source_module"] == module and row["original_employee_id"] == aid
    assert await LeadRepository(mock_db).count_filtered(assigned_to=aid, stage=stage) >= 1
    assert (await views.listing(mock_db, b, active_only=True, count_only=True))["total"] == 0
    assert (await views.listing(mock_db, a, active_only=True, count_only=True))["total"] == 0
    assert (await service.work(returned, a))["id"] == saved["id"]
    # A transfer-generated follow-up for a Leads record must not become ordinary Daily work on return.
    assert (await DailyOperationsService(mock_db).list_records("follow-ups", owner))["total"] == 0
    assert len(await views.history(mock_db, returned, owner)) == 2
    assert await mock_db.leads.count_documents({}) == 3
    assert await mock_db.daily_follow_ups.count_documents({}) == 1


async def test_daily_round_trip_keeps_same_record_and_receivers_saved_updates(mock_db):
    people, _ = await seed(mock_db)
    (a, aid), (b, bid), _, _ = people
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    row = await daily(mock_db, owner, aid)
    for actor, eid in [(a, aid), (b, bid)]:
        await grant(mock_db, {"id": eid}, "follow-ups", ["view", "edit"])
    service = Transfers(mock_db)
    ref = Record(entity="daily", record_id=row["id"], version=row["version"])
    assert (await service.eligibility([ref], owner))[0]["eligible"]
    tid = (await service.create(request([ref], bid), owner))["transfer_ids"][0]
    assert (await DailyOperationsService(mock_db).list_records("follow-ups", b))["total"] == 0
    work = await service.work(tid, b)
    payload = Save.model_validate({**{key: work[key] for key in FollowUpInput.model_fields if key in work},
        "remarks": "Employee B saved these remarks", "due_date": "2027-02-01", "version": work["version"], "request_key": str(uuid4())})
    saved = await service.save(tid, payload, b)
    assert saved["id"] == row["id"]
    live = await mock_db.daily_follow_ups.find_one({"_id": ObjectId(row["id"])})
    returned = (await service.create(request([Record(entity="daily", record_id=row["id"], version=live["version"])], aid), b))["transfer_ids"][0]
    final = await service.work(returned, a)
    assert final["id"] == row["id"] and final["remarks"] == "Employee B saved these remarks"
    assert final["due_date"] == "2027-02-01"
    assert (await DailyOperationsService(mock_db).list_records("follow-ups", a))["total"] == 1
    assert len(final["history"]) >= 2
    assert await mock_db.daily_follow_ups.count_documents({}) == 1


async def test_badges_use_exact_authorized_list_queries_and_active_unique_transfers(mock_db):
    people, refs = await seed(mock_db)
    (a, _aid), (b, bid), _, _ = people
    owner = User(id=str(ObjectId()), mobile="9810000099", role="owner")
    for index in range(4):
        await daily(mock_db, owner, bid, index)
    await grant(mock_db, {"id": bid}, "follow-ups", ["view"])
    rows = await mock_db.daily_follow_ups.find({}).sort("customer_number", 1).to_list(4)
    await mock_db.daily_follow_ups.update_one({"_id": rows[1]["_id"]}, {"$set": {"status": "REJECTED", "rejection_reason": "Test"}})
    await mock_db.daily_follow_ups.update_one({"_id": rows[2]["_id"]}, {"$set": {"status": "Re-Eligible", "reeligible_state": "ready"}})
    await Transfers(mock_db).create(request(refs[:1], bid), a)
    # Actual existing financial predicates operate on canonical linked rows.
    from app.features.customer.models import Application, Customer
    from app.shared.base_document import BaseDocument
    customer_user = User(id=str(ObjectId()),mobile="9830000099",role="customer")
    await mock_db.users.insert_one({**customer_user.model_dump(by_alias=True),"_id":ObjectId(customer_user.require_id())})
    customer = Customer(id=str(ObjectId()),customer_code="BADGE-CUSTOMER",full_name="Financial Prospect",mobile=customer_user.mobile,user_id=customer_user.require_id(),primary_employee_id=bid)
    await mock_db.customers.insert_one({**customer.model_dump(by_alias=True),"_id":ObjectId(customer.require_id())})
    application = Application(id=str(ObjectId()),application_code="BADGE-APP",user_id=customer_user.require_id(),customer_id=customer.require_id(),product_category="loan",product_id=str(ObjectId()),form_definition_id=str(ObjectId()),assigned_to=bid,status="submitted")
    await mock_db.applications.insert_one({**application.model_dump(by_alias=True),"_id":ObjectId(application.require_id())})
    financial={**BaseDocument().model_dump(exclude={"id"}),"import_key":str(uuid4()),"date":datetime(2026,12,18,tzinfo=UTC),"remarks_date":datetime(2026,12,18,tzinfo=UTC),"customer_name":"Financial Prospect","customer_number":customer_user.mobile,"application_id":application.require_id(),"application_oid":ObjectId(application.require_id()),"customer_id":customer.require_id(),"customer_oid":ObjectId(customer.require_id()),"assigned_to":bid,"status":"DISBURSE","reeligible_state":"inactive","approved_amount":100000,"disbursed_amount":50000,"approved_bank_name":"Test Bank","disbursed_at":datetime(2026,1,1,tzinfo=UTC),"topup_enabled":True,"topup_period":"custom","topup_eligibility_date":datetime(2026,1,2,tzinfo=UTC)}
    await mock_db.daily_follow_ups.insert_one(financial)
    result = await follow_up_counts(b, mock_db, Filters())
    assert result.data == {"normal": 3, "reeligible": 1, "rejected": 1, "disburse": 1, "topup": 1, "transferred": 1}
    for workflow in ["normal", "reeligible", "rejected", "disburse", "topup"]:
        actual = await DailyOperationsService(mock_db).list_records("follow-ups", b, workflow=workflow, customer_view=workflow not in {"disburse", "topup"})
        assert result.data[workflow] == actual["total"]
    await mock_db.daily_follow_ups.update_one({"application_id": application.require_id()}, {"$set": {"topup_enabled": False}})
    changed = await follow_up_counts(b, mock_db, Filters())
    assert changed.data["disburse"] == 1 and changed.data["topup"] == 0
    filtered = await follow_up_counts(b, mock_db, Filters(search="Daily Prospect 0"))
    assert filtered.data["normal"] == 1 and filtered.data["transferred"] == 0, (filtered.data, [(row.get("customer_name"),row.get("customer_number"),row.get("status")) for row in await mock_db.daily_follow_ups.find({}).to_list(10)])


async def test_document_collection_http_document_access_follows_transfer_without_copying(client, mock_db, monkeypatch):
    from app.features.auth.dependencies import get_current_active_user
    from app.features.customer.models import Application, ApplicationDocument, Customer
    from app.features.leads.document_collection import CollectionFilters, grouped
    from test_unified_operations import seed_team

    owner, team = await seed_team(mock_db)
    a, b, other = [item[1] for item in team]
    aid, bid = team[0][0].require_id(), team[1][0].require_id()
    user = User(id=str(ObjectId()), mobile="9830000091", role="customer")
    await mock_db.users.insert_one({**user.model_dump(by_alias=True), "_id": ObjectId(user.require_id())})
    customer = Customer(id=str(ObjectId()),customer_code="DOC-TRANSFER-CUSTOMER",full_name="Document Prospect",mobile=user.mobile,user_id=user.require_id(),primary_employee_id=aid)
    await mock_db.customers.insert_one({**customer.model_dump(by_alias=True),"_id":ObjectId(customer.require_id())})
    app = Application(id=str(ObjectId()),application_code="DOC-TRANSFER-APP",user_id=user.require_id(),customer_id=customer.require_id(),assigned_to=aid,product_category="loan",product_id=str(ObjectId()),form_definition_id=str(ObjectId()),status="submitted")
    await mock_db.applications.insert_one({**app.model_dump(by_alias=True),"_id":ObjectId(app.require_id())})
    document_type=str(ObjectId())
    previous_document=ApplicationDocument(id=str(ObjectId()),application_id=app.require_id(),document_type_id=document_type,file_name="previous-pan-evidence.pdf",s3_key=f"applications/{app.require_id()}/previous-pan-evidence.pdf",content_type="application/pdf",verification_status="pending",is_current=False,doc_version=1)
    await mock_db.application_documents.insert_one({**previous_document.model_dump(by_alias=True),"_id":ObjectId(previous_document.require_id())})
    document = ApplicationDocument(id=str(ObjectId()),application_id=app.require_id(),document_type_id=document_type,file_name="pan-evidence.pdf",s3_key=f"applications/{app.require_id()}/pan-evidence.pdf",content_type="application/pdf",verification_status="verified",doc_version=2,replaces_document_id=previous_document.require_id())
    await mock_db.application_documents.insert_one({**document.model_dump(by_alias=True),"_id":ObjectId(document.require_id())})
    original = await mock_db.application_documents.find_one({"_id":ObjectId(document.require_id())})
    monkeypatch.setattr("app.features.customer.service.generate_presigned_download_url", lambda key, **kwargs: "https://test.invalid/private/"+key)
    service = Transfers(mock_db)
    tid = (await service.create(request([Record(entity="application",record_id=app.require_id(),version=1)],bid),owner))["transfer_ids"][0]
    assert (await grouped(mock_db,b,CollectionFilters(),1,200,None)).data["total"]==0
    endpoint=f"/api/v1/applications/{app.require_id()}/documents"
    actor_app=client._transport.app
    for actor,status in [(b,200),(a,403),(other,403)]:
        actor_app.dependency_overrides[get_current_active_user]=lambda actor=actor:actor
        response=await client.get(endpoint)
        assert response.status_code==status,response.text
        if status==200:
            assert response.json()["data"][0]["id"]==document.require_id()
            assert "pan-evidence.pdf" in response.json()["data"][0]["download_url"]
            versions=await client.get(f"{endpoint}/{document_type}/history")
            assert versions.status_code==200,versions.text
            assert {item["id"] for item in versions.json()["data"]}=={document.require_id(),previous_document.require_id()}
    work=await service.work(tid,b)
    payload={key:work[key] for key in FollowUpInput.model_fields if key in work}
    payload.update(bank="Test Bank",remarks="Receiver preserved documents",due_date="2027-02-01",next_action="Review",version=work["version"],request_key=str(uuid4()))
    payload.pop("banks",None)
    await service.save(tid,Save.model_validate(payload),b)
    live=await mock_db.applications.find_one({"_id":ObjectId(app.require_id())})
    returned=(await service.create(request([Record(entity="application",record_id=app.require_id(),version=live["version"])],aid),b))["transfer_ids"][0]
    assert (await grouped(mock_db,a,CollectionFilters(),1,200,None)).data["total"]==1
    actor_app.dependency_overrides[get_current_active_user]=lambda:a
    assert (await client.get(endpoint)).status_code==200
    assert (await service.work(returned,a))["remarks"]=="Receiver preserved documents"
    assert await mock_db.application_documents.find_one({"_id":original["_id"]})==original
    assert await mock_db.application_documents.count_documents({})==2
    assert await mock_db.applications.count_documents({})==1
    assert await mock_db.customers.count_documents({})==1
    from app.features.customer.ownership import CustomerOwnership

    cid=team[2][0].require_id()
    await CustomerOwnership(mock_db).reassign(customer.require_id(),cid,owner,enforce_eligibility=False)
    assert (await grouped(mock_db,other,CollectionFilters(),1,200,None)).data["total"]==1
    assert (await views.listing(mock_db,a,active_only=True,count_only=True))["total"]==0
    assert (await DailyOperationsService(mock_db).list_records("follow-ups",owner))["total"]==0


async def test_legacy_chain_origin_and_paginated_history_remain_compatible(mock_db):
    people,refs=await seed(mock_db)
    (a,aid),(b,bid),_,_=people
    service=Transfers(mock_db)
    tid=(await service.create(request(refs[:1],bid),a))["transfer_ids"][0]
    # Only the disposable fixture is changed to reproduce pre-metadata transfers.
    await mock_db.employee_work_transfers.update_one({"_id":ObjectId(tid)},{"$unset":{"source_module":"","original_employee_id":""}})
    immutable=await mock_db.employee_work_transfers.find_one({"_id":ObjectId(tid)})
    assert await LeadRepository(mock_db).count_filtered(assigned_to=bid,stage="fresh")==0
    await service.save(tid,update(refs[0]),b)
    live=await mock_db.leads.find_one({"_id":ObjectId(refs[0].record_id)})
    returned=(await service.create(request([Record(entity="lead",record_id=refs[0].record_id,version=live["version"])],aid),b))["transfer_ids"][0]
    assert await LeadRepository(mock_db).count_filtered(assigned_to=aid,stage="fresh")==3
    assert await mock_db.employee_work_transfers.find_one({"_id":ObjectId(tid)})==immutable
    history=await views.history(mock_db,returned,a,page=2,page_size=1)
    assert history["total"]==2 and len(history["items"])==1
    assert history["items"][0]["id"]==returned
    assert history["items"][0]["events"][0]["event"]=="created"


async def test_transfer_placement_preserves_document_collection_stage_budget(mock_db,monkeypatch):
    from app.features.leads.document_collection import CollectionFilters, grouped

    people,refs=await seed(mock_db)
    owner=User(id=str(ObjectId()),mobile="9810000099",role="owner")
    await Transfers(mock_db).create(request(refs[:1],people[1][1]),people[0][0])
    captured=[]
    original=type(mock_db.applications).aggregate
    def aggregate(collection,stages,**kwargs):
        if collection.name=="applications":captured.append(len(stages))
        return original(collection,stages,**kwargs)
    monkeypatch.setattr(type(mock_db.applications),"aggregate",aggregate)
    for group_key in [None,"application:test"]:
        for document_status in [None,"missing"]:
            await grouped(mock_db,owner,CollectionFilters(document_status=document_status,search="Prospect"),1,200,group_key)
    assert captured and max(captured)<=50,captured


async def test_count_api_enforces_existing_permissions_and_returns_six_counts(client,mock_db):
    from app.features.auth.dependencies import get_current_active_user

    await install_catalog(mock_db)
    app=client._transport.app
    for role in ["employee","customer","referral_partner"]:
        actor=User(id=str(ObjectId()),mobile="9830000088",role=role)
        app.dependency_overrides[get_current_active_user]=lambda actor=actor:actor
        response=await client.get("/api/v1/daily-operations/follow-up-counts")
        assert response.status_code==403,response.text
    owner=User(id=str(ObjectId()),mobile="9830000089",role="owner")
    app.dependency_overrides[get_current_active_user]=lambda:owner
    response=await client.get("/api/v1/daily-operations/follow-up-counts")
    assert response.status_code==200,response.text
    assert response.json()["data"]==dict.fromkeys(["normal","transferred","reeligible","disburse","topup","rejected"],0)
