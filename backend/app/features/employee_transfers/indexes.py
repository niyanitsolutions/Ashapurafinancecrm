"""Additive transfer indexes; no permission catalog or existing index changes."""


async def install(db):
    await db.employee_work_transfers.create_index([("record_key", 1), ("sequence", 1)], unique=True)
    await db.employee_work_transfers.create_index([("sender_id", 1), ("created_at", -1)])
    await db.employee_work_transfers.create_index([("recipient_id", 1), ("created_at", -1)])
    await db.employee_work_transfers.create_index("batch_id")
    await db.employee_work_transfer_states.create_index([("status", 1), ("accepted_at", -1)])
    await db.employee_work_transfer_events.create_index([("transfer_id", 1), ("created_at", 1)])
