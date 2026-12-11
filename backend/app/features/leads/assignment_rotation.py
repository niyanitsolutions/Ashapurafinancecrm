"""Independent, recoverable round-robin journals using Mongo single-document CAS.

No expiring cursor lock: a caller can finish an interrupted pending operation. The
source record's token fences aborted writers; its receipt proves a consumed turn.
"""

import asyncio
from typing import Any

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.features.leads.assignment_policy import eligible_employees, eligible_record, intake_filter
from app.utils.datetime import utc_now

STREAMS = {"fresh_leads": "sequence", "document_collection": "document_collection_sequence"}


def stream_for(collection: str, row: dict[str, Any]) -> str:
    """The destination chooses the cursor; product access is checked separately."""
    return (
        "document_collection"
        if collection == "applications" or row.get("stage") == "document_collection"
        else "fresh_leads"
    )


def normalized_order(state: dict[str, Any], pool: list[str]) -> list[str]:
    """Keep next identity on reorder; if removed, walk its old successors first."""
    anchor = state.get("next_employee_id")
    old = state.get("order", [])
    if anchor not in pool:
        if anchor in old:
            index = old.index(anchor)
            anchor = next((eid for eid in old[index + 1 :] + old[:index] if eid in pool), None)
        if anchor not in pool:
            anchor = pool[0] if pool else None
    index = pool.index(anchor) if anchor in pool else 0
    return pool[index:] + pool[:index]


class Rotation:
    def __init__(self, service):
        self.service, self.db = service, service.db
        self.states = self.db.auto_assignment_rotation

    async def state(self, stream, settings):
        existing = await self.states.find_one({"_id": stream})
        if existing:
            return existing
        # Adopt the saved legacy high-water mark, never reset existing rotation or
        # rewrite historical numeric assignment indexes/reservations.
        count = settings[STREAMS[stream]]
        pool = settings["employee_ids"]
        initial = {
            "_id": stream,
            "sequence": count,
            "revision": 0,
            "order": pool,
            "next_employee_id": pool[count % len(pool)] if pool else None,
        }
        try:
            await self.states.update_one({"_id": stream}, {"$setOnInsert": initial}, upsert=True)
        except DuplicateKeyError:
            pass  # Another process initialized the same stream.
        return await self.states.find_one({"_id": stream})

    async def settle(self, stream, pending):
        """Apply exactly one source write, then publish its consumed cursor turn."""
        records = self.db[pending["collection"]]
        query = {"_id": ObjectId(pending["record_id"])}
        row = await records.find_one(query)
        receipt = pending["token"]
        if not row or row.get("assignment_rotation_operation") != receipt:
            settings = await self.service.settings()
            valid = (
                row
                and row.get("assigned_to") is None
                and row.get("assignment_token") == receipt
                and row.get("version", 1) == pending["record_version"]
                and row.get("auto_assignment_eligible")
                and settings["enabled"]
                and settings["version"] == pending["settings_version"]
                and pending["employee_id"] in settings["employee_ids"]
                and await eligible_record(self.db, pending["collection"], row)
                and await eligible_employees(
                    self.db, [pending["employee_id"]], row, pending["collection"]
                )
            )
            mirrors = []
            if valid and pending["collection"] == "applications":
                case = await self.db.application_workflows.find_one(
                    {
                        "application_id": pending["record_id"],
                        "case_type": "loan",
                        "is_deleted": False,
                    }
                )
                linked = (
                    await self.db.leads.find_one(
                        {"_id": ObjectId(row["lead_id"]), "is_deleted": False}
                    )
                    if row.get("lead_id")
                    else None
                )
                for name, document in [("application_workflows", case), ("leads", linked)]:
                    if document:
                        if document.get("assigned_to") not in (None, pending["employee_id"]):
                            valid = False
                        mirrors.append(
                            {
                                "collection": name,
                                "id": str(document["_id"]),
                                "previous_employee": document.get("assigned_to"),
                            }
                        )
            if valid:
                now = pending["at"]
                sequence = pending["sequence"] * (-1 if stream == "document_collection" else 1)
                await records.update_one(
                    {
                        **query,
                        **intake_filter(pending["collection"]),
                        "assignment_token": receipt,
                        "assigned_to": None,
                        "auto_assignment_eligible": True,
                        "version": pending["record_version"],
                        "assignment_event_pending": {"$exists": False},
                    },
                    {
                        "$set": {
                            "assigned_to": pending["employee_id"],
                            "assigned_by": pending["actor_id"],
                            "assigned_at": now,
                            "updated_at": now,
                            "assignment_pending": False,
                            "assignment_error": None,
                            "assignment_origin": "automatic",
                            "auto_assignment_eligible": False,
                            "assignment_rotation_operation": receipt,
                            "assignment_sequence": sequence,
                            "assignment_reserved_employee": pending["employee_id"],
                            "assignment_event_pending": {
                                "employee_id": pending["employee_id"],
                                "sequence": sequence,
                                "actor_id": pending["actor_id"],
                                "at": now,
                                "source": pending["source"],
                                "mirrors": mirrors,
                            },
                        },
                        "$unset": {"assignment_lease_until": ""},
                        "$inc": {"version": 1},
                    },
                )
            # Fence a delayed helper BEFORE releasing a failed turn. If a writer
            # won first, its receipt is retained and the turn is consumed below.
            await records.update_one(
                {**query, "assignment_token": receipt, "assigned_to": None},
                {
                    "$set": {
                        "assignment_token": None,
                        "assignment_pending": True,
                        "assignment_error": "assignment_unavailable",
                    },
                    "$unset": {"assignment_lease_until": ""},
                },
            )
            row = await records.find_one(query)
        consumed = row and row.get("assignment_rotation_operation") == receipt
        updates = {"$unset": {"pending": ""}, "$inc": {"revision": 1}}
        if consumed:
            updates["$set"] = {
                "sequence": pending["sequence"],
                "next_employee_id": pending["next_employee_id"],
                "order": pending["order"],
            }
        result = await self.states.find_one_and_update(
            {"_id": stream, "pending.token": receipt}, updates, return_document=ReturnDocument.AFTER
        )
        if consumed and result:
            # Backward-compatible diagnostic counters, never used as a live lock.
            await self.db.auto_assignment_settings.update_one(
                {"_id": "default"}, {"$max": {STREAMS[stream]: pending["sequence"]}}
            )
        return bool(consumed)

    async def assign(self, collection, row, actor, source):
        stream = stream_for(collection, row)
        for _ in range(200):
            settings = await self.service.settings()
            if not settings["enabled"]:
                return
            state = await self.state(stream, settings)
            if state.get("pending"):
                await self.settle(stream, state["pending"])
                # Yield to other callers without a process-local/global mutex.
                await asyncio.sleep(0)
                current = await self.db[collection].find_one({"_id": row["_id"]})
                if (
                    not current
                    or current.get("assigned_to")
                    or current.get("assignment_token") != row["assignment_token"]
                ):
                    return
                continue
            ordered = normalized_order(state, settings["employee_ids"])
            eligible = await eligible_employees(self.db, ordered, row, collection)
            if not eligible:
                return
            selected = eligible[0]
            index = settings["employee_ids"].index(selected)
            pending = {
                "token": row["assignment_token"],
                "collection": collection,
                "record_id": str(row["_id"]),
                "record_version": row.get("version", 1),
                "settings_version": settings["version"],
                "employee_id": selected,
                "sequence": state["sequence"] + 1,
                "next_employee_id": settings["employee_ids"][
                    (index + 1) % len(settings["employee_ids"])
                ],
                "order": settings["employee_ids"],
                "actor_id": actor.require_id(),
                "source": source,
                "at": utc_now(),
            }
            reserved = await self.states.update_one(
                {"_id": stream, "revision": state["revision"], "pending": {"$exists": False}},
                {"$set": {"pending": pending}, "$inc": {"revision": 1}},
            )
            if reserved.modified_count:
                await self.settle(stream, pending)
                return
            await asyncio.sleep(0)

    async def recover(self):
        for stream in STREAMS:
            state = await self.states.find_one({"_id": stream})
            if state and state.get("pending"):
                await self.settle(stream, state["pending"])
