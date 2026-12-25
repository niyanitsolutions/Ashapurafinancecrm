"""One grouped employee report over existing authorized read plans.

Plan capture never executes reporting aggregates. It asks existing read services to
build their predicates, then combines those plans using union/group/sort/pagination
on MongoDB. No per-employee count requests or Python record aggregation.
"""

from bson import ObjectId

from app.constants.roles import OWNER
from app.core.exceptions import ValidationError
from app.features.dashboard.analytics import analytics
from app.features.dashboard.ownership_projection import ownership_stages

REPORT_COLLECTIONS = {"leads", "applications", "application_workflows", "daily_follow_ups", "employee_work_transfers", "invoices", "referral_partners", "employees"}
LABELS = {
    "leads": "Total owned leads", "fresh": "Fresh leads", "my": "My Leads stage",
    "document_collection": "Document Collection customers", "submitted": "Submitted applications",
    "followups": "Daily customers / standalone", "pending": "Follow-up pending", "next": "Next follow-up",
    "overdue": "Overdue", "transferred": "Transferred", "reeligible": "Re-eligible",
    "daily_disburse": "Daily disbursed records", "topup": "Top-up", "rejected": "Rejected follow-ups",
    "disbursed_cases": "Disbursed loan cases", "disbursed_amount": "Loan Case amount (INR)",
}


class EmptyCursor:
    def __init__(self, branches):
        self.branches = branches

    async def to_list(self, length):
        return [{key: [] for key in self.branches}]


class PlanCollection:
    def __init__(self, parent, name):
        self.parent, self.name = parent, name

    def __getattr__(self, name):
        return getattr(self.parent.db[self.name], name)

    def aggregate(self, pipeline, **kwargs):
        if not pipeline or "$facet" not in pipeline[-1]:
            raise RuntimeError("Reporting read plan changed; employee report requires review.")
        self.parent.plans.append((self.name, pipeline))
        return EmptyCursor(pipeline[-1]["$facet"])


class PlanDB:
    def __init__(self, db):
        self.db, self.plans = db, []

    def __getitem__(self, name):
        return PlanCollection(self, name) if name in REPORT_COLLECTIONS else self.db[name]

    def __getattr__(self, name):
        return self[name]


def grouped(fields):
    return [{"$group": {"_id": "$assigned_to", **{key: {"$sum": value} for key, value in fields.items()}}}]


def condition(query):
    return {"$cond": [query, 1, 0]}


def owned():
    # A one-document metadata carrier keeps the ownership projection in a separate
    # subpipeline. Adding it directly to the existing intake pipeline would exceed
    # the deployment's 50-stage compatibility limit. No source rows are collected
    # into a large lookup array and no employee fields leave the carrier.
    fields = ("customer_id", "user_id", "assigned_to", "assignment_origin", "active_work_transfer_id")
    return [{"$lookup": {"from": "employees", "let": {"row": {key: {"$ifNull": ["$" + key, None]} for key in fields}},
        "pipeline": [{"$match": {"$expr": {"$or": [{"$ne": ["$$row.customer_id", None]}, {"$ne": ["$$row.user_id", None]}]}}}, {"$limit": 1}, {"$project": {"_id": 1}}, {"$replaceRoot": {"newRoot": "$$row"}}, *ownership_stages(), {"$project": {"_id": 0, "assigned_to": 1}}], "as": "_employee_ownership"}},
        {"$set": {"assigned_to": {"$cond": [{"$gt": [{"$size": "$_employee_ownership"}, 0]}, {"$ifNull": [{"$first": "$_employee_ownership.assigned_to"}, None]}, "$assigned_to"]}}}]


def owned_groups(fields, presentation=None):
    """Only identity-linked rows need graph resolution; standalone rows do not."""
    presentation = presentation or []
    return [{"$facet": {
        "standalone": [{"$match": {"customer_id": None, "user_id": None}}, *presentation, *grouped(fields)],
        "linked": [{"$match": {"$or": [{"customer_id": {"$ne": None}}, {"user_id": {"$ne": None}}]}}, *owned(), *presentation, *grouped(fields)],
    }}, {"$project": {"rows": {"$concatArrays": ["$standalone", "$linked"]}}},
        {"$unwind": "$rows"}, {"$replaceRoot": {"newRoot": "$rows"}}]


def pending_transfer_filter(value):
    # The existing transfer reader now nests its status predicates under $and.
    # A pending-actions subset must not be added to the active transferred stock.
    if isinstance(value, dict):
        return value.get("state.status") == "pending" or any(pending_transfer_filter(item) for item in value.values())
    return isinstance(value, list) and any(pending_transfer_filter(item) for item in value)


async def employee_performance(db, actor, filters, employee=None, *, page=1, sort="name", descending=False, compact=False):
    if sort not in {"name", "leads", "followups", "disbursed_cases", "disbursed_amount"}:
        raise ValidationError("Unsupported employee performance sort.")
    capture = PlanDB(db)
    scope = await analytics(capture, actor, filters, employee, include_finance=False,
        only_sections={"leads", "daily"} if compact else None)
    employee = scope["employee_id"]
    employee_query = {"is_deleted": False, **({"_id": ObjectId(employee)} if employee and ObjectId.is_valid(employee) else {})}
    if actor.role != OWNER and not ObjectId.is_valid(employee):
        employee_query["_id"] = {"$in": []}
    plan = [{"$match": employee_query}, {"$project": {"_id": {"$toString": "$_id"}, "name": "$display_name", "employee_marker": {"$literal": 1}}}]
    columns = []
    daily_index = 0
    for collection, pipeline in capture.plans:
        prefix, branches = pipeline[:-1], pipeline[-1]["$facet"]
        tail = None
        fresh_tail = None
        fields = {}
        if collection == "leads" and "fresh" in branches:
            fields = {"leads": 1, "fresh": 0, "my": condition({"$eq": ["$stage", "assigned"]})}
            tail = owned_groups(fields)
            fresh_tail = [*branches["fresh"][:-1], *owned_groups({"fresh": 1})]
        elif collection == "applications" and set(branches) == {"total"}:
            fields = {"document_collection": 1}
            tail = owned_groups(fields, [{"$group": {"_id": "$group_key", "assigned_to": {"$first": "$assigned_to"}}}])
        elif collection == "applications" and "submitted" in branches:
            fields = {"submitted": 1}
            tail = [*branches["submitted"][:-1], *owned_groups(fields)]
        elif collection == "daily_follow_ups":
            workflow = ("normal", "reeligible", "rejected", "disburse", "topup")[daily_index]
            daily_index += 1
            if workflow == "normal":
                # Reuse the exact overdue predicate already supplied by DailyReportDB.
                overdue = next(stage["$match"] for stage in branches["overdue"] if "$match" in stage)
                fields = {"followups": 1, "pending": condition({"$eq": ["$status", "FOLLOW UP PENDING"]}), "next": condition({"$eq": ["$status", "NEXT FOLLOW UP"]}),
                    "overdue": condition({"$and": [{"$ne": [{"$ifNull": ["$due_date", None]}, None]}, {"$lt": ["$due_date", overdue["due_date"]["$lt"]]}, {"$in": ["$status", overdue["status"]["$in"]]}]})}
            else:
                fields = {{"disburse": "daily_disburse"}.get(workflow, workflow): 1}
            tail = [*branches["total"][:-1], *grouped(fields)]
        elif collection == "employee_work_transfers":
            if any(pending_transfer_filter(stage.get("$match", {})) for stage in prefix):
                continue  # pending-action subset is already in the active total
            fields = {"transferred": 1}
            tail = [{"$group": {"_id": "$record_key", "assigned_to": {"$first": "$source.assigned_to"}}}, *grouped(fields)]
        elif collection == "application_workflows" and "disbursements" in branches:
            fields = {"disbursed_cases": 1, "disbursed_amount": "$loan_details.disbursed_amount", "disbursed_missing": condition({"$not": [{"$isNumber": "$loan_details.disbursed_amount"}]})}
            # The existing loan read model projects ownership from its application.
            # Preserve the legacy case assignment when the application is absent.
            tail = [*branches["disbursements"][:-1],
                {"$lookup": {"from": "applications", "let": {"aid": "$application_id"}, "pipeline": [{"$match": {"$expr": {"$eq": [{"$toString": "$_id"}, "$$aid"]}}}, {"$project": {"customer_id": 1, "user_id": 1, "assigned_to": 1, "assignment_origin": 1, "active_work_transfer_id": 1}}], "as": "_performance_apps"}},
                {"$set": {"_performance_app": {"$first": "$_performance_apps"}, "_performance_original": "$assigned_to"}},
                {"$set": {key: {"$cond": [{"$gt": [{"$size": "$_performance_apps"}, 0]}, {"$ifNull": ["$_performance_app." + key, None]}, "$" + key]} for key in ("customer_id", "user_id", "assigned_to", "assignment_origin", "active_work_transfer_id")}},
                *owned_groups(fields)]
        if tail is not None:
            columns.extend(key for key in fields if key not in columns and key != "disbursed_missing")
            plan.append({"$unionWith": {"coll": collection, "pipeline": [*prefix, *tail]}})
            if fresh_tail is not None:
                plan.append({"$unionWith": {"coll": collection, "pipeline": [*prefix, *fresh_tail]}})
    all_fields = [*columns, "disbursed_missing"]
    plan += [{"$group": {"_id": "$_id", "name": {"$max": "$name"}, "employee_marker": {"$max": "$employee_marker"}, **{key: {"$sum": "$" + key} for key in all_fields}}},
        {"$match": {"employee_marker": 1}},
        {"$set": {"disbursed_amount": {"$cond": [{"$gt": ["$disbursed_missing", 0]}, None, "$disbursed_amount"]}}},
        {"$sort": {sort: -1 if descending else 1, "_id": 1}},
        {"$facet": {"items": [{"$skip": (page - 1) * 20}, {"$limit": 20}], "total": [{"$count": "value"}]}}]
    result = (await db.employees.aggregate(plan, maxTimeMS=20000, allowDiskUse=True).to_list(1))[0]
    from app.features.dashboard.activity import recent_activities

    events = [] if compact else await recent_activities(db, actor, filters, employee, capture.plans)
    return {"items": [{"employee_id": row["_id"], "name": row["name"], **{key: row[key] for key in columns}} for row in result["items"]],
        "columns": [{"key": key, "label": LABELS[key]} for key in columns], "activities": events, "total": result["total"][0]["value"] if result["total"] else 0,
        "page": page, "page_size": 20, "note": "Existing employee profiles, including historical inactive employees, or the selected employee. Owner, unassigned and unresolved-ownership records remain in overall totals. Columns use their own documented business dates and module units; they must not be added across modules. Daily Completed is undefined."}
