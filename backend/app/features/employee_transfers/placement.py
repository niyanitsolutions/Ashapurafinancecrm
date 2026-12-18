"""Shared original-module membership, including immutable legacy transfer chains."""


async def placement_stages(db, *args, **kwargs):
    # Installations without transfer history keep their original query plan.
    if not await db.employee_work_transfers.count_documents({}, limit=1):
        return []
    return ordinary_stages(*args, **kwargs)


def ordinary_stages(transfer_id="$active_work_transfer_id", assigned_to="$assigned_to", module=None):
    return [
        {"$lookup": {
            "from": "employee_work_transfers",
            "let": {"tid": {"$convert": {"input": transfer_id, "to": "objectId", "onError": None, "onNull": None}}},
            "pipeline": [
                {"$match": {"$expr": {"$eq": ["$_id", "$$tid"]}}},
                {"$lookup": {
                    "from": "employee_work_transfers", "let": {"key": "$record_key"},
                    "pipeline": [{"$match": {"$expr": {"$eq": ["$record_key", "$$key"]}}},
                                 {"$sort": {"sequence": 1}}, {"$limit": 1}, {"$project": {"sender_id": 1}}],
                    "as": "origin",
                }},
                {"$project": {"owner": {"$ifNull": ["$original_employee_id", {"$first": "$origin.sender_id"}]}, "recipient_id": 1,
                              "module": {"$ifNull": ["$source_module", {"$first": "$origin.source_module"}]}}},
            ], "as": "_transfer_placement",
        }},
        {"$match": {"$expr": {"$or": [
            {"$eq": [{"$ifNull": [transfer_id, None]}, None]},
            {"$and": [
                {"$or": [
                    {"$eq": [assigned_to, {"$ifNull": [{"$first": "$_transfer_placement.owner"}, "__unavailable_transfer__"]}]},
                    {"$and": [
                        {"$ne": [{"$ifNull": [{"$first": "$_transfer_placement.recipient_id"}, None]}, None]},
                        {"$ne": [assigned_to, {"$first": "$_transfer_placement.recipient_id"}]},
                    ]},
                ]},
                *([{"$eq": [{"$first": "$_transfer_placement.module"}, module]}] if module else []),
            ]},
        ]}}},
    ]
