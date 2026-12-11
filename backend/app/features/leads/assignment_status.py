"""Owner diagnostics: read-only, from the same policy and database as allocation."""

from pymongo.errors import PyMongoError

from app.features.leads.assignment_engine import ENGINE_VERSION, AssignmentEngine
from app.features.leads.assignment_policy import intake_filter
from app.features.leads.assignment_rotation import STREAMS
from app.features.leads.auto_assignment import AutoAssignment
from app.utils.datetime import utc_now


def queue_filter(kind="all"):
    new = {
        "assignment_token": {"$regex": "^atomic:"},
        "assignment_pending": True,
        "auto_assignment_eligible": True,
    }
    return new if kind == "new" else {"$nor": [new]} if kind == "historical" else {}


async def operational_status(db, product_category, branch_id=None, department_id=None):
    transactions = "unknown"
    try:
        hello = await db.client.admin.command("hello")
        transactions = (
            "supported"
            if (
                (hello.get("setName") or hello.get("msg") == "isdbgrid")
                and hello.get("logicalSessionTimeoutMinutes") is not None
                and hello.get("maxWireVersion", 0) >= 7
            )
            else "unavailable"
        )
    except (PyMongoError, NotImplementedError):
        pass

    async def read(bound):
        service = AutoAssignment(bound)
        settings = await service.settings()
        streams = {}
        for stream in STREAMS:
            state = await bound.auto_assignment_rotation.find_one({"_id": stream})
            state = state or AssignmentEngine.initial_state(stream, settings)
            collection = "leads" if stream == "fresh_leads" else "applications"
            row = {
                "product_category": product_category,
                "stage": "fresh" if collection == "leads" else "document_collection",
                "branch_id": branch_id,
                "department_id": department_id,
            }
            decision = await AssignmentEngine.decision(
                bound, settings, state, row, collection, explain_all=True
            )
            by_id = {item["id"]: item for item in decision["employees"]}
            last = state.get("last_assignment")
            if not last:
                audit = await bound.audit_logs.find_one(
                    {
                        "event_type": "crm_auto_assigned",
                        "metadata.sequence": {"$gt": 0} if stream == "fresh_leads" else {"$lt": 0},
                    },
                    {"created_at": 1, "metadata": 1},
                    sort=[("created_at", -1)],
                )
                if audit:
                    last = {
                        **audit["metadata"],
                        "at": audit["created_at"],
                        "reference": audit["metadata"].get("reference")
                        or audit["metadata"].get("record_id"),
                    }
            streams[stream] = {
                "sequence": state["sequence"],
                "stored_next_employee_id": state.get("next_employee_id"),
                "next_employee_id": decision["employee_id"]
                if transactions == "supported" and not state.get("pending")
                else None,
                "employees": [by_id[eid] for eid in settings["employee_ids"] if eid in by_id],
                "configuration_error": decision.get("configuration_error"),
                "continuation": decision.get("continuation"),
                "last_assignment": last,
                "legacy_pending": bool(state.get("pending")),
            }
        queues = {}
        for kind in ("new", "historical"):
            queues[kind] = sum(
                [
                    await bound[name].count_documents(
                        {**intake_filter(name), "assigned_to": None, **queue_filter(kind)}
                    )
                    for name in ("leads", "applications")
                ]
            )
        attention = queues["new"] > 0 or any(
            not stream["next_employee_id"] or stream["legacy_pending"]
            for stream in streams.values()
        )
        health = (
            "unavailable"
            if transactions != "supported"
            else "paused"
            if not settings["enabled"]
            else "attention"
            if attention
            else "ready"
        )
        return {
            "engine_version": ENGINE_VERSION,
            "database_scope": db.name,
            "settings_key": "default",
            "settings_version": settings["version"],
            "enabled": settings["enabled"],
            "configuration_errors": list(
                dict.fromkeys(
                    stream["configuration_error"]
                    for stream in streams.values()
                    if stream["configuration_error"]
                )
            ),
            "saved_pool": settings["employee_ids"],
            "context": {
                "product_category": product_category,
                "branch_id": branch_id,
                "department_id": department_id,
            },
            "streams": streams,
            "queues": queues,
            "health": {
                "state": health,
                "transactions": transactions,
                "write_probe_performed": False,
            },
            "checked_at": utc_now(),
        }

    if transactions == "supported":
        try:
            result = await AssignmentEngine(AutoAssignment(db)).transaction(read)
            return {**result, "snapshot_consistent": True}
        except PyMongoError:
            # Never turn a failed snapshot into a green service indicator.
            transactions = "unknown"
    return {**await read(db), "snapshot_consistent": False}
