"""Bounded, allowlisted activity references; never return notes or audit metadata."""

from copy import deepcopy

from bson import ObjectId

from app.constants.roles import OWNER
from app.features.dashboard.analytics import period
from app.features.dashboard.ownership_projection import oid
from app.features.leads.constants import LeadActivityType


async def actor_labels(db, events):
    ids = list({event.get("actor_ref") for event in events if event.get("actor_ref")})
    employees = await db.employees.find({"user_id": {"$in": ids}, "is_deleted": False}, {"user_id": 1, "display_name": 1}).limit(len(ids) or 1).to_list(len(ids) or 1)
    owners = await db.owner_profiles.find({"user_id": {"$in": ids}, "is_deleted": False}, {"user_id": 1, "full_name": 1}).limit(len(ids) or 1).to_list(len(ids) or 1)
    names = {row["user_id"]: row["display_name"] for row in employees}
    names.update({row["user_id"]: row["full_name"] for row in owners})
    unknown = [ObjectId(value) for value in ids if value not in names and ObjectId.is_valid(value)]
    identities = await db.users.find({"_id": {"$in": unknown}}, {"role": 1}).limit(len(unknown) or 1).to_list(len(unknown) or 1)
    names.update({str(row["_id"]): "Customer" if row.get("role") == "customer" else "Referral Partner" if row.get("role") == "referral_partner" else "Staff (profile unavailable)" for row in identities})
    return [{**event, "actor": names.get(event.get("actor_ref"), "System" if not event.get("actor_ref") else "Staff (profile unavailable)")} for event in events]


async def recent_activities(db, actor, filters, employee, plans):
    streams = []
    own_event = {"created_by": actor.require_id()} if actor.role != OWNER else {}
    allow_transfer = False
    for collection, raw in plans:
        prefix, branches = deepcopy(raw[:-1]), raw[-1]["$facet"]
        if collection == "leads" and "fresh" in branches:
            # Activity date, not the parent's creation date.
            prefix[0]["$match"].pop("created_at", None)
            for part in prefix:
                if "$unionWith" in part and part["$unionWith"]["coll"] == "leads":
                    part["$unionWith"]["pipeline"][0]["$match"].pop("created_at", None)
            streams.append(("lead_activities", [
                {"$match": {"is_deleted": {"$ne": True}, "event_type": {"$in": list(LeadActivityType.ALL)}, **own_event, **period(filters, "created_at")}},
                {"$lookup": {"from": "leads", "let": {"id": oid("$lead_id")}, "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, *prefix, {"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, {"$project": {"lead_code": 1}}], "as": "parent"}},
                {"$unwind": "$parent"},
                {"$project": {"_id": 0, "id": {"$concat": ["lead:", {"$toString": "$_id"}]}, "at": "$created_at", "actor_ref": "$created_by", "event": "$event_type", "module": {"$literal": "Leads"}, "reference": "$parent.lead_code", "route": {"$concat": ["/leads/", "$lead_id"]}}},
            ]))
            allow_transfer = True
        elif collection == "application_workflows" and ("disbursements" in branches or "issued" in branches):
            loan = "disbursements" in branches
            streams.append(("application_status_history", [
                {"$match": {"is_deleted": {"$ne": True}, **own_event, **period(filters, "created_at")}},
                {"$lookup": {"from": collection, "let": {"id": oid("$application_workflow_id")}, "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, *prefix, {"$project": {"case_code": 1}}], "as": "parent"}},
                {"$unwind": "$parent"},
                {"$project": {"_id": 0, "id": {"$concat": ["case:", {"$toString": "$_id"}]}, "at": "$created_at", "actor_ref": "$created_by", "event": {"$concat": ["Status: ", "$to_status"]}, "module": {"$literal": "Loan Management" if loan else "Insurance"}, "reference": "$parent.case_code", "route": {"$concat": ["/loan-management/cases/" if loan else "/insurance-cases/", "$application_workflow_id"]}}},
            ]))
        elif collection == "applications" and "submitted" in branches:
            streams.append(("audit_logs", [
                {"$match": {"event_type": "application_submitted", **({"user_id": actor.require_id()} if actor.role != OWNER else {}), **period(filters, "created_at")}},
                {"$lookup": {"from": "applications", "let": {"id": oid("$metadata.application_id")}, "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, *prefix, {"$project": {"application_code": 1}}], "as": "parent"}},
                {"$unwind": "$parent"},
                {"$project": {"_id": 0, "id": {"$concat": ["submission:", {"$toString": "$_id"}]}, "at": "$created_at", "actor_ref": "$user_id", "event": {"$literal": "Application submitted"}, "module": {"$literal": "Applications"}, "reference": "$parent.application_code", "route": {"$concat": ["/applications/", "$metadata.application_id"]}}},
            ]))
        elif collection == "daily_follow_ups":
            allow_transfer = True
            # Count-only plans omit history. Restore it only inside this private
            # projection, unwind, then immediately select safe event fields.
            if prefix and prefix[0] == {"$project": {"history": 0}}:
                prefix = prefix[1:]
            if prefix and "$match" in prefix[-1]:
                prefix[-1]["$match"].pop("date", None)
                prefix[-1]["$match"].pop("disbursed_at", None)
            streams.append((collection, [*prefix,
                {"$unwind": {"path": "$history", "includeArrayIndex": "history_index"}},
                {"$match": {**({"history.actor_id": actor.require_id()} if actor.role != OWNER else {}), **period(filters, "history.at")}},
                {"$project": {"_id": 0, "id": {"$concat": ["daily:", {"$toString": "$_id"}, ":", {"$toString": "$history_index"}]}, "at": "$history.at", "actor_ref": "$history.actor_id", "event": {"$literal": "Follow-up updated"}, "module": {"$literal": "Daily Update"}, "reference": {"$ifNull": ["$lead_code", "$customer_name"]}, "route": {"$concat": ["/daily-operations/follow-ups?record=", {"$toString": "$_id"}]}}},
            ]))
        elif collection == "invoices":
            prefix[0]["$match"].pop("invoice_date", None)
            streams.append(("audit_logs", [
                {"$match": {"event_type": {"$in": ["invoice_" + action for action in ("created", "updated", "duplicated", "replacement_draft_created", "issued", "paid", "partially_paid", "cancelled", "correction_finalized")]},
                    **({"user_id": actor.require_id()} if actor.role != OWNER else {}), **period(filters, "created_at")}},
                {"$lookup": {"from": "invoices", "let": {"id": oid("$metadata.invoice_id")}, "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, *prefix, {"$project": {"invoice_number": 1}}], "as": "parent"}},
                {"$unwind": "$parent"},
                {"$project": {"_id": 0, "id": {"$concat": ["invoice:", {"$toString": "$_id"}]}, "at": "$created_at", "actor_ref": "$user_id", "event": "$event_type", "module": {"$literal": "Invoices"}, "reference": "$parent.invoice_number", "route": {"$concat": ["/invoices/", "$metadata.invoice_id"]}}},
            ]))
    if allow_transfer and not (filters.product_category or filters.source_id):
        transfer_scope = {}
        if employee:
            transfer_scope = {"$or": [{"metadata.employee_id": employee}, {"metadata.previous_employee_id": employee}]}
        streams.append(("audit_logs", [
            {"$match": {"event_type": "employee_work_transferred", **({"user_id": actor.require_id()} if actor.role != OWNER else {}), **transfer_scope, **period(filters, "created_at")}},
            {"$lookup": {"from": "employee_work_transfers", "let": {"id": oid("$metadata.transfer_id")}, "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, {"$project": {"code": 1}}], "as": "transfer"}},
            {"$project": {"_id": 0, "id": {"$concat": ["transfer:", {"$toString": "$_id"}]}, "at": "$created_at", "actor_ref": "$user_id", "event": {"$literal": "Work transferred"}, "module": {"$literal": "Transfers"}, "reference": {"$first": "$transfer.code"}, "route": {"$literal": None}}},
        ]))
    if not streams:
        return []
    collection, first = streams[0]
    bounds = [{"$match": {"at": {"$type": "date"}}}, {"$sort": {"at": -1, "id": 1}}, {"$limit": 20}]
    pipeline = [*first, *bounds]
    pipeline += [{"$unionWith": {"coll": name, "pipeline": [*stream, *bounds]}} for name, stream in streams[1:]]
    # Daily financial/workflow views can share a workspace. Event identity removes
    # duplicates without erasing original workspace or history records.
    pipeline += [{"$group": {"_id": "$id", "row": {"$first": "$$ROOT"}}}, {"$replaceRoot": {"newRoot": "$row"}}, *bounds]
    events = await db[collection].aggregate(pipeline, maxTimeMS=20000, allowDiskUse=True).to_list(20)
    return await actor_labels(db, events)
