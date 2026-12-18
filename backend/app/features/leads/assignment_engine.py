"""One transaction commits ownership, mirrors, cursor and audit, or none of them.

The source token is an idempotency/recovery marker, not a lease or selection lock.
Only MongoDB transactions serialize allocations. No standalone allocator runs beside it.
"""

from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.write_concern import WriteConcern

from app.core.exceptions import ConflictError
from app.features.leads.assignment_policy import (
    eligible_record,
    employee_eligibility,
    intake_filter,
)
from app.features.leads.assignment_rotation import STREAMS, normalized_order, stream_for
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.utils.datetime import utc_now

PREFIX = "atomic:"
ENGINE_VERSION = "transactional-explained-v2"


class AssignmentEngine:
    def __init__(self, service):
        self.service, self.db = service, service.db

    @staticmethod
    def initial_state(stream, settings):
        count = settings[STREAMS[stream]]
        pool = settings["employee_ids"]
        return {
            "_id": stream,
            "sequence": count,
            "revision": 0,
            "order": pool,
            "next_employee_id": pool[count % len(pool)] if pool else None,
        }

    @staticmethod
    async def decision(db, settings, state, row, collection, *, explain_all=False):
        """The sole ordered selection policy, shared with read-only Owner diagnostics."""
        # Validate persisted legacy data as well as the save API. Duplicate next
        # identities make list.index() continuation ambiguous and can stick on one
        # employee. Never silently deduplicate or rewrite the Owner's saved order.
        pool = settings["employee_ids"]
        if len(pool) != len(set(pool)):
            return {
                "employee_id": None,
                "employees": [],
                "configuration_error": "duplicate_employee_ids",
            }
        continuation = "saved_next_identity"
        old = state.get("order", [])
        anchor = state.get("next_employee_id")
        if pool and len(old) != len(set(old)) and old.count(anchor) != 1:
            # A duplicate legacy anchor has no unambiguous position. Reuse an
            # actual receipt, never a source count or an inferred modulo position.
            number = state["sequence"]
            signed = -number if state["_id"] == "document_collection" else number
            last = state.get("last_assignment") or {}
            if number and (last.get("sequence") != signed or not last.get("employee_id")):
                audit = await db.audit_logs.find_one(
                    {"event_type": "crm_auto_assigned", "metadata.sequence": signed},
                    {"metadata.employee_id": 1, "metadata.sequence": 1},
                    sort=[("created_at", -1)],
                )
                last = (audit or {}).get("metadata", {})
            if number and not last.get("employee_id"):
                return {
                    "employee_id": None,
                    "employees": [],
                    "configuration_error": "legacy_cursor_review_required",
                }
            previous = last.get("employee_id")
            next_id = pool[(pool.index(previous) + 1) % len(pool)] if previous in pool else pool[0]
            state = {**state, "next_employee_id": next_id}
            continuation = "verified_last_owner" if number else "unconsumed_initial_position"
        decisions = []
        selected = None
        for eid in normalized_order(state, settings["employee_ids"]):
            decision = (await employee_eligibility(db, [eid], row, collection))[0]
            decisions.append(decision)
            if selected is None and decision["eligible"]:
                selected = eid
                if not explain_all:
                    break
        return {"employee_id": selected, "employees": decisions, "continuation": continuation}

    async def transaction(self, callback):
        from app.features.employee_transfers.transaction import TransactionDB

        if isinstance(self.db, (PartnerSessionDB, TransactionDB)):
            # Existing caller owns commit/retry; never start a competing transaction.
            return await callback(self.db)
        async with await self.db.client.start_session() as session:

            async def run(active):
                return await callback(PartnerSessionDB(self.db, active))

            return await session.with_transaction(
                run,
                read_concern=ReadConcern("snapshot"),
                write_concern=WriteConcern("majority"),
                max_commit_time_ms=10000,
            )

    async def legacy(self, db, stream, state):
        """Adopt a proven old receipt; fence unfinished old writers into Owner review."""
        pending = state.get("pending")
        if not pending:
            return state
        records = db[pending["collection"]]
        row = await records.find_one({"_id": ObjectId(pending["record_id"])})
        consumed = row and row.get("assignment_rotation_operation") == pending["token"]
        changes = {"$unset": {"pending": ""}, "$inc": {"revision": 1}}
        if consumed and pending["sequence"] > state.get("sequence", 0):
            changes["$set"] = {
                "sequence": pending["sequence"],
                "order": pending["order"],
                "next_employee_id": pending["next_employee_id"],
            }
            await db.auto_assignment_settings.update_one(
                {"_id": "default"}, {"$max": {STREAMS[stream]: pending["sequence"]}}
            )
        elif row and not row.get("assigned_to"):
            await records.update_one(
                {"_id": row["_id"], "assigned_to": None, "assignment_token": pending["token"]},
                {
                    "$set": {
                        "assignment_token": None,
                        "assignment_pending": False,
                        "assignment_error": "legacy_assignment_review_required",
                    },
                    "$unset": {"assignment_lease_until": ""},
                    "$inc": {"version": 1},
                },
            )
        updated = await db.auto_assignment_rotation.find_one_and_update(
            {"_id": stream, "pending.token": pending["token"]},
            changes,
            return_document=ReturnDocument.AFTER,
        )
        return updated or state

    async def reconcile_legacy(self):
        for stream in STREAMS:
            state = await self.db.auto_assignment_rotation.find_one({"_id": stream})
            if not state or not state.get("pending"):
                continue

            async def reconcile(db, stream=stream):
                state = await db.auto_assignment_rotation.find_one({"_id": stream})
                if state and state.get("pending"):
                    await self.legacy(db, stream, state)

            await self.transaction(reconcile)

    async def mirrors(self, db, collection, row):
        if collection != "applications":
            return []
        result = []
        if row.get("lead_id"):
            lead = await db.leads.find_one({"_id": ObjectId(row["lead_id"]), "is_deleted": False})
            if lead:
                if lead.get("user_id") not in (None, row.get("user_id")) or lead.get(
                    "customer_id"
                ) not in (None, row.get("customer_id")):
                    raise ConflictError("Linked identity requires Owner review.")
                result.append(("leads", lead))
        case = await db.application_workflows.find_one(
            {"application_id": str(row["_id"]), "case_type": "loan", "is_deleted": False}
        )
        if case:
            result.append(("application_workflows", case))
        # Legitimate inherited owners are already applied by canonical intake. This
        # engine never silently repairs an explicit unassignment or old mismatched graph.
        if any(document.get("assigned_to") for _, document in result):
            raise ConflictError("Linked ownership requires Owner review.")
        return result

    async def inherit_customer(self, db, collection, row, actor):
        from app.features.customer.registration_ownership import subject_for_record

        if row.get("assignment_origin") == "employee_transfer" and row.get("active_work_transfer_id"):
            return {"status": "preserved", "employee_id": row.get("assigned_to")}
        subject = await subject_for_record(db, row)
        if not subject:
            return None
        ownership, subject_id = subject
        _, owner = await ownership.inspect(subject_id)
        if not owner:
            return None
        await ownership.establish(subject_id, owner, actor, source="existing_assignment")
        await ownership.mirror(subject_id, owner, actor, preserve_transfers=True)
        await db[collection].update_one({"_id": row["_id"]}, {"$set": {"auto_assignment_eligible": False, "assignment_pending": False, "assignment_error": None}})
        return {"status": "preserved", "employee_id": owner}

    async def allocate(self, db, collection, rid, token, actor, source):
        from app.features.leads.auto_assignment import AutoAssignment

        facade = AutoAssignment(db)
        row = await db[collection].find_one({"_id": ObjectId(rid), "is_deleted": False})
        if row:
            inherited = await self.inherit_customer(db, collection, row, actor)
            if inherited:
                return inherited
        if not row or row.get("assigned_to") or not row.get("auto_assignment_eligible"):
            return {"status": "preserved", "employee_id": (row or {}).get("assigned_to")}
        if row.get("assignment_token") != token or not await eligible_record(db, collection, row):
            return {"status": "review", "reason": "record_changed"}
        settings = await facade.settings()
        if not settings["enabled"]:
            return {"status": "review", "reason": "assignment_disabled"}
        stream = stream_for(collection, row)
        state = await db.auto_assignment_rotation.find_one({"_id": stream})
        if state:
            state = await self.legacy(db, stream, state)
        else:
            state = self.initial_state(stream, settings)
        decision = await self.decision(db, settings, state, row, collection)
        if decision.get("configuration_error"):
            return {
                "status": "review",
                "reason": "invalid_saved_pool"
                if decision["configuration_error"] == "duplicate_employee_ids"
                else decision["configuration_error"],
            }
        if not decision["employee_id"]:
            return {"status": "review", "reason": "no_eligible_employee"}
        related = await self.mirrors(db, collection, row)
        selected = decision["employee_id"]
        number = state["sequence"] + 1
        sequence = -number if stream == "document_collection" else number
        now = utc_now()
        evidence = {
            "engine": ENGINE_VERSION,
            "stream": stream,
            "settings_version": settings["version"],
            "pool": settings["employee_ids"],
            "product_category": row.get("product_category"),
            "branch_id": row.get("branch_id"),
            "department_id": row.get("department_id"),
            "cursor_continuation": decision["continuation"],
            "skipped": [item for item in decision["employees"] if not item["eligible"]],
        }
        links = [
            {"collection": name, "id": str(document["_id"]), "previous_employee": None}
            for name, document in related
        ]
        changed = await db[collection].update_one(
            {
                "_id": row["_id"],
                "version": row.get("version", 1),
                "assigned_to": None,
                "auto_assignment_eligible": True,
                "assignment_token": token,
                **intake_filter(collection),
            },
            {
                "$set": {
                    "assigned_to": selected,
                    "assigned_by": actor.require_id(),
                    "assigned_at": now,
                    "updated_at": now,
                    "assignment_origin": "automatic",
                    "assignment_pending": False,
                    "assignment_error": None,
                    "auto_assignment_eligible": False,
                    "assignment_rotation_operation": token,
                    "assignment_sequence": sequence,
                    "assignment_reserved_employee": selected,
                    "assignment_decision": evidence,
                    "assignment_event_pending": {
                        "employee_id": selected,
                        "sequence": sequence,
                        "actor_id": actor.require_id(),
                        "at": now,
                        "source": source,
                        "decision": evidence,
                        "reference": row.get("application_code") or row.get("lead_code") or rid,
                        "mirrors": links,
                    },
                },
                "$unset": {"assignment_lease_until": ""},
                "$inc": {"version": 1},
            },
        )
        if changed.modified_count != 1:
            raise ConflictError("Assignment source changed concurrently.")
        for name, document in related:
            changed = await db[name].update_one(
                {
                    "_id": document["_id"],
                    "assigned_to": None,
                    "version": document.get("version", 1),
                    "is_deleted": False,
                },
                {
                    "$set": {
                        "assigned_to": selected,
                        "assigned_by": actor.require_id(),
                        "assigned_at": now,
                        "assignment_origin": "automatic",
                        "auto_assignment_eligible": False,
                        "assignment_pending": False,
                        "assignment_token": None,
                    },
                    "$inc": {"version": 1},
                },
            )
            if changed.modified_count != 1:
                raise ConflictError("Linked assignment changed concurrently.")
        from app.features.daily_operations.ownership_sync import sync_source

        await sync_source(db, collection, rid)
        if collection == "applications" and row.get("lead_id"):
            await sync_source(db, "leads", row["lead_id"])
        next_id = settings["employee_ids"][
            (settings["employee_ids"].index(selected) + 1) % len(settings["employee_ids"])
        ]
        await db.auto_assignment_rotation.find_one_and_update(
            {"_id": stream},
            {
                "$set": {
                    "sequence": number,
                    "next_employee_id": next_id,
                    "order": settings["employee_ids"],
                    "last_assignment": {
                        "record_id": rid,
                        "collection": collection,
                        "reference": row.get("application_code") or row.get("lead_code") or rid,
                        "employee_id": selected,
                        "at": now,
                        "sequence": sequence,
                        "source": row.get("submission_source") or source,
                    },
                },
                "$inc": {"revision": 1},
                "$unset": {"pending": ""},
            },
            upsert=True,
        )
        # This write also fences a concurrent settings save. Mongo retries the whole
        # allocation if the saved pool changed after eligibility was read.
        fenced = await db.auto_assignment_settings.update_one(
            {"_id": "default", "version": settings["version"], "enabled": True},
            {"$set": {STREAMS[stream]: number}},
        )
        if fenced.matched_count != 1:
            raise ConflictError("Assignment settings changed concurrently.")
        from app.features.customer.registration_ownership import subject_for_record

        subject = await subject_for_record(db, row)
        if subject:
            ownership, subject_id = subject
            await ownership.establish(subject_id, selected, actor, source="rotation")
        await facade.deliver_event(collection, rid)
        return {
            "status": "assigned",
            "employee_id": selected,
            "sequence": sequence,
            "stream": stream,
        }

    async def assign(self, collection, rid, actor, source):
        records = self.db[collection]
        row = await records.find_one({"_id": ObjectId(rid), "is_deleted": False})
        if row and row.get("active_work_transfer_id") and row.get("assignment_origin") == "employee_transfer":
            return {"status": "preserved", "employee_id": row.get("assigned_to")}
        if row:
            inherited = await self.transaction(lambda db: self.inherit_customer(db, collection, row, actor))
            if inherited:
                return inherited
        if not row or row.get("assigned_to") or not row.get("auto_assignment_eligible"):
            return {"status": "preserved", "employee_id": (row or {}).get("assigned_to")}
        if not await eligible_record(self.db, collection, row):
            return {"status": "review", "reason": "record_ineligible"}
        if not (await self.service.settings())["enabled"]:
            return {"status": "review", "reason": "assignment_disabled"}
        previous = row.get("assignment_token")
        token = (
            previous
            if isinstance(previous, str) and previous.startswith(PREFIX)
            else PREFIX + str(ObjectId())
        )
        await records.update_one(
            {
                "_id": row["_id"],
                "version": row.get("version", 1),
                "assigned_to": None,
                "auto_assignment_eligible": True,
                "assignment_token": previous,
            },
            {
                "$set": {"assignment_token": token, "assignment_pending": True},
                "$inc": {"assignment_attempts": 1},
            },
        )
        current = await records.find_one({"_id": row["_id"]})
        if current.get("assigned_to"):
            return {"status": "preserved", "employee_id": current["assigned_to"]}
        token = current.get("assignment_token")
        if not isinstance(token, str) or not token.startswith(PREFIX):
            return {"status": "review", "reason": "record_changed"}
        try:
            result = await self.transaction(
                lambda db: self.allocate(db, collection, rid, token, actor, source)
            )
        except (PyMongoError, ConflictError) as exc:
            from app.features.employee_transfers.transaction import TransactionDB

            if isinstance(self.db, (PartnerSessionDB, TransactionDB)):
                raise  # The enclosing workflow must abort/retry its own transaction.
            committed = await records.find_one({"_id": row["_id"]})
            if (
                committed
                and committed.get("assigned_to")
                and committed.get("assignment_rotation_operation") == token
            ):
                return {
                    "status": "assigned",
                    "employee_id": committed["assigned_to"],
                    "sequence": committed.get("assignment_sequence"),
                    "stream": stream_for(collection, committed),
                }
            reason = (
                "transactions_required"
                if getattr(exc, "code", None) == 20
                else "assignment_unavailable"
            )
            result = {"status": "review", "reason": reason}
        if result["status"] == "review":
            await records.update_one(
                {"_id": row["_id"], "assigned_to": None, "assignment_token": token},
                {"$set": {"assignment_pending": True, "assignment_error": result["reason"]}},
            )
        return result
