"""Owner-confirmed, one-time redistribution; durable per-source transactions."""

import hashlib
import json
from collections import Counter
from datetime import timedelta
from uuid import uuid4

from bson import ObjectId, json_util
from pymongo import ReturnDocument
from pymongo.errors import CollectionInvalid, DuplicateKeyError, OperationFailure, PyMongoError

from app.core.exceptions import ConflictError
from app.features.daily_operations.ownership_sync import authority, document, sync_rows
from app.features.leads.assignment_engine import AssignmentEngine
from app.features.leads.assignment_policy import eligible_record
from app.features.leads.auto_assignment import AutoAssignment, owner_only
from app.shared.audit_log import write_audit_log
from app.utils.datetime import utc_now

RUN = "document-collection-redistribution-v1"
LIMIT = 5000
BATCH = 20


def digest(value):
    return hashlib.sha256(
        json.dumps(json.loads(json_util.dumps(value)), sort_keys=True).encode()
    ).hexdigest()


def position(state):
    return {k: state.get(k) for k in ["sequence", "next_employee_id", "order", "pending"]}


def configuration(settings):
    return {k: settings[k] for k in ["enabled", "employee_ids", "version"]}


async def graph(db, collection, row):
    if not await eligible_record(db, collection, row):
        return [], "outside_document_collection"
    if collection == "leads" and row.get("stage") != "document_collection":
        return [], "fresh_lead_preserved"
    if row.get("assignment_event_pending") or row.get("assignment_pending"):
        return [], "assignment_in_progress"
    attribution = row.get("partner_attribution") or {}
    if attribution and not attribution.get("released_at"):
        return [], "partner_not_released"
    mirrors = []
    if collection == "applications":
        if row.get("customer_id"):
            customer = await document(db, "customers", row["customer_id"])
            if not customer or customer.get("user_id") != row.get("user_id"):
                return [], "customer_identity_conflict"
        if row.get("lead_id"):
            lead = await document(db, "leads", row["lead_id"])
            if not lead or lead.get("stage") != "document_collection":
                return [], "linked_lead_outside_document_collection"
            if (
                await db.applications.count_documents(
                    {"lead_id": row["lead_id"], "is_deleted": False}
                )
                != 1
            ):
                return [], "shared_lead_requires_review"
            if lead.get("user_id") not in (None, row.get("user_id")) or lead.get(
                "customer_id"
            ) not in (None, row.get("customer_id")):
                return [], "linked_identity_conflict"
            mirrors.append(("leads", lead))
        async for case in db.application_workflows.find(
            {"application_id": str(row["_id"]), "is_deleted": False}
        ):
            if case.get("case_type") != row.get("product_category"):
                return [], "workflow_product_conflict"
            if (
                case.get("moved_to_loan_management_at")
                or case.get("current_status")
                in {"rejected", "cancelled", "disbursed", "policy_issued"}
                or (
                    case.get("case_type") == "insurance"
                    and case.get("current_status") != "fresh_lead"
                )
            ):
                return [], "outside_document_collection"
            mirrors.append(("application_workflows", case))
        if len([r for name, r in mirrors if name == "application_workflows"]) > 1:
            return [], "multiple_workflows_require_review"
    for _, linked in mirrors:
        if linked.get("assignment_event_pending") or linked.get("assignment_pending"):
            return [], "linked_assignment_in_progress"
        if linked.get("assigned_to") not in (None, row.get("assigned_to")):
            return [], "linked_ownership_conflict"
    return [(collection, row), *mirrors], None


async def bounded(cursor):
    rows = await cursor.limit(LIMIT + 1).to_list(LIMIT + 1)
    if len(rows) > LIMIT:
        raise ConflictError("Preview exceeds the 5000-record safety limit; no changes were made.")
    return rows


class Redistribution:
    def __init__(self, db):
        self.db = db
        self.engine = AssignmentEngine(AutoAssignment(db))

    async def preview(self, actor):
        owner_only(actor)
        try:
            return await self.engine.transaction(lambda db: self.plan(db))
        except PyMongoError as exc:
            raise ConflictError(
                "A consistent MongoDB transaction is required for preview."
            ) from exc

    async def plan(self, db):
        job = await db.assignment_redistribution_runs.find_one({"_id": RUN})
        if job and job["status"] == "completed":
            return {"completed": True, "run": self.public(job)}
        if job and job.get("lease_until") and job["lease_until"] > utc_now():
            raise ConflictError("A confirmed execution is running. Wait before previewing again.")
        pending = (
            await bounded(
                db.assignment_redistribution_items.find({"run": RUN, "done": False}).sort(
                    "ordinal", 1
                )
            )
            if job
            else None
        )
        if job:
            candidates = []
            for item in pending:
                if item["kind"] == "redistribute":
                    row = await document(db, item["collection"], item["id"])
                    candidates.append(
                        (
                            item["collection"],
                            row or {"_id": ObjectId(item["id"]), "is_deleted": True},
                        )
                    )
        else:
            apps = await bounded(
                db.applications.find(
                    {"is_deleted": False, "status": {"$in": ["draft", "submitted"]}}
                )
            )
            leads = await bounded(
                db.leads.find({"is_deleted": False, "stage": "document_collection"})
            )
            candidates = [("applications", row) for row in apps]
            for row in leads:
                if not await db.applications.find_one(
                    {"lead_id": str(row["_id"]), "is_deleted": False}, {"_id": 1}
                ):
                    candidates.append(("leads", row))
        if len(candidates) > LIMIT:
            raise ConflictError(
                "Preview exceeds the 5000-source safety limit; no changes were made."
            )
        candidates.sort(
            key=lambda item: (
                item[1].get("created_at").isoformat() if item[1].get("created_at") else "",
                str(item[1]["_id"]),
                item[0],
            )
        )
        settings = await AutoAssignment(db).settings()
        state = await db.auto_assignment_rotation.find_one(
            {"_id": "document_collection"}
        ) or self.engine.initial_state("document_collection", settings)
        starting = position(state)
        excluded, prepared, refmap = [], [], {}
        for collection, row in candidates:
            linked, reason = await graph(db, collection, row)
            ref = {"collection": collection, "id": str(row["_id"])}
            if reason:
                excluded.append({**ref, "reason": reason})
                continue
            entry = {**ref, "graph": linked, "daily": [], "blocked": False}
            prepared.append(entry)
            for name, source in linked:
                refmap[(name, str(source["_id"]))] = entry
        daily_rows = await bounded(db.daily_follow_ups.find({"is_deleted": False}).sort("_id", 1))
        if job:
            allowed = {item["id"] for item in pending if item["kind"] == "sync"}
            daily_rows = [
                r
                for r in daily_rows
                if str(r["_id"]) in allowed
                or any(
                    (name, r.get(field)) in refmap
                    for name, field in [
                        ("applications", "application_id"),
                        ("leads", "lead_id"),
                        ("application_workflows", "case_id"),
                    ]
                )
            ]
        standalone = []
        for daily in daily_rows:
            resolved, reason = await authority(db, daily)
            references = [
                refmap.get((name, daily.get(field)))
                for name, field in [
                    ("applications", "application_id"),
                    ("leads", "lead_id"),
                    ("application_workflows", "case_id"),
                ]
            ]
            related = [r for r in references if r is not None]
            if reason:
                if reason != "unlinked_manual_record":
                    excluded.append(
                        {
                            "collection": "daily_follow_ups",
                            "id": str(daily["_id"]),
                            "reason": reason,
                        }
                    )
                for entry in related:
                    entry["blocked"] = True
                continue
            name, source = resolved
            entry = refmap.get((name, str(source["_id"])))
            if entry:
                entry["daily"].append(daily)
            elif source.get("assigned_to"):
                employee = await document(db, "employees", source["assigned_to"])
                if not employee:
                    excluded.append(
                        {
                            "collection": "daily_follow_ups",
                            "id": str(daily["_id"]),
                            "reason": "authoritative_employee_missing",
                        }
                    )
                elif (
                    daily.get("assigned_to") != source["assigned_to"]
                    or daily.get("employee_name") != employee["display_name"]
                ):
                    standalone.append(
                        {
                            "kind": "sync",
                            "collection": "daily_follow_ups",
                            "id": str(daily["_id"]),
                            "old_employee_id": daily.get("assigned_to"),
                            "employee_id": source["assigned_to"],
                            "hash": digest([daily, name, source]),
                            "source_collection": name,
                            "source_id": str(source["_id"]),
                        }
                    )
            else:
                excluded.append(
                    {
                        "collection": "daily_follow_ups",
                        "id": str(daily["_id"]),
                        "reason": "authoritative_source_unassigned",
                    }
                )
        items = []
        for entry in prepared:
            row = entry["graph"][0][1]
            if entry["blocked"]:
                excluded.append(
                    {
                        "collection": entry["collection"],
                        "id": entry["id"],
                        "reason": "ambiguous_daily_relationship",
                    }
                )
                continue
            decision = await self.engine.decision(db, settings, state, row, entry["collection"])
            if not settings["enabled"] or state.get("pending") or not decision.get("employee_id"):
                excluded.append(
                    {
                        "collection": entry["collection"],
                        "id": entry["id"],
                        "reason": decision.get("configuration_error")
                        or (
                            "rotation_disabled"
                            if not settings["enabled"]
                            else "legacy_pending"
                            if state.get("pending")
                            else "no_eligible_employee"
                        ),
                    }
                )
                continue
            employee = decision["employee_id"]
            employee_name = (await document(db, "employees", employee))["display_name"]
            items.append(
                {
                    "kind": "redistribute",
                    "collection": entry["collection"],
                    "id": entry["id"],
                    "reference": row.get("application_code") or row.get("lead_code") or entry["id"],
                    "old_employee_id": row.get("assigned_to"),
                    "employee_id": employee,
                    "cursor_before": position(state),
                    "hash": digest([entry["graph"], entry["daily"]]),
                    "daily_ids": [str(r["_id"]) for r in entry["daily"]],
                    "daily_changes": sum(
                        r.get("assigned_to") != employee or r.get("employee_name") != employee_name
                        for r in entry["daily"]
                    ),
                }
            )
            state = {
                **state,
                "sequence": state["sequence"] + 1,
                "next_employee_id": settings["employee_ids"][
                    (settings["employee_ids"].index(employee) + 1) % len(settings["employee_ids"])
                ],
                "order": settings["employee_ids"],
            }
        items += standalone
        registration = await db.users.aggregate(
            [
                {"$match": {"role": "customer", "is_deleted": False}},
                {
                    "$lookup": {
                        "from": "applications",
                        "let": {"uid": {"$toString": "$_id"}},
                        "pipeline": [
                            {"$match": {"$expr": {"$eq": ["$user_id", "$$uid"]}}},
                            {"$limit": 1},
                            {"$project": {"_id": 1}},
                        ],
                        "as": "_apps",
                    }
                },
                {"$match": {"_apps": {"$size": 0}}},
                {"$count": "count"},
            ]
        ).to_list(1)
        summary = {
            "registration_only_excluded": registration[0]["count"] if registration else 0,
            "eligible": sum(i["kind"] == "redistribute" for i in items),
            "currently_assigned": sum(
                bool(i["old_employee_id"]) for i in items if i["kind"] == "redistribute"
            ),
            "currently_unassigned": sum(
                not i["old_employee_id"] for i in items if i["kind"] == "redistribute"
            ),
            "employee_changes": sum(
                i["old_employee_id"] != i["employee_id"]
                for i in items
                if i["kind"] == "redistribute"
            ),
            "daily_synchronized": sum(i.get("daily_changes", 1) for i in items),
            "excluded": len(excluded),
            "old_counts": dict(
                Counter(
                    i["old_employee_id"] or "unassigned"
                    for i in items
                    if i["kind"] == "redistribute"
                )
            ),
            "new_counts": dict(
                Counter(i["employee_id"] for i in items if i["kind"] == "redistribute")
            ),
        }
        result = {
            "completed": False,
            "generation": (job or {}).get("generation", 0) + 1,
            "configuration": configuration(settings),
            "starting_cursor": starting,
            "ending_cursor": position(state),
            "summary": summary,
            "items": items,
            "excluded": excluded,
        }
        result["preview_hash"] = digest(result)
        return result

    @staticmethod
    def public(job):
        return {
            k: job.get(k)
            for k in [
                "_id",
                "status",
                "preview_hash",
                "generation",
                "processed",
                "total",
                "summary",
                "error",
                "created_at",
                "completed_at",
            ]
        }

    async def confirm(self, actor, preview_hash):
        owner_only(actor)
        # MongoDB cannot reliably commit two first-use transactions that both
        # implicitly create the same namespace. Materialize only our empty job
        # collections after explicit confirmation, never during read-only preview.
        for name in ("assignment_redistribution_runs", "assignment_redistribution_items"):
            try:
                await self.db.create_collection(name)
            except CollectionInvalid:
                pass
            except OperationFailure as exc:
                if exc.code != 48:  # NamespaceExists from a simultaneous confirm
                    raise

        async def register(db):
            job = await db.assignment_redistribution_runs.find_one({"_id": RUN})
            if job and (job["status"] == "completed" or job["preview_hash"] == preview_hash):
                return self.public(job)
            plan = await self.plan(db)
            if plan.get("preview_hash") != preview_hash:
                raise ConflictError(
                    "Preview changed. Review a new read-only preview before confirming."
                )
            if any(
                row["reason"]
                in {
                    "duplicate_employee_ids",
                    "legacy_cursor_review_required",
                    "rotation_disabled",
                    "legacy_pending",
                }
                for row in plan["excluded"]
            ):
                raise ConflictError(
                    "Resolve saved rotation eligibility/configuration and preview again before execution."
                )
            previous = job or {}
            if job:
                # Preserve every completed receipt. Replace only the explicitly
                # re-previewed remainder after a stale-data stop or failure.
                await db.assignment_redistribution_items.update_many(
                    {"run": RUN, "done": False}, {"$set": {"done": True, "superseded": True}}
                )
            for ordinal, item in enumerate(plan["items"]):
                await db.assignment_redistribution_items.insert_one(
                    {
                        "_id": f"{RUN}:{plan['generation']}:{ordinal}",
                        "run": RUN,
                        "generation": plan["generation"],
                        "ordinal": ordinal,
                        "done": False,
                        **item,
                    }
                )
            job = {
                "_id": RUN,
                "status": "ready",
                "preview_hash": preview_hash,
                "generation": plan["generation"],
                "configuration": plan["configuration"],
                "summary": plan["summary"],
                "processed": 0,
                "total": len(plan["items"]),
                "actor_id": actor.require_id(),
                "created_at": previous.get("created_at", utc_now()),
                "lease": None,
                "lease_until": None,
                "error": None,
            }
            await db.assignment_redistribution_runs.update_one(
                {"_id": RUN}, {"$set": {k: v for k, v in job.items() if k != "_id"}}, upsert=True
            )
            await write_audit_log(
                db,
                event_type="document_collection_redistribution_confirmed",
                user_id=actor.require_id(),
                metadata={
                    "execution_id": RUN,
                    "generation": plan["generation"],
                    "preview_hash": preview_hash,
                    "summary": plan["summary"],
                    "excluded": plan["excluded"],
                    "starting_cursor": plan["starting_cursor"],
                },
            )
            return self.public(job)

        try:
            return await self.engine.transaction(register)
        except DuplicateKeyError:
            committed = await self.db.assignment_redistribution_runs.find_one({"_id": RUN})
            if committed and committed["preview_hash"] == preview_hash:
                return self.public(committed)
            raise ConflictError(
                "Another Owner confirmed a different plan; reload run status."
            ) from None

    async def step(self, actor, preview_hash):
        owner_only(actor)
        lease = uuid4().hex
        now = utc_now()
        job = await self.db.assignment_redistribution_runs.find_one({"_id": RUN})
        if job and job["status"] == "completed":
            return self.public(job)
        job = await self.db.assignment_redistribution_runs.find_one_and_update(
            {
                "_id": RUN,
                "preview_hash": preview_hash,
                "status": {"$in": ["ready", "failed"]},
                "$or": [{"lease_until": None}, {"lease_until": {"$lte": now}}],
            },
            {
                "$set": {
                    "lease": lease,
                    "lease_until": now + timedelta(seconds=30),
                    "status": "ready",
                    "error": None,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if not job:
            raise ConflictError("Execution is busy or confirmation is stale. Review run status.")
        try:
            for _ in range(BATCH):
                done = await self.engine.transaction(lambda db: self.apply_one(db, actor, lease))
                if done:
                    break
        except Exception:  # noqa: BLE001 -- persist sanitized failure state after transaction rollback
            await self.db.assignment_redistribution_runs.update_one(
                {"_id": RUN, "lease": lease},
                {
                    "$set": {
                        "status": "failed",
                        "error": "Execution stopped. Committed items and receipts are retained; retry resumes pending items. If data changed, preview and explicitly confirm the remainder.",
                    }
                },
            )
            raise ConflictError(
                "Redistribution stopped. Review durable progress; retry resumes pending items without repeating committed receipts."
            ) from None
        finally:
            await self.db.assignment_redistribution_runs.update_one(
                {"_id": RUN, "lease": lease}, {"$set": {"lease": None, "lease_until": None}}
            )
        return self.public(await self.db.assignment_redistribution_runs.find_one({"_id": RUN}))

    async def apply_one(self, db, actor, lease):
        job = await db.assignment_redistribution_runs.find_one({"_id": RUN, "lease": lease})
        if not job:
            raise ConflictError("Execution lease changed.")
        item = await db.assignment_redistribution_items.find_one(
            {"run": RUN, "generation": job["generation"], "done": False}, sort=[("ordinal", 1)]
        )
        if not item:
            await db.assignment_redistribution_runs.update_one(
                {"_id": RUN, "lease": lease},
                {"$set": {"status": "completed", "completed_at": utc_now()}},
            )
            return True
        row = await document(db, item["collection"], item["id"])
        if not row:
            raise ConflictError("Source changed after preview.")
        old_daily = []
        if item["kind"] == "redistribute":
            linked, reason = await graph(db, item["collection"], row)
            old_daily = (
                await db.daily_follow_ups.find(
                    {"_id": {"$in": [ObjectId(i) for i in item["daily_ids"]]}, "is_deleted": False}
                )
                .sort("_id", 1)
                .to_list(None)
            )
            # Recheck the complete current link set, including links added after preview.
            refs = [
                {
                    (
                        "application_id"
                        if name == "applications"
                        else "lead_id"
                        if name == "leads"
                        else "case_id"
                    ): str(r["_id"])
                }
                for name, r in linked
            ]
            actual_daily = (
                await db.daily_follow_ups.find({"is_deleted": False, "$or": refs})
                .sort("_id", 1)
                .to_list(None)
                if refs
                else []
            )
            if reason or digest([linked, actual_daily]) != item["hash"]:
                raise ConflictError("Source or Daily links changed after preview.")
            settings = await AutoAssignment(db).settings()
            state = await db.auto_assignment_rotation.find_one(
                {"_id": "document_collection"}
            ) or self.engine.initial_state("document_collection", settings)
            if (
                configuration(settings) != job["configuration"]
                or position(state) != item["cursor_before"]
            ):
                raise ConflictError(
                    "Saved configuration or Document cursor changed; preview remaining records."
                )
            token = "atomic:" + digest(item["_id"])[:24]
            # The temporary null owners exist only inside this transaction; the
            # unmodified canonical allocator performs selection, cursor and receipt.
            for name, source in linked:
                await db[name].update_one({"_id": source["_id"]}, {"$set": {"assigned_to": None}})
            for name, source in linked[1:]:
                if name == "application_workflows" and source.get("case_type") != "loan":
                    await db[name].update_one(
                        {"_id": source["_id"]},
                        {"$set": {"assigned_to": item["employee_id"]}, "$inc": {"version": 1}},
                    )
            await db[item["collection"]].update_one(
                {"_id": row["_id"]},
                {"$set": {"auto_assignment_eligible": True, "assignment_token": token}},
            )
            engine = AssignmentEngine(AutoAssignment(db))
            result = await engine.allocate(
                db, item["collection"], item["id"], token, actor, "one_time_redistribution"
            )
            if result.get("status") != "assigned" or result["employee_id"] != item["employee_id"]:
                raise ConflictError("Eligibility changed after preview.")
            # The allocator synchronizes direct app/lead links; also synchronize any
            # explicit case-only copies using the same transaction and employee.
            await sync_rows(
                db,
                await db.daily_follow_ups.find(
                    {"_id": {"$in": [ObjectId(i) for i in item["daily_ids"]]}}
                ).to_list(None),
                item["employee_id"],
            )
            await write_audit_log(
                db,
                event_type="document_collection_redistributed",
                user_id=actor.require_id(),
                metadata={
                    "execution_id": RUN,
                    "item_id": item["_id"],
                    "record_id": item["id"],
                    "collection": item["collection"],
                    "reference": item.get("reference"),
                    "old_employee_id": item["old_employee_id"],
                    "employee_id": item["employee_id"],
                    "sequence": result["sequence"],
                    "mirrors": [
                        {
                            "collection": n,
                            "id": str(r["_id"]),
                            "old_employee_id": r.get("assigned_to"),
                        }
                        for n, r in linked[1:]
                    ],
                },
            )
        else:
            resolved, reason = await authority(db, row)
            if reason or digest([row, *resolved]) != item["hash"]:
                raise ConflictError("Daily authority changed after preview.")
            old_daily = [row]
            await sync_rows(db, old_daily, item["employee_id"])
        for daily in old_daily:
            current = await db.daily_follow_ups.find_one({"_id": daily["_id"]})
            if current["assigned_to"] != daily.get("assigned_to") or current.get(
                "employee_name"
            ) != daily.get("employee_name"):
                await write_audit_log(
                    db,
                    event_type="daily_ownership_synchronized",
                    user_id=actor.require_id(),
                    metadata={
                        "execution_id": RUN,
                        "item_id": item["_id"],
                        "record_id": str(daily["_id"]),
                        "old_employee_id": daily.get("assigned_to"),
                        "employee_id": item["employee_id"],
                    },
                )
        await db.assignment_redistribution_items.update_one(
            {"_id": item["_id"], "done": False}, {"$set": {"done": True, "completed_at": utc_now()}}
        )
        fenced = await db.assignment_redistribution_runs.update_one(
            {"_id": RUN, "lease": lease},
            {"$inc": {"processed": 1}, "$set": {"lease_until": utc_now() + timedelta(seconds=30)}},
        )
        if fenced.modified_count != 1:
            raise ConflictError("Execution lease changed.")
        return False
