"""Participant-only read models; filters run before pagination."""

import re

from app.features.daily_operations.follow_status import status_stage
from app.features.employee_transfers.service import Transfers
from app.utils.datetime import utc_now


def dto(row, own, state, current=False, daily=None):
    result = {
        "id": str(row["_id"]),
        **{
            key: row.get(key)
            for key in [
                "entity",
                "record_id",
                "code",
                "customer_name",
                "sender_id",
                "sender_name",
                "recipient_id",
                "recipient_name",
                "reason",
                "created_at",
                "sequence",
                "batch_id",
                "source_module",
                "original_employee_id",
            ]
        },
        "status": state.get("status", "pending"),
        "accepted_at": state.get("accepted_at"),
        "direction": "Outgoing"
        if own and row["sender_id"] == own
        else "Incoming"
        if own
        else "Administrative",
        "can_update": current and state.get("status") in {"pending", "accepted"},
        "can_transfer": current and state.get("status") == "accepted",
    }
    if daily is not None:
        result["daily"] = {
            key: daily.get(key)
            for key in [
                "customer_number",
                "loan_type",
                "bank",
                "banks",
                "status",
                "remarks",
                "due_date",
                "date",
                "reeligible_date",
                "employee_name",
            ]
        }
    return result


async def listing(
    db, actor, direction="all", status="", search="", daily=False, page=1, page_size=25, *, active_only=False, count_only=False, filters=None
):
    service = Transfers(db)
    employee = await service.employee(actor, owner=True)
    own = str(employee["_id"]) if employee else None
    scope = {"$or": [{"sender_id": own}, {"recipient_id": own}]} if own else {}
    if own and direction != "all":
        scope = {"recipient_id" if direction == "incoming" else "sender_id": own}
    if active_only and own:
        # The existing final active-placement check already requires this actor
        # to be the recipient. Narrow immutable transfer membership before joins.
        scope = {"$and": [scope, {"recipient_id": own}]}
    pipeline = [
        {"$match": scope},
        {
            "$lookup": {
                "from": "employee_work_transfer_states",
                "localField": "_id",
                "foreignField": "_id",
                "as": "state",
            }
        },
        {"$unwind": "$state"},
        {
            "$lookup": {
                "from": "leads",
                "localField": "record_oid",
                "foreignField": "_id",
                "as": "lead",
            }
        },
        {
            "$lookup": {
                "from": "applications",
                "localField": "record_oid",
                "foreignField": "_id",
                "as": "application",
            }
        },
        {
            "$set": {
                "source": {
                    "$cond": [
                        {"$eq": ["$entity", "lead"]},
                        {"$arrayElemAt": ["$lead", 0]},
                        {"$arrayElemAt": ["$application", 0]},
                    ]
                }
            }
        },
        {
            "$lookup": {
                "from": "customers",
                "localField": "customer_oid",
                "foreignField": "_id",
                "as": "customer",
            }
        },
    ]
    state_filters = []
    if status:
        state_filters.append({"state.status": status})
    if active_only:
        state_filters.append({"state.status": {"$in": ["pending", "accepted"]}})
    if state_filters:
        pipeline.insert(3, {"$match": {"$and": state_filters}})
    pipeline += [
        {"$lookup": {"from": "daily_follow_ups", "localField": "record_oid", "foreignField": "_id", "as": "standalone"}},
        {"$set": {"source": {"$cond": [{"$eq": ["$entity", "daily"]}, {"$first": "$standalone"}, "$source"]}}},
        {"$lookup": {"from": "daily_follow_ups", "let": {"rid": "$record_id", "kind": "$entity", "did": "$state.daily_oid", "oid": "$record_oid"},
                     "pipeline": [{"$match": {"is_deleted": False, "$expr": {"$or": [
                         {"$eq": ["$_id", "$$did"]},
                         {"$and": [{"$eq": ["$$kind", "daily"]}, {"$eq": ["$_id", "$$oid"]}]},
                         {"$and": [{"$eq": ["$$kind", "application"]}, {"$eq": ["$application_id", "$$rid"]}]},
                         {"$and": [{"$eq": ["$$kind", "lead"]}, {"$eq": ["$lead_id", "$$rid"]}]},
                     ]}}}, {"$sort": {"created_at": 1}}, {"$limit": 1}, status_stage(utc_now())], "as": "daily"}},
        {"$lookup": {"from": "loan_products", "let": {"pid": {"$convert": {"input": "$source.product_id", "to": "objectId", "onError": None, "onNull": None}}},
                     "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$pid"]}}}, {"$project": {"name": 1}}], "as": "product"}},
        {"$lookup": {"from": "employees", "let": {"eid": {"$convert": {"input": "$source.assigned_to", "to": "objectId", "onError": None, "onNull": None}}},
                     "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$eid"]}}}, {"$project": {"display_name": 1}}], "as": "employee"}},
        {"$lookup": {"from": "employee_work_transfers", "let": {"key": "$record_key"},
                     "pipeline": [{"$match": {"$expr": {"$eq": ["$record_key", "$$key"]}}}, {"$sort": {"sequence": 1}}, {"$limit": 1}, {"$project": {"sender_id": 1, "source_module": 1}}], "as": "origin"}},
    ]
    # Standalone records must be resolved before checking active placement.
    if active_only:
        pipeline.append({"$match": {"state.status": {"$in": ["pending", "accepted"]}, "source.is_deleted": False,
            **({"source.assigned_to": own, "recipient_id": own} if own else {}),
            "$expr": {"$and": [
                {"$eq": ["$source.assigned_to", "$recipient_id"]},
                {"$eq": ["$source.active_work_transfer_id", {"$toString": "$_id"}]},
                {"$ne": ["$source.assigned_to", {"$ifNull": ["$original_employee_id", {"$first": "$origin.sender_id"}]}]},
            ]}}})
    if search.strip():
        regex = {"$regex": re.escape(search.strip()), "$options": "i"}
        pipeline.append(
            {
                "$match": {
                    "$or": [
                        {"code": regex},
                        {"customer_name": regex},
                        {
                            **({"source.assigned_to": own} if own else {}),
                            "source.is_deleted": False,
                            "$or": [{"source.mobile": regex}, {"customer.mobile": regex}, {"daily.customer_number": regex}, {"source.form_data.mobile": regex}],
                        },
                    ]
                }
            }
        )
    pipeline += [
        {"$sort": {"created_at": -1, "_id": -1}},
        {
            "$facet": {
                "items": [{"$skip": (page - 1) * page_size}, {"$limit": page_size}],
                "total": [{"$count": "count"}],
            }
        },
    ]
    if filters:
        live = {}
        for key, target in [("status", "daily.status")]:
            if filters.get(key): live[target] = filters[key]
        if filters.get("bank"): live["$or"] = [{"daily.bank": filters["bank"]}, {"daily.banks.name": filters["bank"]}]
        if filters.get("loan_type"): live.setdefault("$and", []).append({"$or": [{"daily.loan_type": filters["loan_type"]}, {"product.name": filters["loan_type"]}]})
        if filters.get("overdue"):
            from app.utils.datetime import ist_date_to_utc_midnight, to_ist
            live["daily.due_date"] = {"$ne": None, "$lt": ist_date_to_utc_midnight(to_ist(utc_now()).date())}
            live["daily.status"] = {"$in": ["FOLLOW UP PENDING", "NEXT FOLLOW UP"]}
        if filters.get("employee"): live["source.assigned_to"] = filters["employee"]
        if filters.get("employee_name"): live["employee.display_name"] = {"$regex": re.escape(filters["employee_name"]), "$options": "i"}
        if filters.get("date_from") or filters.get("date_to"):
            from app.utils.datetime import ist_date_to_utc_midnight
            live["daily.date"] = {op: ist_date_to_utc_midnight(filters[key]) for key, op in [("date_from", "$gte"), ("date_to", "$lte")] if filters.get(key)}
        if live: pipeline.insert(-2, {"$match": live})
    # Display joins do not decide membership unless a search/filter uses them.
    # Keep all permission, placement and filter checks over the full cohort;
    # hydrate only the selected page when these aliases are presentation-only.
    required = filters or {}
    needed = {
        "daily": bool(search.strip()) or any(required.get(key) for key in ("status", "bank", "loan_type", "overdue", "date_from", "date_to")),
        "product": bool(required.get("loan_type")),
        "employee": bool(required.get("employee_name")),
    }
    deferred = []
    prefix = []
    for stage in pipeline[:-2]:
        alias = stage.get("$lookup", {}).get("as")
        if alias in needed and not needed[alias]:
            deferred.append(stage)
        else:
            prefix.append(stage)
    pipeline = [*prefix, *pipeline[-2:]]
    pipeline[-1]["$facet"]["items"].extend(deferred)
    if count_only:
        pipeline[-1]["$facet"] = {"total": [{"$group": {"_id": "$record_key"}}, {"$count": "count"}]}
    result = (await db.employee_work_transfers.aggregate(pipeline).to_list(1))[0]
    if count_only:
        return {"total": (result["total"] or [{"count": 0}])[0]["count"]}
    items = []
    for row in result["items"]:
        source = row.get("source") or {}
        current = (
            own is not None
            and row["recipient_id"] == own
            and source.get("assigned_to") == own
            and source.get("active_work_transfer_id") == str(row["_id"])
            and not source.get("is_deleted")
        )
        workspace = (row.get("daily") or [{}])[0]
        visible = current or own is None
        display = {
            "date": workspace.get("date") or row["created_at"],
            "loan_type": workspace.get("loan_type") or next(iter(row.get("product", [])), {}).get("name"),
            "employee_name": next(iter(row.get("employee", [])), {}).get("display_name", "Owner" if own is None else "Unavailable"),
            **({key: workspace.get(key) for key in ["bank", "banks", "status", "remarks", "due_date", "reeligible_date"]} if visible else {}),
            "customer_number": (workspace.get("customer_number") or source.get("mobile") or next(iter(row.get("customer", [])), {}).get("mobile") or (source.get("form_data") or {}).get("mobile")) if visible else None,
        }
        item = dto(row, own, row["state"], current, display)
        if visible:
            item["customer_name"] = workspace.get("customer_name") or next(iter(row.get("customer", [])), {}).get("full_name") or source.get("full_name") or item["customer_name"]
        items.append(item)
    return {
        "items": items,
        "total": (result["total"] or [{"count": 0}])[0]["count"],
        "page": page,
        "page_size": page_size,
    }


async def detail(db, tid, actor):
    service = Transfers(db)
    row, own = await service.transfer(tid, actor)
    state = await db.employee_work_transfer_states.find_one({"_id": row["_id"]})
    current = False
    if own:
        try:
            await service.current(tid, actor)
            current = True
        except Exception as exc:
            from app.core.exceptions import AppError

            if not isinstance(exc, AppError):
                raise
    result = dto(row, str(own["_id"]) if own else None, state or {}, current)
    events = (
        await db.employee_work_transfer_events.find(
            {"transfer_id": tid}, {"_id": 0, "next_transfer_id": 0}
        )
        .sort("created_at", 1)
        .to_list(None)
    )
    return {**result, "events": events}


async def history(db, tid, actor, page=None, page_size=25):
    from app.shared.bounded_reads import selected

    service = Transfers(db)
    row, own = await service.transfer(tid, actor)
    scope = {"record_key": row["record_key"]}
    if own:
        scope["$or"] = [{"sender_id": str(own["_id"])}, {"recipient_id": str(own["_id"])}]
    if page is None:
        documents = await selected(db.employee_work_transfers, scope, {})
        documents.sort(key=lambda item: item["sequence"])
    else:
        documents = await db.employee_work_transfers.find(scope).sort("sequence", 1).skip((page-1)*page_size).limit(page_size).to_list(page_size)
    ids = [item["_id"] for item in documents]
    states = {item["_id"]: item for item in await selected(db.employee_work_transfer_states, {"_id": {"$in": ids}}, {})} if ids else {}
    events = await selected(db.employee_work_transfer_events, {"transfer_id": {"$in": [str(value) for value in ids]}}, {"next_transfer_id": 0}) if ids else []
    grouped = {}
    for event in sorted(events, key=lambda item: item["created_at"]):
        grouped.setdefault(event["transfer_id"], []).append({key: value for key, value in event.items() if key != "_id"})
    items = [{**dto(item, str(own["_id"]) if own else None, states.get(item["_id"], {})), "events": grouped.get(str(item["_id"]), [])} for item in documents]
    if page is None:
        return items
    return {"items": items, "total": await db.employee_work_transfers.count_documents(scope), "page": page, "page_size": page_size}
