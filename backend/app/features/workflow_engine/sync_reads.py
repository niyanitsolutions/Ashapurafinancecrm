"""Read only missing legacy cases; never load all existing case IDs on a GET."""

from app.features.customer.models import Application
from app.features.customer.ownership_reads import OwnershipReadBatch
from app.shared.bounded_reads import page


async def missing_applications(db, case_type):
    after = None
    while True:
        match = {"is_deleted": False, "status": "submitted", "product_category": case_type, "customer_id": {"$ne": None}}
        if case_type == "loan":
            match["$or"] = [{"partner_attribution": None}, {"partner_attribution.released_at": {"$ne": None}}]
        if after is not None:
            match["_id"] = {"$gt": after}
        pipeline = [
            {"$match": match},
            {"$sort": {"_id": 1}},
            {"$set": {"_sync_id": {"$toString": "$_id"}}},
            # Include cases in Bin: they must never be recreated.
            {"$lookup": {"from": "application_workflows", "localField": "_sync_id", "foreignField": "application_id", "as": "_sync_cases"}},
            {"$match": {"_sync_cases": {"$size": 0}}},
            {"$limit": 100},
            {"$project": {"_sync_id": 0, "_sync_cases": 0}},
        ]
        rows = await page(db.applications.aggregate(pipeline), 100)
        if not rows:
            return
        ownership = await OwnershipReadBatch(db).load(rows)
        # Cursor is closed before case creation writes/audit/network dependencies.
        for row in rows:
            effective = ownership.project(row)
            yield Application.model_validate({**row, "assigned_to": effective.get("assigned_to"), "assignment_review_required": effective["assignment_review_required"]})
        after = rows[-1]["_id"]
        if len(rows) < 100:
            return
