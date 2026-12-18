"""Bounded, read-only input snapshot for the existing transfer graph validator.

No transfer rules are copied. Unsupported queries fail instead of falling back
to per-record network reads. Creation still revalidates live state transactionally.
"""

from bson import ObjectId

from app.shared.bounded_reads import batches, selected


class MemoryCursor:
    def __init__(self, rows):
        self.rows = rows

    def limit(self, value):
        self.rows = self.rows[:value]
        return self

    async def to_list(self, length):
        return self.rows[:length]


class Records:
    def __init__(self, rows, counts=None):
        self.rows, self.counts = rows, counts

    @staticmethod
    def matches(row, query):
        for field, value in query.items():
            if field == "$or":
                if not any(Records.matches(row, branch) for branch in value):
                    return False
            elif isinstance(value, dict):
                raise ValueError("Unsupported eligibility snapshot query")
            elif row.get(field) != value:
                return False
        return True

    async def find_one(self, query, projection=None):
        return next((row for row in self.rows if self.matches(row, query)), None)

    def find(self, query):
        return MemoryCursor([row for row in self.rows if self.matches(row, query)])

    async def count_documents(self, query):
        if set(query) != {"lead_id", "is_deleted"} or query["is_deleted"] is not False:
            raise ValueError("Unsupported eligibility count query")
        return self.counts.get(query["lead_id"], 0)


async def snapshot(db, records):
    from types import SimpleNamespace

    lead_ids = {ObjectId(ref.record_id) for ref in records if ref.entity == "lead"}
    app_ids = {ObjectId(ref.record_id) for ref in records if ref.entity == "application"}
    daily_ids = [ObjectId(ref.record_id) for ref in records if ref.entity == "daily"]
    daily_rows = await selected(db.daily_follow_ups, {"_id": {"$in": daily_ids}, "is_deleted": False}, {key: 1 for key in ["application_id", "lead_id", "customer_id", "working_key", "case_id", "is_deleted", "assigned_to", "version", "active_work_transfer_id", "assignment_origin", "customer_name", "customer_number"]}) if daily_ids else []
    lead_ids.update(ObjectId(row["lead_id"]) for row in daily_rows if row.get("lead_id"))
    app_ids.update(ObjectId(row["application_id"]) for row in daily_rows if row.get("application_id"))
    app_fields = {key: 1 for key in ["user_id", "customer_id", "lead_id", "product_category", "status", "assigned_to", "assignment_event_pending", "active_work_transfer_id", "assignment_origin", "application_code", "version", "partner_attribution", "is_deleted"]}
    apps, per_lead_apps = [], {}
    async for rows in batches(db.applications, {"is_deleted": False, "$or": [{"_id": {"$in": list(app_ids)}}, {"lead_id": {"$in": [str(value) for value in lead_ids]}}]}, app_fields):
        for row in rows:
            lid = row.get("lead_id")
            if row["_id"] in app_ids or per_lead_apps.get(lid, 0) < 2:
                apps.append(row)
            per_lead_apps[lid] = per_lead_apps.get(lid, 0) + 1
    lead_ids.update(ObjectId(row["lead_id"]) for row in apps if row.get("lead_id"))
    leads = await selected(db.leads, {"_id": {"$in": list(lead_ids)}, "is_deleted": False}, {key: 1 for key in ["full_name", "stage", "assigned_to", "assignment_event_pending", "active_work_transfer_id", "assignment_origin", "product_category", "lead_code", "version", "is_deleted"]})
    counts = {row["_id"]: row["count"] for row in await db.applications.aggregate([{"$match": {"lead_id": {"$in": [str(value) for value in lead_ids]}, "is_deleted": False}}, {"$group": {"_id": "$lead_id", "count": {"$sum": 1}}}]).to_list(None)}
    ids = [str(row["_id"]) for row in apps]
    cases = await selected(db.application_workflows, {"application_id": {"$in": ids}}, {key: 1 for key in ["application_id", "assigned_to", "case_type", "is_deleted", "moved_to_loan_management_at", "current_status", "assignment_event_pending", "version"]})
    workspaces = []
    # At most two per source are needed to preserve the existing conflict check.
    per_app, per_lead = {}, {}
    async for rows in batches(db.daily_follow_ups, {"$or": [{"application_id": {"$in": ids}}, {"lead_id": {"$in": [str(value) for value in lead_ids]}}]}, {key: 1 for key in ["application_id", "lead_id", "working_key", "case_id", "is_deleted", "assigned_to", "version"]}):
        for row in rows:
            aid, lid = row.get("application_id"), row.get("lead_id")
            if per_app.get(aid, 0) < 2 or per_lead.get(lid, 0) < 2:
                workspaces.append(row)
            per_app[aid] = per_app.get(aid, 0) + 1
            per_lead[lid] = per_lead.get(lid, 0) + 1
    cids = [ObjectId(row["customer_id"]) for row in apps if row.get("customer_id")]
    cids.extend(ObjectId(row["customer_id"]) for row in daily_rows if row.get("customer_id"))
    customers = await selected(db.customers, {"_id": {"$in": cids}, "is_deleted": False}, {"user_id": 1, "full_name": 1, "is_deleted": 1})
    users = await selected(db.users, {"_id": {"$in": [ObjectId(row["user_id"]) for row in apps if not row.get("customer_id")]}, "role": "customer", "is_deleted": False, "status": "active"}, {"role": 1, "status": 1, "is_deleted": 1})
    workspaces.extend(row for row in daily_rows if row["_id"] not in {item["_id"] for item in workspaces})
    tids = [ObjectId(row["active_work_transfer_id"]) for row in [*apps, *leads, *daily_rows] if row.get("active_work_transfer_id")]
    states = await selected(db.employee_work_transfer_states, {"_id": {"$in": tids}}, {"status": 1})
    return SimpleNamespace(applications=Records(apps, counts), leads=Records(leads), application_workflows=Records(cases), daily_follow_ups=Records(workspaces), customers=Records(customers), users=Records(users), employee_work_transfer_states=Records(states))
