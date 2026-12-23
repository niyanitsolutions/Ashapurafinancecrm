"""Canonical Customer ownership. Never infer identity from a name or phone number."""

from bson import ObjectId

from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.features.referral_partner_management.kyc import audit
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.middleware.read_scope import reuse_scope
from app.utils.datetime import utc_now
from app.utils.helpers import to_object_id


class CustomerOwnership:
    collection_name = "customers"
    primary_field = "primary_employee_id"
    version_field = "assignment_version"
    assigned_at_field = "primary_assigned_at"
    assigned_by_field = "primary_assigned_by"
    subject_kind = "customer"

    def __init__(self, db):
        self.db = db

    async def project(self, row):
        if not row:
            return row
        try:
            from app.features.customer.registration_ownership import subject_for_record

            subject = await subject_for_record(self.db, row)
            if not subject:
                return {**row, "assignment_review_required": bool(row.get("application_code"))}
            service, subject_id = subject
            customer, owner = await service.inspect(subject_id)
            if row.get("user_id") and row["user_id"] != customer.get("user_id"):
                raise ConflictError("Linked Customer identity requires review.")
            if row.get("active_work_transfer_id") and row.get("assignment_origin") == "employee_transfer":
                return {**row, "assignment_subject_id": subject_id, "assignment_subject_kind": service.subject_kind, "assignment_review_required": False}
            return {**row, **({"customer_id": subject_id} if service.subject_kind == "customer" else {}), "assigned_to": owner, "assignment_subject_id": subject_id, "assignment_subject_kind": service.subject_kind, "assignment_review_required": False}
        except (ConflictError, NotFoundError, ValidationError):
            # Conflicting legacy graphs have no safely inferable employee.
            return {**row, "assigned_to": None, "assignment_review_required": True}

    @reuse_scope
    async def employee_scope(self, employee_id):
        """Read-time compatibility: exact canonical references, never mobile matching."""
        from app.features.customer.ownership_reads import OwnershipReadBatch
        from app.shared.bounded_reads import batches

        candidates = set()
        async for rows in batches(self.db.customers, {"primary_employee_id": employee_id, "is_deleted": False}, {"_id": 1}):
            candidates.update(str(row["_id"]) for row in rows)
        for name in ("applications", "leads"):
            async for rows in batches(self.db[name], {"assigned_to": employee_id, "customer_id": {"$ne": None}, "is_deleted": False}, {"customer_id": 1}):
                candidates.update(row["customer_id"] for row in rows)
        permitted = []
        identities = []
        candidates = list(candidates)
        for offset in range(0, len(candidates), 100):
            resolved = await OwnershipReadBatch(self.db).load([{"customer_id": cid} for cid in candidates[offset:offset + 100]])
            for cid, customer in resolved.customers.items():
                if resolved.owners.get(("customer", cid)) == employee_id and ("customer", cid) not in resolved.conflicts:
                    permitted.append(cid)
                    identities.append({"customer_id": cid, "user_id": {"$in": [customer.get("user_id"), None]}})
        pending = await self.pending_user_ids(employee_id)
        orphan_users = set()
        for name in ("applications", "leads"):
            async for rows in batches(self.db[name], {"customer_id": None, "assigned_to": employee_id, "is_deleted": False}, {"user_id": 1}):
                orphan_users.update(row["user_id"] for row in rows if row.get("user_id"))
        other = []
        orphan_users = list(orphan_users)
        for offset in range(0, len(orphan_users), 100):
            async for rows in batches(self.db.users, {"_id": {"$in": [to_object_id(uid) for uid in orphan_users[offset:offset + 100]]}, "registration_primary_employee_id": {"$exists": True, "$nin": [None, employee_id]}, "is_deleted": False}, {"_id": 1}):
                other.extend(str(row["_id"]) for row in rows)
        return {"$or": [{"customer_id": {"$in": permitted}}, {"customer_id": None, "$or": [{"user_id": {"$in": pending}}, {"assigned_to": employee_id, "user_id": {"$nin": other}}]}], "$and": [{"$or": [*identities, {"customer_id": None}]}]}

    @reuse_scope
    async def pending_user_ids(self, employee_id):
        from app.features.customer.ownership_reads import OwnershipReadBatch
        from app.shared.bounded_reads import batches

        ids = set()
        async for rows in batches(self.db.users, {"registration_primary_employee_id": employee_id, "is_deleted": False}, {"_id": 1}):
            ids.update(str(row["_id"]) for row in rows)
        for name in ("applications", "leads"):
            async for rows in batches(self.db[name], {"customer_id": None, "assigned_to": employee_id, "user_id": {"$ne": None}, "is_deleted": False}, {"user_id": 1}):
                ids.update(row["user_id"] for row in rows)
        result = []
        ids = list(ids)
        for offset in range(0, len(ids), 100):
            rows = [{"user_id": uid} for uid in ids[offset:offset + 100]]
            resolved = await OwnershipReadBatch(self.db).load(rows)
            result.extend(row["user_id"] for row in rows if resolved.project(row).get("assigned_to") == employee_id)
        return result


    async def inspect(self, customer_id):
        customer = await self.db.customers.find_one({"_id": to_object_id(customer_id), "is_deleted": False})
        if not customer:
            raise NotFoundError("Customer not found.")
        mismatch = await self.db.applications.find_one({"customer_id": customer_id, "is_deleted": False, "user_id": {"$nin": [customer.get("user_id"), None]}}, {"application_code": 1})
        if mismatch:
            raise ConflictError(f"Application {mismatch.get('application_code') or mismatch['_id']} has a conflicting Customer identity reference; no assignments changed.")
        if customer.get("primary_employee_id"):
            return customer, customer["primary_employee_id"]
        owners = set()
        registration = await self.db.users.find_one({"_id": to_object_id(customer["user_id"]), "is_deleted": False}, {"registration_primary_employee_id": 1})
        if (registration or {}).get("registration_primary_employee_id"):
            return customer, registration["registration_primary_employee_id"]
        apps = await self.db.applications.find({**await self.application_scope(customer_id), "is_deleted": False}, {"_id": 1, "assigned_to": 1, "lead_id": 1}).to_list(None)
        owners.update(row["assigned_to"] for row in apps if row.get("assigned_to"))
        lead_ids = [row["lead_id"] for row in apps if row.get("lead_id")]
        if customer.get("converted_from_lead_id"):
            lead_ids.append(customer["converted_from_lead_id"])
        async for lead in self.db.leads.find({"is_deleted": False, "$or": [{"customer_id": customer_id}, {"_id": {"$in": [to_object_id(value) for value in lead_ids]}}]}, {"assigned_to": 1}):
            if lead.get("assigned_to"):
                owners.add(lead["assigned_to"])
        async for case in self.db.application_workflows.find({"application_id": {"$in": [str(row["_id"]) for row in apps]}, "case_type": "loan", "is_deleted": False}, {"assigned_to": 1}):
            if case.get("assigned_to"):
                owners.add(case["assigned_to"])
        if len(owners) > 1:
            raise ConflictError("Conflicting existing Customer assignments require review; no owner was selected.")
        return customer, next(iter(owners), None)

    async def application_scope(self, customer_id):
        customer = await self.db.customers.find_one({"_id": to_object_id(customer_id), "is_deleted": False}, {"user_id": 1})
        if not customer:
            raise NotFoundError("Customer not found.")
        return {"$or": [{"customer_id": customer_id}, {"customer_id": None, "user_id": customer["user_id"]}]}

    def assignment_fields(self, employee_id, actor):
        return {self.primary_field: employee_id, self.assigned_at_field: utc_now(), self.assigned_by_field: actor.require_id()}

    async def validate_graph(self, subject_id, apps):
        """Reject conflicting explicit foreign keys before any mirror is written."""
        subject, _ = await self.inspect(subject_id)
        customer_id = subject_id if self.subject_kind == "customer" else None
        user_id = subject["user_id"]
        app_ids = [str(row["_id"]) for row in apps]
        lead_ids = [to_object_id(row["lead_id"]) for row in apps if row.get("lead_id")]
        for row in apps:
            if row.get("user_id") not in {None, user_id} or row.get("customer_id") not in {None, customer_id}:
                raise ConflictError(f"Application {row['_id']} has conflicting identity references; no assignments changed.")
        lead_scope = {"$or": [{"_id": {"$in": lead_ids}}, {"customer_id": customer_id}]} if customer_id else {"_id": {"$in": lead_ids}}
        daily_scope = {"$or": [{"application_id": {"$in": app_ids}}, {"customer_id": customer_id}]} if customer_id else {"application_id": {"$in": app_ids}}
        checks = [("leads", lead_scope), ("application_workflows", {"application_id": {"$in": app_ids}}), ("daily_follow_ups", daily_scope)]
        for name, scope in checks:
            async for row in self.db[name].find({**scope, "is_deleted": False}, {"customer_id": 1, "user_id": 1, "application_id": 1}):
                if row.get("customer_id") not in {None, customer_id} or row.get("user_id") not in {None, user_id}:
                    raise ConflictError(f"Linked {name} record {row['_id']} has conflicting identity references; no assignments changed.")
                if name == "daily_follow_ups" and row.get("application_id") and row["application_id"] not in app_ids:
                    linked = await self.db.applications.find_one({"_id": to_object_id(row["application_id"])}, {"customer_id": 1, "user_id": 1})
                    if not linked or linked.get("customer_id") not in {None, customer_id} or linked.get("user_id") not in {None, user_id}:
                        raise ConflictError(f"Daily record {row['_id']} has a conflicting Application reference; no assignments changed.")

    async def establish(self, customer_id, employee_id, actor, *, source):
        """Caller owns a Mongo transaction, including any rotation consumption."""
        customer, prior = await self.inspect(customer_id)
        selected = prior or employee_id
        if not selected:
            return None
        if not customer.get("primary_employee_id"):
            changed = await self.db[self.collection_name].update_one({"_id": customer["_id"], self.primary_field: None}, {"$set": self.assignment_fields(selected, actor), "$inc": {self.version_field: 1}})
            if changed.modified_count != 1:
                raise ConflictError("Customer ownership changed concurrently. Retry the original request.")
            await self.mirror(customer_id, selected, actor, preserve_transfers=True)
            await audit(self.db, getattr(self.db, "session", None), actor, "customer_primary_assignment_established", customer_id=customer_id if self.subject_kind == "customer" else None, registered_user_id=customer_id if self.subject_kind == "registered_user" else None, employee_id=selected, source=source if source == "rotation" else "existing_assignment" if prior else source)
        return selected

    async def mirror(self, customer_id, employee_id, actor, *, preserve_transfers=False):
        scope = await self.application_scope(customer_id)
        changes = {"assigned_to": employee_id, "assigned_by": actor.require_id(), "assigned_at": utc_now(), "assignment_pending": False, "auto_assignment_eligible": False, "assignment_origin": "customer_primary"}
        apps = await self.db.applications.find({**scope, "is_deleted": False}, {"_id": 1, "lead_id": 1, "user_id": 1, "customer_id": 1, "assignment_origin": 1, "active_work_transfer_id": 1}).to_list(None)
        await self.validate_graph(customer_id, apps)
        transferred_ids = [row["_id"] for row in apps if preserve_transfers and row.get("assignment_origin") == "employee_transfer" and row.get("active_work_transfer_id")]
        app_ids = [str(row["_id"]) for row in apps if row["_id"] not in transferred_ids]
        lead_ids = [to_object_id(row["lead_id"]) for row in apps if row.get("lead_id") and row["_id"] not in transferred_ids]
        await self.db.applications.update_many({**scope, "is_deleted": False, "assigned_to": {"$ne": employee_id}, "_id": {"$nin": transferred_ids}}, {"$set": changes, "$inc": {"version": 1}})
        if self.subject_kind == "customer":
            customer = await self.db.customers.find_one({"_id": to_object_id(customer_id)}, {"user_id": 1})
            await self.db.applications.update_many({"user_id": customer["user_id"], "customer_id": None, "is_deleted": False}, {"$set": {"customer_id": customer_id}, "$inc": {"version": 1}})
            await self.db.users.update_one({"_id": to_object_id(customer["user_id"]), "is_deleted": False}, {"$set": {"registration_primary_employee_id": employee_id}, "$inc": {"registration_assignment_fence": 1}})
        lead_scope = {"$nor": [{"assignment_origin": "employee_transfer", "active_work_transfer_id": {"$ne": None}}]} if preserve_transfers else {}
        await self.db.leads.update_many({"is_deleted": False, "$or": [{"customer_id": customer_id}, {"_id": {"$in": lead_ids}}], "assigned_to": {"$ne": employee_id}, **lead_scope}, {"$set": changes, "$inc": {"version": 1}})
        await self.db.application_workflows.update_many({"application_id": {"$in": app_ids}, "case_type": "loan", "is_deleted": False, "assigned_to": {"$ne": employee_id}}, {"$set": {"assigned_to": employee_id}, "$inc": {"version": 1}})
        await self.db.daily_follow_ups.update_many({"is_deleted": False, "$or": [{"customer_id": customer_id}, {"application_id": {"$in": app_ids}}], "assigned_to": {"$ne": employee_id}, "application_id": {"$nin": [str(value) for value in transferred_ids]}}, {"$set": {"assigned_to": employee_id}, "$inc": {"version": 1}})

    async def operational_differences(self, customer_id, employee_id):
        return await self.db.applications.find({**await self.application_scope(customer_id), "is_deleted": False, "assignment_origin": "employee_transfer", "active_work_transfer_id": {"$ne": None}, "assigned_to": {"$ne": employee_id}}, {"_id": 1, "assigned_to": 1}).to_list(None)

    async def employee_eligible(self, customer_id, employee_id):
        from app.features.leads.assignment_policy import employee_eligibility
        from app.features.leads.auto_assignment import AutoAssignment

        contexts = await self.db.applications.find({**await self.application_scope(customer_id), "is_deleted": False}).to_list(None)
        if not contexts:
            return await AutoAssignment(self.db).active(employee_id)
        for context in contexts:
            if not (await employee_eligibility(self.db, [employee_id], context, "applications"))[0]["eligible"]:
                return False
        return True

    async def reassign(self, customer_id, employee_id, actor, *, version=None, enforce_eligibility=True, allow_owner_identity=False):
        if actor.role != "owner":
            raise ForbiddenError("Only Owners can change a Customer's primary employee.")
        if not ObjectId.is_valid(employee_id):
            raise ValidationError("Invalid employee_id.")
        from app.features.leads.assignment_engine import AssignmentEngine
        from app.features.leads.auto_assignment import AutoAssignment

        async def apply(db):
            service = type(self)(db)
            customer, prior = await service.inspect(customer_id)
            revision = customer.get("assignment_version", 0)
            if customer.get("account_bin_batch") or customer.get("account_deleted_at"):
                raise ConflictError("A Customer in Bin cannot be reassigned.")
            employee = await db.employees.find_one({"_id": to_object_id(employee_id), "is_deleted": False})
            owner_identity = allow_owner_identity and await db.users.find_one({"_id": to_object_id(employee_id), "role": "owner", "status": "active", "is_deleted": False})
            if not employee and not owner_identity:
                raise ValidationError("Unknown employee_id.")
            if employee and not await AutoAssignment(db).active(employee_id):
                raise ValidationError("Selected employee or login is inactive.")
            transferred = await service.operational_differences(customer_id, employee_id)
            if prior == employee_id and not transferred:
                await service.establish(customer_id, employee_id, actor, source="owner")
                await service.mirror(customer_id, employee_id, actor)
                return {"customer_id": customer_id, "kind": self.subject_kind, "status": "already_assigned", "assignment_version": revision}
            if version is not None and revision != version:
                raise ConflictError("Customer assignment changed. Refresh the preview.")
            if enforce_eligibility and not await service.employee_eligible(customer_id, employee_id):
                raise ValidationError("Selected employee is not eligible for every Customer product.")
            query = {"_id": customer["_id"], self.version_field: revision} if "assignment_version" in customer else {"_id": customer["_id"], self.version_field: {"$exists": False}}
            result = await db[self.collection_name].update_one(query, {"$set": self.assignment_fields(employee_id, actor), "$inc": {self.version_field: 1}})
            if result.modified_count != 1:
                raise ConflictError("Customer assignment changed concurrently.")
            await service.mirror(customer_id, employee_id, actor)
            await audit(db, db.session if isinstance(db, PartnerSessionDB) else None, actor, "customer_primary_reassigned" if prior != employee_id else "customer_primary_assignment_synchronized", customer_id=customer_id if self.subject_kind == "customer" else None, registered_user_id=customer_id if self.subject_kind == "registered_user" else None, previous_employee_id=prior, employee_id=employee_id, assignment_version=revision + 1, synchronized_transfers=[{"application_id": str(row["_id"]), "previous_employee_id": row["assigned_to"]} for row in transferred])
            return {"customer_id": customer_id, "kind": self.subject_kind, "status": "assigned", "assignment_version": revision + 1}

        return await AssignmentEngine(AutoAssignment(self.db)).transaction(apply)


class CustomerOwnedRead:
    """Additive repository projection; normal reads activate legacy compatibility."""

    async def _owned_model(self, doc):
        if doc and not doc.get("is_deleted"):
            if self.collection_name == "customers":
                try:
                    _, owner = await CustomerOwnership(self._db).inspect(str(doc["_id"]))
                    doc = {**doc, "primary_employee_id": owner, "assignment_review_required": False}
                except ConflictError:
                    doc = {**doc, "assignment_review_required": True}
                return self.model.model_validate(doc)
            source = doc
            if self.collection_name == "application_workflows":
                if doc.get("case_type") != "loan":
                    return self.model.model_validate(doc)
                source = await self._db.applications.find_one({"_id": to_object_id(doc["application_id"]), "is_deleted": False})
            if source and (source.get("customer_id") or source.get("user_id")):
                effective = await CustomerOwnership(self._db).project(source)
                doc = {**doc, "assigned_to": effective["assigned_to"], "assignment_review_required": effective["assignment_review_required"]}
        return self.model.model_validate(doc) if doc else None

    async def _owned_models(self, docs):
        from app.features.customer.ownership_reads import OwnershipReadBatch
        from app.shared.bounded_reads import selected

        sources = docs
        if self.collection_name == "customers":
            sources = [{"customer_id": str(doc["_id"]), "user_id": doc.get("user_id")} for doc in docs if not doc.get("is_deleted")]
        elif self.collection_name == "application_workflows":
            ids = [to_object_id(doc["application_id"]) for doc in docs if doc.get("case_type") == "loan" and not doc.get("is_deleted")]
            sources = await selected(self._db.applications, {"_id": {"$in": ids}, "is_deleted": False}, {"customer_id": 1, "user_id": 1, "assigned_to": 1, "assignment_origin": 1, "active_work_transfer_id": 1, "application_code": 1}) if ids else []
        resolved = await OwnershipReadBatch(self._db).load(sources) if sources else None
        applications = {str(row["_id"]): row for row in sources if row.get("_id")}
        result = []
        for doc in docs:
            view = doc
            if resolved and not doc.get("is_deleted"):
                if self.collection_name == "customers":
                    cid = str(doc["_id"])
                    view = {**doc, "primary_employee_id": resolved.owners.get(("customer", cid)), "assignment_review_required": ("customer", cid) in resolved.conflicts}
                elif self.collection_name == "application_workflows":
                    source = applications.get(doc["application_id"])
                    if doc.get("case_type") == "loan" and source:
                        effective = resolved.project(source)
                        view = {**doc, "assigned_to": effective.get("assigned_to"), "assignment_review_required": effective["assignment_review_required"]}
                else:
                    effective = resolved.project(doc)
                    view = {**doc, "assigned_to": effective.get("assigned_to"), "assignment_review_required": effective["assignment_review_required"]}
            result.append(self.model.model_validate(view))
        return result

    async def _ownership_scope(self, query):
        employee = query.get("assigned_to")
        if isinstance(employee, str) and len(employee) == 24 and (self.collection_name != "application_workflows" or query.get("case_type") == "loan"):
            query = dict(query)
            query.pop("assigned_to")
            scope = await CustomerOwnership(self._db).employee_scope(employee)
            base = {"$and": [scope, {"assignment_origin": {"$ne": "employee_transfer"}}]}
            transfer = {"assigned_to": employee, "assignment_origin": "employee_transfer", "active_work_transfer_id": {"$ne": None}}
            query["$and"] = [*query.get("$and", []), {"$or": [base, transfer]}]
        return query

    async def find_by_id(self, doc_id, *, include_deleted=False):
        query = {"_id": to_object_id(doc_id)}
        if not include_deleted:
            query["is_deleted"] = False
        return await self._owned_model(await self.collection.find_one(query))

    async def find_many(self, filters=None, *, skip=0, limit=20, sort=None, include_deleted=False):
        query = dict(filters or {})
        if not include_deleted:
            query["is_deleted"] = False
        query = await self._ownership_scope(query)
        cursor = self.collection.find(query)
        if sort:
            cursor = cursor.sort(sort)
        from app.shared.bounded_reads import page

        cursor = cursor.sort([*(sort or []), ("_id", 1)] if not sort or not any(key == "_id" for key, _ in sort) else sort)
        return await self._owned_models(await page(cursor.skip(skip).limit(limit), limit))

