"""Employee work transfers; current ownership is authoritative, history is participant-scoped."""

import hashlib
import json

from bson import ObjectId
from pymongo.errors import DuplicateKeyError, OperationFailure

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.features.daily_operations.linked import OpenLinkedRequest, open_linked
from app.features.daily_operations.service import DailyOperationsService
from app.features.employee_transfers.schemas import Create, Record, Save
from app.features.employee_transfers.transaction import TransactionDB
from app.shared.audit_log import AuditLog
from app.utils.datetime import utc_now


async def audit(db, actor, event, **metadata):
    entry = AuditLog(event_type=event, user_id=actor.require_id(), metadata=metadata)
    await db.audit_logs.insert_one(entry.model_dump(by_alias=True, exclude={"id"}))


class Transfers:
    def __init__(self, db):
        self.db = db

    async def employee(self, actor, owner=False):
        if owner and actor.role == "owner" and actor.status == "active":
            return None
        if actor.role != "employee" or actor.status != "active":
            raise ForbiddenError("An active employee account is required for transfers.")
        employee = await self.db.employees.find_one(
            {"user_id": actor.require_id(), "is_deleted": False, "status": "active"}
        )
        if not employee:
            raise ForbiddenError("An active employee profile is required for transfers.")
        return employee

    async def destination(self, employee_id, touch=False):
        row = await self.db.employees.find_one(
            {"_id": ObjectId(employee_id), "status": "active", "is_deleted": False}
        )
        user = (
            await self.db.users.find_one(
                {
                    "_id": ObjectId(row["user_id"]),
                    "status": "active",
                    "is_deleted": False,
                }
            )
            if row
            else None
        )
        if not row or not user:
            raise ValidationError("Select an active employee account.")
        from app.core.exceptions import UnauthorizedError
        from app.features.auth.models import User
        from app.features.auth.role_context import effective_user

        try:
            await effective_user(self.db, User.model_validate(user), "employee")
        except UnauthorizedError as exc:
            raise ValidationError("Select an active employee account.") from exc
        if touch:
            for collection, document in [(self.db.employees, row), (self.db.users, user)]:
                changed = await collection.update_one(
                    {"_id": document["_id"], "status": "active", "is_deleted": False},
                    {"$inc": {"work_transfer_revision": 1}},
                )
                if changed.modified_count != 1:
                    raise ConflictError(
                        "The destination employee changed. Refresh before transferring."
                    )
        return row

    async def resolve(self, ref: Record, employee_id=None):
        entity, rid = ref.entity, ref.record_id
        if entity == "daily":
            workspace = await self.db.daily_follow_ups.find_one({"_id": ObjectId(rid), "is_deleted": False})
            if not workspace or (employee_id and workspace.get("assigned_to") != employee_id):
                raise NotFoundError("Record is unavailable or no longer assigned to you.")
            if workspace.get("application_id") or workspace.get("lead_id"):
                graph = await self.resolve(Record(entity="application" if workspace.get("application_id") else "lead", record_id=workspace.get("application_id") or workspace["lead_id"]), employee_id)
                if not graph["workspace"] or graph["workspace"]["_id"] != workspace["_id"]:
                    raise ConflictError("Existing follow-up linkage requires Owner review.")
                # A linked workspace is a view of its canonical intake record;
                # opening Transfer from Daily must not rewrite that source module.
                return graph
            if workspace.get("case_id") or not workspace.get("assigned_to"):
                raise ConflictError("Linked ownership requires Owner review before transferring.")
            customer = await self.db.customers.find_one({"_id": ObjectId(workspace["customer_id"]), "is_deleted": False}) if workspace.get("customer_id") else None
            return {"entity": "daily", "record_id": rid, "key": f"daily:{rid}", "history_key": f"daily:{rid}", "tracking": workspace,
                    "primary": workspace, "lead": None, "app": None, "customer": customer, "mirrors": [("daily_follow_ups", workspace)],
                    "workspace": workspace, "source_module": "daily_follow_up"}
        lead = app = None
        if entity == "lead":
            lead = await self.db.leads.find_one({"_id": ObjectId(rid), "is_deleted": False})
            if not lead or (employee_id and lead.get("assigned_to") != employee_id):
                raise NotFoundError("Record is unavailable or no longer assigned to you.")
            apps = (
                await self.db.applications.find({"lead_id": rid, "is_deleted": False})
                .limit(2)
                .to_list(2)
            )
            if len(apps) > 1:
                raise ConflictError(
                    "This lead has multiple applications. Ask the Owner to review its assignment."
                )
            app = apps[0] if apps else None
        else:
            app = await self.db.applications.find_one({"_id": ObjectId(rid), "is_deleted": False})
            if not app or (employee_id and app.get("assigned_to") != employee_id):
                raise NotFoundError("Record is unavailable or no longer assigned to you.")
            if app.get("lead_id"):
                lead = await self.db.leads.find_one(
                    {"_id": ObjectId(app["lead_id"]), "is_deleted": False}
                )
                if (
                    not lead
                    or await self.db.applications.count_documents(
                        {"lead_id": app["lead_id"], "is_deleted": False}
                    )
                    != 1
                ):
                    raise ConflictError("Linked lead assignment requires Owner review.")
        primary = app or lead
        if not primary or primary.get("product_category") != "loan":
            raise ValidationError("Only loan intake records can be transferred here.")
        owner = primary.get("assigned_to")
        if not owner or (employee_id and owner != employee_id):
            raise NotFoundError("Record is unavailable or no longer assigned to you.")
        if lead and lead.get("stage") not in {"fresh", "assigned", "document_collection"}:
            raise ConflictError("This record is no longer in the transferable Leads workflow.")
        if app and (
            app.get("status") not in {"draft", "submitted"}
            or (
                app.get("partner_attribution") and not app["partner_attribution"].get("released_at")
            )
        ):
            raise ConflictError("This application is not available in the transfer workflow.")
        mirrors = [("applications", app)] if app else []
        if lead:
            mirrors.append(("leads", lead))
        case = (
            await self.db.application_workflows.find_one({"application_id": str(app["_id"])})
            if app
            else None
        )
        if case:
            if (
                case.get("is_deleted")
                or case.get("case_type") != "loan"
                or case.get("moved_to_loan_management_at")
                or case.get("current_status") in {"disbursed", "cancelled", "rejected"}
            ):
                raise ConflictError(
                    "This record has left intake. Use the existing authorized management workflow."
                )
            mirrors.append(("application_workflows", case))
        for _collection, row in mirrors:
            if row.get("assigned_to") != owner or row.get("assignment_event_pending"):
                raise ConflictError(
                    "Linked ownership is inconsistent or an assignment is still processing. Ask the Owner to review it."
                )
        # A lead can acquire its first application after being transferred. Keep
        # its original chain and capability until the next transfer stamps both.
        tracking = primary
        if app and lead and lead.get("active_work_transfer_id"):
            if app.get("active_work_transfer_id") not in {None, lead["active_work_transfer_id"]}:
                raise ConflictError("Linked transfer history requires Owner review.")
            if not app.get("active_work_transfer_id"):
                tracking = lead
        key = f"application:{app['_id']}" if app else f"lead:{lead['_id']}"
        query = {
            "$or": ([{"application_id": str(app["_id"])}] if app else [])
            + ([{"lead_id": str(lead["_id"])}] if lead else [])
        }
        workspaces = await self.db.daily_follow_ups.find(query).limit(2).to_list(2)
        if len(workspaces) > 1 or any(
            row.get("is_deleted") or not row.get("working_key") or row.get("case_id")
            for row in workspaces
        ):
            raise ConflictError(
                "Existing follow-up linkage requires Owner review; no duplicate will be created."
            )
        if workspaces and workspaces[0].get("application_id") not in {
            None,
            str(app["_id"]) if app else None,
        }:
            raise ConflictError("Existing follow-up belongs to another application.")
        customer = (
            await self.db.customers.find_one(
                {"_id": ObjectId(app["customer_id"]), "is_deleted": False}
            )
            if app and app.get("customer_id")
            else None
        )
        if app and app.get("customer_id") and (not customer or customer.get("user_id") != app.get("user_id")):
            raise ConflictError("Customer linkage requires Owner review.")
        if app and not app.get("customer_id"):
            # Direct PIN drafts can precede profile creation. Ownership is on the
            # real Application; transferring it must not manufacture a Customer.
            account = await self.db.users.find_one({"_id": ObjectId(app["user_id"]), "role": "customer", "is_deleted": False, "status": "active"}, {"_id": 1})
            if not account:
                raise ConflictError("Application account linkage requires Owner review.")
        return {
            "entity": "application" if app else "lead",
            "record_id": str(primary["_id"]),
            "key": key,
            "history_key": f"lead:{lead['_id']}" if lead else key,
            "tracking": tracking,
            "primary": primary,
            "lead": lead,
            "app": app,
            "customer": customer,
            "mirrors": mirrors,
            "workspace": workspaces[0] if workspaces else None,
            "source_module": {"fresh": "fresh_leads", "assigned": "my_leads", "document_collection": "document_collection"}.get((lead or {}).get("stage"), "document_collection"),
        }

    async def eligibility(self, records, actor):
        own = await self.employee(actor, owner=True)
        from app.features.employee_transfers.eligibility_reads import snapshot

        # Daily selections use the same bounded graph snapshot after resolving their exact links.
        reader = Transfers(await snapshot(self.db, records))
        result = []
        for ref in records:
            try:
                graph = await reader.resolve(ref, str(own["_id"]) if own else None)
                previous = (
                    await reader.db.employee_work_transfer_states.find_one(
                        {"_id": ObjectId(graph["tracking"]["active_work_transfer_id"])}
                    )
                    if graph["tracking"].get("active_work_transfer_id")
                    else None
                )
                if previous and previous["status"] == "pending":
                    raise ConflictError(
                        "Accept the incoming transfer through Update before transferring it again."
                    )
                source = graph["customer"] or graph["lead"] or {}
                result.append(
                    {
                        "requested_id": ref.record_id,
                        "requested_entity": ref.entity,
                        "eligible": True,
                        "entity": graph["entity"],
                        "record_id": graph["record_id"],
                        "version": graph["primary"].get("version", 1),
                        "code": graph["primary"].get("application_code")
                        or graph["primary"].get("lead_code"),
                        "name": source.get("full_name") or graph["primary"].get("customer_name", ""),
                    }
                )
            except (ConflictError, NotFoundError, ValidationError) as exc:
                result.append(
                    {
                        "requested_id": ref.record_id,
                        "requested_entity": ref.entity,
                        "eligible": False,
                        "reason": exc.message,
                    }
                )
        return result

    async def create(self, payload: Create, actor):
        own = await self.employee(actor, owner=True)
        sender = str(own["_id"]) if own else None
        if sender == payload.destination_employee_id:
            raise ValidationError("Choose a different destination employee.")
        fingerprint = hashlib.sha256(
            json.dumps(
                payload.model_dump(mode="json", exclude={"request_key"}), sort_keys=True
            ).encode()
        ).hexdigest()
        receipt_id = f"{actor.require_id()}:{payload.request_key}"
        previous = await self.db.employee_work_transfer_batches.find_one({"_id": receipt_id})
        if previous:
            if previous["fingerprint"] != fingerprint:
                raise ConflictError("This request key was used for a different selection.")
            return previous["result"]
        try:
            async with await self.db.client.start_session() as session, session.start_transaction():
                bound = TransactionDB(self.db, session)
                service = Transfers(bound)
                await service.employee(actor, owner=True)
                target = await service.destination(payload.destination_employee_id, touch=True)
                graphs, seen = [], set()
                for index, ref in enumerate(payload.records):
                    try:
                        graph = await service.resolve(ref, sender)
                        if ref.version is None or graph["primary"].get("version", 1) != ref.version:
                            raise ConflictError(
                                "Record changed since selection. Refresh and review it again."
                            )
                        if graph["key"] in seen:
                            raise ValidationError(
                                "The selection contains the same linked record twice."
                            )
                        seen.add(graph["key"])
                        graphs.append(graph)
                    except (ConflictError, NotFoundError, ValidationError) as exc:
                        raise ConflictError(
                            f"Selection {index + 1}: {exc.message} No records were transferred."
                        ) from exc
                ids = []
                for graph in graphs:
                    primary = graph["primary"]
                    sender = primary["assigned_to"]
                    if sender == payload.destination_employee_id:
                        raise ValidationError("Choose a different destination employee.")
                    sender_profile = own or await bound.employees.find_one({"_id": ObjectId(sender)}, {"display_name": 1})
                    prior_id = graph["tracking"].get("active_work_transfer_id")
                    prior = (
                        await bound.employee_work_transfer_states.find_one(
                            {"_id": ObjectId(prior_id)}
                        )
                        if prior_id
                        else None
                    )
                    if prior and prior["status"] == "pending":
                        raise ConflictError(
                            "Accept the pending transfer before transferring this record again. No records were transferred."
                        )
                    tid, now = ObjectId(), utc_now()
                    source = graph["customer"] or graph["lead"] or {}
                    sequence = graph["tracking"].get("work_transfer_sequence", 0) + 1
                    origin = await bound.employee_work_transfers.find_one({"record_key": graph["history_key"]}, sort=[("sequence", 1)])
                    original_employee = (origin or {}).get("original_employee_id") or (origin or {}).get("sender_id") or sender
                    source_module = (origin or {}).get("source_module") or graph["source_module"]
                    row = {
                        "_id": tid,
                        "record_key": graph["history_key"],
                        "entity": graph["entity"],
                        "record_id": graph["record_id"],
                        "record_oid": primary["_id"],
                        "customer_oid": (graph["customer"] or {}).get("_id"),
                        "code": primary.get("application_code") or primary.get("lead_code"),
                        "customer_name": source.get("full_name") or primary.get("customer_name", ""),
                        "sender_id": sender,
                        "sender_name": (sender_profile or {}).get("display_name", "Owner"),
                        "recipient_id": payload.destination_employee_id,
                        "recipient_name": target["display_name"],
                        "reason": payload.reason.strip(),
                        "created_at": now,
                        "initiated_by": actor.require_id(),
                        "sequence": sequence,
                        "previous_transfer_id": prior_id,
                        "source_module": source_module,
                        "original_employee_id": original_employee,
                        "batch_id": str(payload.request_key),
                    }
                    for collection, document in graph["mirrors"]:
                        changed = await bound[collection].update_one(
                            {
                                "_id": document["_id"],
                                "assigned_to": sender,
                                "version": document.get("version", 1),
                                "is_deleted": False,
                            },
                            {
                                "$set": {
                                    "assigned_to": payload.destination_employee_id,
                                    "assigned_by": actor.require_id(),
                                    "assigned_at": now,
                                    "updated_by": actor.require_id(),
                                    "updated_at": now,
                                    "assignment_origin": "employee_transfer",
                                    "assignment_pending": False,
                                    "auto_assignment_eligible": False,
                                    "active_work_transfer_id": str(tid),
                                    "work_transfer_sequence": sequence,
                                    **({"employee_name": target["display_name"]} if collection == "daily_follow_ups" else {}),
                                },
                                "$inc": {"version": 1},
                            },
                        )
                        if changed.modified_count != 1:
                            raise ConflictError(
                                "Ownership changed during transfer. No records were transferred."
                            )
                    if graph["workspace"] and graph["entity"] != "daily":
                        workspace = graph["workspace"]
                        changed = await bound.daily_follow_ups.update_one(
                            {"_id": workspace["_id"], "version": workspace.get("version", 1)},
                            {
                                "$set": {
                                    "assigned_to": payload.destination_employee_id,
                                    "employee_name": target["display_name"],
                                    "active_work_transfer_id": str(tid),
                                    "assignment_origin": "employee_transfer",
                                },
                                "$inc": {"version": 1},
                            },
                        )
                        if changed.modified_count != 1:
                            raise ConflictError(
                                "The existing follow-up changed. No records were transferred."
                            )
                    await bound.employee_work_transfers.insert_one(row)
                    await bound.employee_work_transfer_states.insert_one(
                        {"_id": tid, "status": "pending", "version": 1}
                    )
                    await bound.employee_work_transfer_events.insert_one(
                        {
                            "transfer_id": str(tid),
                            "event": "created",
                            "actor_id": actor.require_id(),
                            "created_at": now,
                        }
                    )
                    if prior:
                        await bound.employee_work_transfer_states.update_one(
                            {"_id": prior["_id"]},
                            {"$set": {"status": "transferred_again"}, "$inc": {"version": 1}},
                        )
                        await bound.employee_work_transfer_events.insert_one(
                            {
                                "transfer_id": prior_id,
                                "event": "transferred_again",
                                "next_transfer_id": str(tid),
                                "actor_id": actor.require_id(),
                                "created_at": now,
                            }
                        )
                    await audit(
                        bound,
                        actor,
                        "employee_work_transferred",
                        transfer_id=str(tid),
                        record_key=graph["key"],
                        previous_employee_id=sender,
                        employee_id=payload.destination_employee_id,
                        batch_id=str(payload.request_key),
                    )
                    ids.append(str(tid))
                result = {"transfer_ids": ids, "count": len(ids)}
                await bound.employee_work_transfer_batches.insert_one(
                    {"_id": receipt_id, "fingerprint": fingerprint, "result": result}
                )
            return result
        except (DuplicateKeyError, OperationFailure) as exc:
            if isinstance(exc, OperationFailure) and not (
                exc.code == 112 or exc.has_error_label("TransientTransactionError")
            ):
                raise
            previous = await self.db.employee_work_transfer_batches.find_one({"_id": receipt_id})
            if previous and previous["fingerprint"] == fingerprint:
                return previous["result"]
            raise ConflictError(
                "Another ownership change is processing. Refresh and retry this same request; no partial batch was saved."
            ) from None

    async def transfer(self, tid, actor):
        if not ObjectId.is_valid(tid):
            raise NotFoundError("Transfer not found.")
        own = await self.employee(actor, owner=True)
        row = await self.db.employee_work_transfers.find_one({"_id": ObjectId(tid)})
        if not row or (own and str(own["_id"]) not in {row["sender_id"], row["recipient_id"]}):
            raise NotFoundError("Transfer not found.")
        return row, own

    async def current(self, tid, actor):
        row, own = await self.transfer(tid, actor)
        if not own or row["recipient_id"] != str(own["_id"]):
            raise ForbiddenError("Only the current recipient can update this transfer.")
        graph = await self.resolve(
            Record(entity=row["entity"], record_id=row["record_id"]), str(own["_id"])
        )
        if graph["tracking"].get("active_work_transfer_id") != tid:
            raise ConflictError("This record has been transferred again or reassigned.")
        state = await self.db.employee_work_transfer_states.find_one({"_id": row["_id"]})
        if not state or state["status"] not in {"pending", "accepted"}:
            raise ConflictError("This transfer is no longer current.")
        return row, own, graph, state

    async def work(self, tid, actor, preview=True):
        _row, _own, graph, _state = await self.current(tid, actor)
        if graph["entity"] == "daily":
            from app.features.daily_operations.service import public

            return public(graph["workspace"])
        service = TransferDaily(self.db, tid)
        from app.features.customer.models import Application
        from app.features.leads.models import Lead

        source = (
            Application.model_validate(graph["app"]) if graph["app"] else None,
            Lead.model_validate(graph["lead"]) if graph["lead"] else None,
        )
        return await open_linked(
            service,
            OpenLinkedRequest(entity=graph["entity"], record_id=graph["record_id"]),
            actor,
            transfer_source=source,
            preview=preview,
        )

    async def save(self, tid, payload: Save, actor):
        await self.employee(actor)
        receipt_id = f"{actor.require_id()}:{payload.request_key}"
        data = payload.model_dump(exclude={"request_key"}, mode="json")
        fingerprint = hashlib.sha256(json.dumps([tid, data], sort_keys=True).encode()).hexdigest()
        prior = await self.db.employee_work_transfer_updates.find_one({"_id": receipt_id})
        if prior:
            if prior["fingerprint"] != fingerprint:
                raise ConflictError("This save key was used for different details.")
            return prior["result"]
        try:
            async with await self.db.client.start_session() as session, session.start_transaction():
                bound = TransactionDB(self.db, session)
                service = Transfers(bound)
                row, own, graph, state = await service.current(tid, actor)
                expected = (graph["workspace"] or {}).get("version", 1)
                if payload.version != expected:
                    raise ConflictError("The follow-up changed. Reload before updating.")
                primary = graph["primary"]
                collection = bound.daily_follow_ups if graph["entity"] == "daily" else bound.applications if graph["app"] else bound.leads
                changed = await collection.update_one(
                    {
                        "_id": primary["_id"],
                        "version": primary.get("version", 1),
                        "assigned_to": str(own["_id"]),
                        "active_work_transfer_id": primary.get("active_work_transfer_id"),
                    },
                    {"$inc": {"version": 1}},
                )
                if changed.modified_count != 1:
                    raise ConflictError("Ownership changed. Reload before updating.")
                workspace = await service.work(tid, actor, preview=False)
                from app.features.daily_operations.schemas import FollowUpInput

                updated = await TransferDaily(bound, tid).save(
                    "follow-ups",
                    FollowUpInput.model_validate(
                        {key: value for key, value in data.items() if key != "version"}
                    ),
                    actor,
                    record_id=workspace["id"],
                    version=workspace["version"],
                )
                await bound.daily_follow_ups.update_one(
                    {"_id": ObjectId(updated["id"])},
                    {"$set": {"active_work_transfer_id": tid, "assignment_origin": "employee_transfer"}},
                )
                now = utc_now()
                if state["status"] == "pending":
                    changed = await bound.employee_work_transfer_states.update_one(
                        {"_id": row["_id"], "status": "pending", "version": state["version"]},
                        {
                            "$set": {
                                "status": "accepted",
                                "accepted_by": actor.require_id(),
                                "accepted_at": now,
                                "daily_id": updated["id"],
                                "daily_oid": ObjectId(updated["id"]),
                            },
                            "$inc": {"version": 1},
                        },
                    )
                    if changed.modified_count != 1:
                        raise ConflictError("This acceptance changed. Reload before updating.")
                    await bound.employee_work_transfer_events.insert_one(
                        {
                            "transfer_id": tid,
                            "event": "accepted",
                            "actor_id": actor.require_id(),
                            "created_at": now,
                            "daily_id": updated["id"],
                        }
                    )
                await audit(
                    bound,
                    actor,
                    "employee_transfer_follow_up_saved",
                    transfer_id=tid,
                    daily_id=updated["id"],
                    accepted=state["status"] == "pending",
                )
                result = {"id": updated["id"], "transfer_id": tid}
                await bound.employee_work_transfer_updates.insert_one(
                    {"_id": receipt_id, "fingerprint": fingerprint, "result": result}
                )
            return result
        except (DuplicateKeyError, OperationFailure) as exc:
            if isinstance(exc, OperationFailure) and not (
                exc.code == 112 or exc.has_error_label("TransientTransactionError")
            ):
                raise
            previous = await self.db.employee_work_transfer_updates.find_one({"_id": receipt_id})
            if previous and previous["fingerprint"] == fingerprint:
                return previous["result"]
            raise ConflictError(
                "Another transfer update is processing. Retry the same save after refreshing."
            ) from None


class TransferDaily(DailyOperationsService):
    """Feature-level capability, valid only for the current recipient's exact transfer."""

    def __init__(self, db, transfer_id):
        super().__init__(db)
        self.transfer_id = transfer_id

    async def authorize(self, actor, resource, action="view"):
        if resource != "follow-ups" or action not in {"view", "create", "edit"}:
            raise ForbiddenError("This capability only permits the transferred follow-up.")
        await Transfers(self.db).current(self.transfer_id, actor)

    async def authorize_lead_view(self, actor):
        await Transfers(self.db).current(self.transfer_id, actor)

    async def get(self, kind, record_id, actor):
        _row, _own, graph, _state = await Transfers(self.db).current(self.transfer_id, actor)
        candidate = await self.db.daily_follow_ups.find_one(
            {"_id": ObjectId(record_id), "is_deleted": False}
        )
        if not candidate or not graph["workspace"] or candidate["_id"] != graph["workspace"]["_id"]:
            raise NotFoundError("Transferred follow-up not found.")
        return await super().get(kind, record_id, actor)
