"""Additional operational monitoring; no lifecycle or financial calculations."""

from typing import Any

from bson import ObjectId
from motor.motor_asyncio import AsyncIOMotorDatabase

from app.constants.roles import OWNER
from app.core.exceptions import ForbiddenError, ValidationError
from app.features.access_control.permission_engine import PermissionEngine
from app.features.auth.models import User
from app.features.dashboard.filters import DashboardFilters
from app.features.employee.reporting_scope import resolve_reporting_scope
from app.features.leads.auto_assignment import AutoAssignment
from app.features.leads.constants import LeadStage
from app.features.leads.service import LeadService
from app.utils.datetime import end_of_day_ist, start_of_day_ist


async def operational_summary(
    db: AsyncIOMotorDatabase[Any],
    actor: User,
    filters: DashboardFilters,
    employee: str | None = None,
    stage: str | None = None,
    page: int = 1,
    team_lead: str | None = None,
    lead_bucket: str | None = None,
) -> dict[str, Any]:
    engine = PermissionEngine(db)
    if not await engine.has_permission(actor, module="leads", resource="leads", action="view"):
        raise ForbiddenError("Lead viewing permission is required for operational monitoring.")
    if stage and stage not in LeadStage.ALL:
        raise ValidationError("Choose an existing lead stage.")
    scope, own = await resolve_reporting_scope(db, actor, employee, team_lead)
    employee_id = employee if actor.role == OWNER else own
    query: dict[str, Any] = {"is_deleted": False, **scope}
    if filters.product_category:
        query["product_category"] = filters.product_category
    if filters.source_id:
        query["source_id"] = filters.source_id
    if stage:
        query["stage"] = stage
    cohort = {**query, "created_at": {"$gte": filters.start, "$lt": filters.end}}
    application_buckets = {"applications_all": None, "applications_submitted": "submitted", "applications_draft": "draft"}
    application_bucket = lead_bucket in application_buckets
    disbursement_records = lead_bucket == "disbursements"
    schedule_buckets = {
        "followups_today": {"$gte": start_of_day_ist(), "$lt": end_of_day_ist()},
        "followups_overdue": {"$lt": start_of_day_ist(), "$ne": None},
        "followups_upcoming": {"$gte": end_of_day_ist()},
    }
    if lead_bucket in schedule_buckets:
        match = {**query, "next_follow_up_date": schedule_buckets[lead_bucket]}
        rows = await db.leads.find(match, {"lead_code": 1, "stage": 1, "assigned_to": 1}).sort(
            [("next_follow_up_date", 1), ("_id", 1)]
        ).skip((page - 1) * 20).limit(20).to_list(20)
        return {"lead_records": {"items": [{
            "id": str(row["_id"]), "code": row.get("lead_code", ""), "stage": row.get("stage"),
            "can_open": not own or row.get("assigned_to") == own,
        } for row in rows], "total": await db.leads.count_documents(match), "page": page}}
    if lead_bucket and not application_bucket and not disbursement_records:
        buckets = {"all": {}, "assigned": {"assigned_to": {"$nin": [None, ""]}},
                   "unassigned": {"$or": [{"assigned_to": None}, {"assigned_to": ""}]},
                   **{f"stage_{value}": {"stage": value} for value in LeadStage.ALL},
                   "fresh": {"stage": LeadStage.FRESH}, "rejected": {"stage": LeadStage.REJECTED},
                   "document_collection": {"stage": LeadStage.DOCUMENT_COLLECTION}}
        if lead_bucket not in buckets:
            raise ValidationError("Choose a lead ownership bucket.")
        match = {"$and": [cohort, buckets[lead_bucket]]}
        items = await db.leads.find(match, {"lead_code": 1, "stage": 1, "assigned_to": 1}).sort(
            [("created_at", -1), ("_id", -1)]
        ).skip((page - 1) * 20).limit(20).to_list(20)
        return {"lead_records": {"items": [{
            "id": str(row["_id"]), "code": row.get("lead_code", ""), "stage": row.get("stage"),
            "can_open": not own or row.get("assigned_to") == own,
        } for row in items], "total": await db.leads.count_documents(match), "page": page}}
    grouped = await db.leads.aggregate(
        [
            {"$match": cohort},
            {
                "$group": {
                    "_id": {"employee": "$assigned_to", "stage": "$stage"},
                    "count": {"$sum": 1},
                }
            },
            {
                "$group": {
                    "_id": "$_id.employee",
                    "assigned": {"$sum": "$count"},
                    "stages": {"$push": {"stage": "$_id.stage", "count": "$count"}},
                }
            },
            {"$sort": {"assigned": -1, "_id": 1}},
            {
                "$facet": {
                    "items": [{"$skip": (page - 1) * 20}, {"$limit": 20}],
                    "total": [{"$count": "value"}],
                    "cohort": [{"$group": {
                        "_id": None,
                        "total": {"$sum": "$assigned"},
                        "unassigned": {"$sum": {"$cond": [{"$in": [{"$ifNull": ["$_id", ""]}, [""]]}, "$assigned", 0]}},
                    }}],
                    "stages": [
                        {"$unwind": "$stages"},
                        {"$group": {"_id": "$stages.stage", "count": {"$sum": "$stages.count"}}},
                    ],
                }
            },
        ]
    ).to_list(1)
    result = grouped[0] if grouped else {"items": [], "total": [], "cohort": [], "stages": []}
    ids = [ObjectId(r["_id"]) for r in result["items"] if r["_id"] and ObjectId.is_valid(r["_id"])]
    names = {
        str(e["_id"]): e["display_name"]
        async for e in db.employees.find({"_id": {"$in": ids}}, {"display_name": 1})
    }
    workload = [
        {
            "employee_id": r["_id"],
            "employee": names.get(r["_id"], "Owner" if r["_id"] else "Unassigned"),
            "leads": r["assigned"],
            "stages": {s["stage"]: s["count"] for s in r["stages"]},
        }
        for r in result["items"]
    ]
    today, tomorrow = start_of_day_ist(), end_of_day_ist()
    followups = {
        "overdue": await db.leads.count_documents(
            {**query, "next_follow_up_date": {"$lt": today, "$ne": None}}
        ),
        "today": await db.leads.count_documents(
            {**query, "next_follow_up_date": {"$gte": today, "$lt": tomorrow}}
        ),
        "upcoming": await db.leads.count_documents(
            {**query, "next_follow_up_date": {"$gte": tomorrow}}
        ),
    }
    priorities = [
        {
            "id": str(r["_id"]),
            "name": r["full_name"],
            "reference": r["lead_code"],
            "due_at": r["next_follow_up_date"],
            "route": f"/leads/{r['_id']}",
        }
        async for r in db.leads.find(
            {"$and": [query, {"assigned_to": own}] if own else [query],
             "next_follow_up_date": {"$lt": tomorrow, "$ne": None}},
            {"full_name": 1, "lead_code": 1, "next_follow_up_date": 1},
        )
        .sort("next_follow_up_date", 1)
        .limit(10)
    ]
    # Use the existing tab-count implementation, including the merged application rows
    # in Document Collection. These badges are current stock, not date-cohort counts.
    tabs = (await LeadService(db).get_tab_counts(actor)).model_dump()
    cohort_totals = result["cohort"][0] if result["cohort"] else {"total": 0, "unassigned": 0}
    response: dict[str, Any] = {
        "tabs": tabs,
        "followups": followups,
        "priorities": priorities,
        "workload": workload,
        "workload_total": result["total"][0]["value"] if result["total"] else 0,
        "cohort_leads": cohort_totals["total"],
        "lead_ownership": {
            "assigned": cohort_totals["total"] - cohort_totals["unassigned"],
            "unassigned": cohort_totals["unassigned"],
        },
        "lead_cohort_stages": {row["_id"]: row["count"] for row in result["stages"] if row["_id"] in LeadStage.ALL},
        "page": page,
        "definition": "Workload counts leads created in the selected period. Follow-ups use current lead schedules. Tab badges use existing current tab rules.",
    }
    teams: dict[str, Any] = {"status": "active", "is_deleted": False}
    if own:
        profile = await db.employees.find_one({"_id": ObjectId(own)}, {"reporting_team_leads": 1})
        teams["_id"] = {"$in": [ObjectId(value) for value in (profile or {}).get("reporting_team_leads", []) if ObjectId.is_valid(value)]}
    response["team_options"] = [
        {"id": str(row["_id"]), "name": row.get("display_name", "Team lead")}
        async for row in db.employees.find(teams, {"display_name": 1}).sort("display_name", 1).limit(100)
    ]
    if own:
        selectable_scope = scope
        if employee:
            selectable_scope, _ = await resolve_reporting_scope(db, actor, None, team_lead)
        response["employee_options"] = [
            {"id": str(row["_id"]), "name": row.get("display_name", "Employee")}
            async for row in db.employees.find(
                {"_id": {"$in": [ObjectId(value) for value in selectable_scope["assigned_to"]["$in"]]}},
                {"display_name": 1},
            ).sort("display_name", 1)
        ]
    if not team_lead and await engine.has_permission(
        actor, module="daily_operations", resource="follow-ups", action="view"
    ):
        from app.features.daily_operations.service import DailyOperationsService

        daily = DailyOperationsService(db)
        all_daily = await daily.list_records(
            "follow-ups", actor, employee=employee_id or "", page_size=1
        )
        overdue_daily = await daily.list_records(
            "follow-ups",
            actor,
            employee=employee_id or "",
            overdue=True,
            sort="due_date",
            page_size=10,
        )
        response["daily_followups"] = {
            "total": all_daily["total"],
            "overdue": overdue_daily["total"],
            "priorities": [
                {
                    "id": r["id"],
                    "name": r["customer_name"],
                    "due_date": r.get("due_date"),
                    "route": f"/daily-operations/follow-ups?record={r['id']}",
                }
                for r in overdue_daily["items"]
            ],
        }
    can_view_applications = await engine.has_permission(actor, module="customer", resource="customers", action="view")
    if application_bucket and not can_view_applications:
        raise ForbiddenError("Application reporting requires Customer View.")
    if can_view_applications:
        app_query: dict[str, Any] = {
            "is_deleted": False,
            "created_at": {"$gte": filters.start, "$lt": filters.end},
        }
        app_query.update(scope)
        if filters.product_category:
            app_query["product_category"] = filters.product_category
        if application_bucket:
            bucket_status = application_buckets.get(lead_bucket or "")
            if bucket_status:
                app_query["status"] = bucket_status
            rows = await db.applications.find(app_query, {"application_code": 1, "assigned_to": 1, "status": 1}).sort(
                [("created_at", -1), ("_id", -1)]
            ).skip((page - 1) * 20).limit(20).to_list(20)
            return {"application_records": {"items": [{
                "id": str(row["_id"]), "code": row.get("application_code", ""), "status": row["status"],
                "can_open": not own or row.get("assigned_to") == own,
            } for row in rows], "total": await db.applications.count_documents(app_query), "page": page}}
        response["applications"] = {
            "total": await db.applications.count_documents(app_query),
            "submitted": await db.applications.count_documents(
                {**app_query, "status": "submitted"}
            ),
            "draft": await db.applications.count_documents({**app_query, "status": "draft"}),
        }
        recent = (
            await db.applications.find(
                {"$and": [app_query, {"assigned_to": own}] if own else [app_query], "status": "submitted"},
                {"application_code": 1, "submitted_at": 1, "customer_id": 1},
            )
            .sort("submitted_at", -1)
            .limit(10)
            .to_list(10)
        )
        customer_names = {
            str(c["_id"]): c["full_name"]
            async for c in db.customers.find(
                {
                    "_id": {
                        "$in": [ObjectId(r["customer_id"]) for r in recent if r.get("customer_id")]
                    },
                    "is_deleted": False,
                },
                {"full_name": 1},
            )
        }
        response["recent_submissions"] = [
            {
                "id": str(r["_id"]),
                "reference": r["application_code"],
                "name": customer_names.get(r.get("customer_id"), "Name not provided"),
                "route": f"/applications/{r['_id']}",
                "submitted_at": r.get("submitted_at"),
            }
            for r in recent
        ]
    can_view_disbursements = filters.product_category != "insurance" and await engine.has_permission(
        actor, module="loan_management", resource="applications", action="view"
    )
    if disbursement_records and not can_view_disbursements:
        raise ForbiddenError("Loan viewing permission is required for disbursement reports.")
    if can_view_disbursements:
        case_scope: dict[str, Any] = {"case_type": "loan", "is_deleted": False}
        case_scope.update(scope)
        pipeline: list[dict[str, Any]] = [{"$match": case_scope}]
        if filters.source_id or stage:
            # Resolve lead-only dimensions against the originating lead.
            pipeline.extend([
                {"$addFields": {"app_id": {"$convert": {"input": "$application_id", "to": "objectId", "onError": None, "onNull": None}}}},
                {"$lookup": {"from": "applications", "localField": "app_id", "foreignField": "_id", "as": "app"}},
                {"$unwind": "$app"},
                {"$addFields": {"origin_id": {"$convert": {"input": "$app.lead_id", "to": "objectId", "onError": None, "onNull": None}}}},
            ])
            pipeline.extend([{"$lookup": {"from": "leads", "localField": "origin_id", "foreignField": "_id", "as": "origin"}},
                             {"$match": {**({"origin.source_id": filters.source_id} if filters.source_id else {}),
                                         **({"origin.stage": stage} if stage else {})}}])
        pipeline.extend([
            {"$unwind": {"path": "$loan_details.disbursement_events", "preserveNullAndEmptyArrays": True}},
            {"$project": {"case_code": 1, "assigned_to": 1, "events": {"$ifNull": ["$loan_details.disbursement_events",
                {"at": "$loan_details.disbursed_at", "amount": "$loan_details.disbursed_amount"}]}}},
            {"$match": {"events.at": {"$gte": filters.start, "$lt": filters.end}, "events.amount": {"$gt": 0}}},
            {"$group": {"_id": "$_id", "case_code": {"$first": "$case_code"}, "assignee": {"$first": "$assigned_to"},
                        "transactions": {"$sum": 1}, "amount": {"$sum": "$events.amount"}}},
        ])
        if disbursement_records:
            pipeline.append({"$facet": {
                "items": [{"$sort": {"_id": -1}}, {"$skip": (page - 1) * 20}, {"$limit": 20}],
                "total": [{"$count": "value"}],
            }})
            groups = await db.application_workflows.aggregate(pipeline).to_list(1)
            result = groups[0] if groups else {"items": [], "total": []}
            return {"disbursement_records": {"items": [{
                "id": str(row["_id"]), "code": row.get("case_code") or str(row["_id"]),
                "transactions": row["transactions"], "amount": row["amount"],
                "can_open": not own or row.get("assignee") == own,
            } for row in result["items"]], "total": result["total"][0]["value"] if result["total"] else 0, "page": page}}
        pipeline.append({"$group": {"_id": None, "cases": {"$sum": 1}, "transactions": {"$sum": "$transactions"}, "amount": {"$sum": "$amount"}}})
        totals = await db.application_workflows.aggregate(pipeline).to_list(1)
        response["disbursements"] = {k: totals[0][k] if totals else 0 for k in ("cases", "transactions", "amount")}
    if actor.role == OWNER:
        response["assignment"] = {
            **await AutoAssignment(db).settings(),
            "pending": sum(
                [
                    await db[name].count_documents(
                        {"is_deleted": False, "assigned_to": None, "auto_assignment_eligible": True}
                    )
                    for name in ("leads", "applications")
                ]
            ),
            "failures": sum(
                [
                    await db[name].count_documents(
                        {"is_deleted": False, "assigned_to": None, "assignment_pending": True}
                    )
                    for name in ("leads", "applications")
                ]
            ),
            "total_assigned": await db.audit_logs.count_documents(
                {"event_type": "crm_auto_assigned"}
            ),
        }
    return response
