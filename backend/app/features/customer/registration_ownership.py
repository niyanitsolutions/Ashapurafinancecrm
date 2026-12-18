"""Assignment metadata on the existing registration identity until its profile exists.

No identity or Customer is invented. These private fields never participate in
PIN, OTP, credentials, role membership or mobile-number uniqueness.
"""

from app.core.exceptions import ConflictError, NotFoundError
from app.features.customer.ownership import CustomerOwnership
from app.utils.helpers import to_object_id


async def subject_for_record(db, row):
    if row.get("customer_id"):
        return CustomerOwnership(db), row["customer_id"]
    if not row.get("user_id"):
        return None
    profiles = await db.customers.find({"user_id": row["user_id"], "is_deleted": False}, {"_id": 1}).limit(2).to_list(2)
    if len(profiles) > 1:
        raise ConflictError("Multiple Customer profiles reference this identity; no assignment was selected.")
    if profiles:
        return CustomerOwnership(db), str(profiles[0]["_id"])
    if await db.users.find_one({"_id": to_object_id(row["user_id"]), "role": "customer", "is_deleted": False}, {"_id": 1}):
        return RegistrationOwnership(db), row["user_id"]
    return None


class RegistrationOwnership(CustomerOwnership):
    collection_name = "users"
    primary_field = "registration_primary_employee_id"
    version_field = "registration_assignment_version"
    assigned_at_field = "registration_primary_assigned_at"
    assigned_by_field = "registration_primary_assigned_by"
    subject_kind = "registered_user"

    async def inspect(self, user_id):
        row = await self.db.users.find_one({"_id": to_object_id(user_id), "role": "customer", "is_deleted": False})
        if not row:
            raise NotFoundError("Registered Customer identity not found.")
        if await self.db.customers.find_one({"user_id": user_id, "is_deleted": False}, {"_id": 1}):
            raise ConflictError("The Customer profile is now available. Refresh the assignment preview.")
        view = {"_id": row["_id"], "user_id": user_id, "full_name": row.get("full_name") or "Profile not submitted", "account_bin_batch": row.get("account_bin_batch"), "account_deleted_at": row.get("account_deleted_at")}
        for source, target in ((self.primary_field, "primary_employee_id"), (self.version_field, "assignment_version")):
            if source in row:
                view[target] = row[source]
        if view.get("primary_employee_id"):
            return view, view["primary_employee_id"]
        owners = set()
        for collection in ("applications", "leads"):
            async for record in self.db[collection].find({**await self.application_scope(user_id), "is_deleted": False}, {"assigned_to": 1}):
                if record.get("assigned_to"):
                    owners.add(record["assigned_to"])
        if len(owners) > 1:
            raise ConflictError("Conflicting existing registration assignments require review; no owner was selected.")
        return view, next(iter(owners), None)

    async def application_scope(self, user_id):
        return {"user_id": user_id, "customer_id": None}

    async def mirror(self, user_id, employee_id, actor, *, preserve_transfers=False):
        scope = await self.application_scope(user_id)
        apps = await self.db.applications.find({**scope, "is_deleted": False}).to_list(None)
        await self.validate_graph(user_id, apps)
        guard = {"$nor": [{"assignment_origin": "employee_transfer", "active_work_transfer_id": {"$ne": None}}]} if preserve_transfers else {}
        changes = {"assigned_to": employee_id, "assignment_pending": False, "auto_assignment_eligible": False, "assignment_origin": "customer_primary"}
        ids = [str(row["_id"]) async for row in self.db.applications.find({**scope, "is_deleted": False, **guard}, {"_id": 1})]
        for collection in ("applications", "leads"):
            await self.db[collection].update_many({**scope, "is_deleted": False, "assigned_to": {"$ne": employee_id}, **guard}, {"$set": changes, "$inc": {"version": 1}})
        await self.db.application_workflows.update_many({"application_id": {"$in": ids}, "case_type": "loan", "is_deleted": False, "assigned_to": {"$ne": employee_id}}, {"$set": {"assigned_to": employee_id}, "$inc": {"version": 1}})
        await self.db.daily_follow_ups.update_many({"application_id": {"$in": ids}, "is_deleted": False, "assigned_to": {"$ne": employee_id}}, {"$set": {"assigned_to": employee_id}, "$inc": {"version": 1}})
        await self.db.users.update_one({"_id": to_object_id(user_id), "is_deleted": False}, {"$inc": {"registration_assignment_fence": 1}})
