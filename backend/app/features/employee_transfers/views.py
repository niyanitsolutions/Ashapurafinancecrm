"""Participant-only read models; filters run before pagination."""

import re

from app.features.employee_transfers.service import Transfers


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
    if daily and current:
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
            ]
        }
    return result


async def listing(
    db, actor, direction="all", status="", search="", daily=False, page=1, page_size=25
):
    service = Transfers(db)
    employee = await service.employee(actor, owner=True)
    own = str(employee["_id"]) if employee else None
    scope = {"$or": [{"sender_id": own}, {"recipient_id": own}]} if own else {}
    if own and direction != "all":
        scope = {"recipient_id" if direction == "incoming" else "sender_id": own}
    if daily:
        scope = {"recipient_id": own} if own else {"_id": {"$exists": False}}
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
                "from": "daily_follow_ups",
                "localField": "state.daily_oid",
                "foreignField": "_id",
                "as": "daily",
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
    if status:
        pipeline.append({"$match": {"state.status": status}})
    if daily:
        pipeline.append(
            {
                "$match": {
                    "state.status": "accepted",
                    "state.accepted_at": {"$ne": None},
                    "source.assigned_to": own,
                    "source.is_deleted": False,
                    "$expr": {"$eq": ["$source.active_work_transfer_id", {"$toString": "$_id"}]},
                }
            }
        )
    if search.strip():
        regex = {"$regex": re.escape(search.strip()), "$options": "i"}
        pipeline.append(
            {
                "$match": {
                    "$or": [
                        {"code": regex},
                        {"customer_name": regex},
                        {
                            "source.assigned_to": own,
                            "source.is_deleted": False,
                            "$or": [{"source.mobile": regex}, {"customer.mobile": regex}],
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
    result = (await db.employee_work_transfers.aggregate(pipeline).to_list(1))[0]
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
        items.append(dto(row, own, row["state"], current, (row.get("daily") or [None])[0]))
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


async def history(db, tid, actor):
    service = Transfers(db)
    row, own = await service.transfer(tid, actor)
    scope = {"record_key": row["record_key"]}
    if own:
        scope["$or"] = [{"sender_id": str(own["_id"])}, {"recipient_id": str(own["_id"])}]
    result = []
    async for item in db.employee_work_transfers.find(scope).sort("sequence", 1):
        result.append(await detail(db, str(item["_id"]), actor))
    return result
