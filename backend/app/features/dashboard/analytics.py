"""Read-only dashboard reports. Existing module predicates remain authoritative.

The Daily facet adapter consumes the existing count-only read pipeline, preserving
its ownership, transfer, status and customer-grouping rules. It never intercepts
writes or replaces the module's filtering implementation.
"""

from copy import deepcopy
from decimal import Decimal
from typing import Any

from bson import ObjectId

from app.constants.roles import EMPLOYEE, OWNER
from app.core.exceptions import ForbiddenError, ValidationError
from app.features.access_control.permission_engine import PermissionEngine
from app.features.customer.repository import ApplicationRepository
from app.features.dashboard.filters import DashboardFilters
from app.features.dashboard.read_filters import (
    TransferReportDB,
    application_source_stages,
    case_source_stages,
)
from app.features.dashboard.report_reads import ReportSelection
from app.features.dashboard.widget_providers import _scope_to_employee
from app.features.employee_transfers.placement import placement_stages
from app.features.leads.repository import LeadRepository
from app.utils.datetime import to_ist, utc_now


def period(filters: DashboardFilters, field: str) -> dict[str, Any]:
    return {} if filters.date_range == "all_time" else {
        field: {"$gte": filters.start, "$lt": filters.end}
    }


def date_series(field: str, filters=None) -> list[dict[str, Any]]:
    # Adapt the bucket size, never silently truncate historical records.
    days = (filters.end - filters.start).days if filters and filters.date_range != "all_time" else 10000
    format_string = "%Y-%m-%d" if days <= 93 else "%Y-%m" if days <= 730 else "%Y"
    return [
        {"$match": {field: {"$type": "date"}}},
        {"$group": {"_id": {"$dateToString": {
            "date": "$" + field, "format": format_string, "timezone": "Asia/Kolkata",
        }}, "count": {"$sum": 1}}},
        {"$sort": {"_id": 1}},
    ]


def metric(key, label, value, unit, definition, route=None):
    return {"key": key, "label": label, "value": value, "unit": unit,
            "definition": definition, "route": route}


async def facet(db, collection, pipeline, branches):
    result = await db[collection].aggregate(
        [*pipeline, {"$facet": branches}], maxTimeMS=15000
    ).to_list(1)
    return result[0] if result else {key: [] for key in branches}


def count(rows, field="value"):
    return rows[0][field] if rows else 0


async def permitted_case_statuses(db, actor, module, statuses):
    """Same child-if-present, otherwise-parent policy as require_stage_permission."""
    if actor.role == OWNER:
        return list(statuses)
    from app.features.access_control.repository import PermissionRepository

    engine = PermissionEngine(db)
    catalog = await PermissionRepository(db).find_by_module(module)
    await engine.prepare_snapshot(actor, catalog)
    children = {row.resource for row in catalog if "view" in row.actions}
    allowed = []
    for status in statuses:
        resource = f"applications.{status}"
        if await engine.has_permission(actor, module=module,
            resource=resource if resource in children else "applications", action="view"):
            allowed.append(status)
    return allowed


class DailyReportDB:
    """Dashboard-only extension of an authorized count pipeline, fail closed on drift."""

    def __init__(self, db, extra, financial=False, selection=None, workflow=None, filters=None, compact=False):
        self.db, self.extra, self.financial = db, extra, financial
        self.pipeline = None
        self.result = {}
        self.selection, self.workflow = selection, workflow
        self.filters = filters
        self.compact = compact

    def __getitem__(self, name):
        return self if name == "daily_follow_ups" else self.db[name]

    def __getattr__(self, name):
        return self[name]

    def aggregate(self, pipeline):
        plan = deepcopy(pipeline)
        if not plan or set(plan[-1].get("$facet", {})) != {"total"}:
            raise RuntimeError("Daily count pipeline changed; dashboard report requires review.")
        total = plan[-1]["$facet"]["total"]
        if not total or total[-1] != {"$count": "value"}:
            raise RuntimeError("Daily count unit changed; dashboard report requires review.")
        grouped = total[:-1]
        date_field = "disbursed_at" if self.financial else "date"
        branches = {
            "total": total,
            "statuses": [*grouped, {"$group": {"_id": "$status", "count": {"$sum": 1}}}],
            **({"trend": [*grouped, *date_series(date_field, self.filters)]} if not self.compact else {}),
        }
        if not self.financial:
            from datetime import timedelta

            from app.features.daily_operations.service import OPEN_STATUSES
            from app.utils.datetime import start_of_day_ist

            today = start_of_day_ist()
            branches["overdue"] = [*grouped, {"$match": {"due_date": {"$lt": today, "$ne": None}, "status": {"$in": OPEN_STATUSES}}}, {"$count": "value"}]
            branches["upcoming"] = [*grouped, {"$match": {"due_date": {"$gte": today}, "status": {"$in": OPEN_STATUSES}}}, {"$count": "value"}]
            branches["due_today"] = [*grouped, {"$match": {"due_date": {"$gte": today, "$lt": today + timedelta(days=1)}, "status": {"$in": OPEN_STATUSES}}}, {"$count": "value"}]
            if not self.compact:
                branches["priorities"] = [*grouped, {"$match": {"due_date": {"$lt": today, "$ne": None}, "status": {"$in": OPEN_STATUSES}}}, {"$sort": {"due_date": 1, "_id": 1}}, {"$limit": 8}, {"$project": {"_id": 0, "id": {"$toString": "$_id"}, "name": "$customer_name", "due_date": 1, "status": 1}}]
        if self.financial:
            branches["money"] = [{"$group": {"_id": None,
                "amount": {"$sum": "$disbursed_amount"}}}]
        if self.selection:
            branches = self.selection.extend("daily_follow_ups", branches, daily_workflow=self.workflow)
        self.pipeline = [*plan[:-1], {"$match": self.extra}, {"$facet": branches}]
        return DailyReportCursor(self.db.daily_follow_ups.aggregate(self.pipeline, maxTimeMS=15000), self)


class DailyReportCursor:
    def __init__(self, cursor, report):
        self.cursor, self.report = cursor, report

    async def to_list(self, length):
        rows = await self.cursor.to_list(length)
        self.report.result = rows[0] if rows else {}
        if self.report.selection:
            self.report.selection.capture("daily_follow_ups", self.report.result)
        return rows


async def daily_report(db, actor, filters, employee, selection=None, compact=False):
    from app.features.daily_operations.service import DailyOperationsService
    from app.features.employee_transfers.views import listing

    reports = {}
    for workflow in ("normal", "reeligible", "rejected", "disburse", "topup"):
        field = "disbursed_at" if workflow == "disburse" else "date"
        extra = period(filters, field)
        if filters.product_category:
            extra["linked_application.product_category"] = filters.product_category
        if filters.source_id:
            extra["lead.source_id"] = filters.source_id
        proxy = DailyReportDB(db, extra, financial=workflow == "disburse", selection=selection, workflow=workflow, filters=filters, compact=compact)
        await DailyOperationsService(proxy).list_records(
            "follow-ups", actor, employee=employee or "", workflow=workflow,
            customer_view=True, count_only=True,
        )
        reports[workflow] = proxy.result
    # Transfer placement/participant predicates remain the existing read model's.
    transfer_db = TransferReportDB(db, filters)
    transfer_filters = {"employee": employee} if actor.role == OWNER and employee else {}
    transferred = await listing(transfer_db, actor, active_only=True, count_only=True,
        filters=transfer_filters)
    pending_transfers = await listing(transfer_db, actor, status="pending", direction="all" if actor.role == OWNER else "incoming", active_only=True, count_only=True, filters=transfer_filters)
    if selection and selection.key in {"daily_transferred", "daily_transfer_pending"}:
        pending_only = selection.key == "daily_transfer_pending"
        records = await listing(transfer_db, actor, active_only=True, page=selection.page, page_size=20,
            status="pending" if pending_only else "", direction="incoming" if pending_only and actor.role != OWNER else "all", filters=transfer_filters)
        selection.result = {"items": [{"id": row["id"], "reference": row.get("code") or "Transferred work",
            "name": row.get("customer_name"), "status": row.get("status"), "route": None} for row in records["items"]],
            "total": records["total"], "page": selection.page, "page_size": 20}
    normal = reports["normal"]
    cards = [metric("daily_total", "Daily Follow-up", count(normal["total"]), "customers / standalone rows",
                    "Existing normal Daily customer grouping, filtered by record date.", "/daily-operations/follow-ups")]
    states = {row["_id"]: row["count"] for row in normal["statuses"]}
    for key, label, value in (
        ("pending", "Follow-up pending", states.get("FOLLOW UP PENDING", 0)),
        ("next", "Next follow-up", states.get("NEXT FOLLOW UP", 0)),
        ("overdue", "Overdue follow-ups", count(normal["overdue"])),
        ("due_today", "Follow-ups due today", count(normal["due_today"])),
        ("upcoming", "Scheduled today or later", count(normal["upcoming"])),
    ):
        cards.append(metric("daily_" + key, label, value, "customers / standalone rows", "Existing normal Daily customer grouping and open-status rules. Selected period applies to record date; overdue/upcoming compare due date with today in IST.", "/daily-operations/follow-ups"))
    for key, label, route in (
        ("reeligible", "Re-eligible", "/daily-operations/follow-ups?workflow=reeligible"),
        ("rejected", "Rejected follow-ups", "/daily-operations/rejected"),
        ("disburse", "Daily disbursed records", "/daily-operations/follow-ups?workflow=disburse"),
        ("topup", "Top-up eligible", "/daily-operations/follow-ups?workflow=topup"),
    ):
        cards.append(metric("daily_" + key, label, count(reports[key]["total"]),
            "records" if key in {"disburse", "topup"} else "customers / standalone rows",
            "Existing Daily workflow predicates; disbursements use disbursement date, other views use record date.", route))
    cards.append(metric("daily_transferred", "Transferred", transferred["total"], "active transferred records",
        "Existing active-transfer read model, by transfer creation date. Employee stock is current incoming work; sender history stays in All History. Owner employee filters use current recipient assignment. Product/source use exact source-record references.", "/daily-operations/transferred"))
    cards.append(metric("daily_transfer_pending", "Pending transfer actions", pending_transfers["total"], "pending transfers", "Existing pending active transfers by transfer creation date. Employee actions include incoming transfers only; acceptance still uses the existing follow-up Save workflow.", "/daily-operations/transferred"))
    cards.append(metric("daily_amount", "Daily disbursed amount", count(reports["disburse"].get("money", []), "amount"),
        "INR", "Actual saved Daily disbursement amount, by disbursement date. Not added to Loan Case disbursements.", "/daily-operations/follow-ups?workflow=disburse"))
    return {"cards": cards, "statuses": normal["statuses"], "trend": normal.get("trend", []), "priorities": normal.get("priorities", []),
        "notes": ["Daily has no canonical Completed status; no completion count is inferred.",
                  "Product/source filters count only exactly linked application/lead rows; standalone rows have no authoritative product/source.",
                  "Daily and Loan Case financial totals are separate reporting sources and must not be added."]}


async def analytics(db, actor, filters, employee=None, *, drilldown=None, page=1, include_finance=True, partner=None, stage=None, only_sections=None):
    if actor.role not in {OWNER, EMPLOYEE}:
        raise ForbiddenError("Staff access required.")
    if partner and (actor.role != OWNER or not ObjectId.is_valid(partner)):
        raise ForbiddenError("Owner access and a valid Partner reference are required.")
    if stage:
        from app.features.leads.constants import LeadStage

        if drilldown != "leads_total" or stage not in LeadStage.ALL:
            raise ValidationError("Choose a supported lead-stage drill-down.")
    own = await _scope_to_employee(db, actor)
    if employee and not ObjectId.is_valid(employee):
        raise ValidationError("Choose a valid employee.")
    if actor.role != OWNER:
        if employee and employee != own:
            raise ForbiddenError("You may only report on your own assignment.")
        employee = own
    elif employee and not await db.employees.find_one({"_id": ObjectId(employee), "is_deleted": False}, {"_id": 1}):
        raise ValidationError("Employee not found.")
    engine = PermissionEngine(db)
    selection = ReportSelection(drilldown, page, stage=stage)

    async def read(collection, pipeline, branches):
        data = await facet(db, collection, pipeline, selection.extend(collection, branches))
        selection.capture(collection, data)
        return data

    async def permitted(module, resource):
        return await engine.has_permission(actor, module=module, resource=resource, action="view")

    response = {"generated_at": utc_now(), "range": filters.date_range, "employee_id": employee,
        "sections": {}, "navigation_note": "Open module links use existing routes. Destination lists may show their own filters; dashboard filters are not silently forwarded to unsupported destinations."}
    if (only_sections is None or "leads" in only_sections) and (not drilldown or drilldown.startswith("leads_") or drilldown == "document_collection") and await permitted("leads", "leads"):
        from app.features.leads.repository import ASSIGNED_SENTINEL, UNASSIGNED_SENTINEL
        from app.features.leads.service import LeadService

        repo = LeadRepository(db)
        query = await repo._ownership_scope({"is_deleted": False,
            **({"assigned_to": employee} if employee else {}),
            **({"product_category": filters.product_category} if filters.product_category else {}),
            **({"source_id": filters.source_id} if filters.source_id else {}), **period(filters, "created_at")})
        fresh_assigned, fresh_creator = await LeadService(db)._scope_query(actor, UNASSIGNED_SENTINEL, "fresh")
        fresh = await repo._ownership_scope(repo._build_query(search=None, source_id=None,
            product_category=None, product_id=None, assigned_to=fresh_assigned,
            created_by=fresh_creator, status=None, stage="fresh", exclude_stage=None))
        assigned, creator = await LeadService(db)._scope_query(actor, ASSIGNED_SENTINEL, None)
        assigned_query = await repo._ownership_scope(repo._build_query(search=None, source_id=None,
            product_category=None, product_id=None, assigned_to=assigned,
            created_by=creator, status=None, stage=None, exclude_stage="rejected"))
        placement = await placement_stages(db)
        lead_prefix = [{"$match": query}]
        if actor.role != OWNER:
            from app.features.dashboard.ownership_projection import ownership_stages

            # The existing Lead read policy includes one's own unassigned drafts.
            # Resolve their canonical owner before accepting that exception; a stale
            # null mirror must never expose another employee's customer.
            drafts = {**{key: value for key, value in query.items() if key not in {"assigned_to", "$and", "$or"}}, "assigned_to": None, "created_by": actor.require_id()}
            lead_prefix.append({"$unionWith": {"coll": "leads", "pipeline": [
                {"$match": drafts}, *ownership_stages(), {"$match": {"assigned_to": None}},
            ]}})
        lead_prefix += placement
        data = await read("leads", lead_prefix, {
            "total": [{"$count": "value"}],
            "fresh": [{"$match": fresh}, {"$count": "value"}],
            "assigned_total": [{"$match": assigned_query}, {"$count": "value"}],
            "stages": [{"$group": {"_id": "$stage", "count": {"$sum": 1}}}],
            "sources": [{"$group": {"_id": "$source_id", "count": {"$sum": 1}}}, {"$sort": {"count": -1}}, {"$limit": 12}],
            **({"trend": date_series("created_at", filters)} if only_sections is None else {}),
        })
        stage_counts = {row["_id"]: row["count"] for row in data["stages"]}
        source_ids = [ObjectId(row["_id"]) for row in data["sources"] if ObjectId.is_valid(row["_id"])]
        names = {str(row["_id"]): row["name"] for row in await db.lead_sources.find(
            {"_id": {"$in": source_ids}}, {"name": 1}).limit(12).to_list(12)}
        source_rows = [{"_id": names.get(row["_id"], "Unspecified source"), "count": row["count"]} for row in data["sources"]]
        option_scope = {key: value for key, value in query.items() if key not in {"created_at", "source_id", "product_category"}}
        option_ids = await db.leads.distinct("source_id", option_scope)
        # Master-data labels only, not customer/lead records. Preserve the existing
        # source selector across period/product changes without a hidden source cap.
        options = await db.lead_sources.find({"_id": {"$in": [ObjectId(value) for value in option_ids if ObjectId.is_valid(value)]}}, {"name": 1}).sort([("name", 1), ("_id", 1)]).to_list(None)
        response["source_options"] = [{"id": str(row["_id"]), "label": row["name"]} for row in options]
        cards = [metric("leads_total", "Total leads", count(data["total"]), "leads",
                        "Non-deleted leads created in the selected period, using existing ownership and transfer placement.", None)]
        if only_sections is None and not drilldown and filters.date_range != "all_time":
            try:
                previous_start = filters.start - (filters.end - filters.start)
            except OverflowError:
                previous_start = None
            if previous_start:
                previous_prefix = deepcopy(lead_prefix)
                previous_bounds = {"$gte": previous_start, "$lt": filters.start}
                previous_prefix[0]["$match"]["created_at"] = previous_bounds
                for part in previous_prefix:
                    if "$unionWith" in part and part["$unionWith"]["coll"] == "leads":
                        part["$unionWith"]["pipeline"][0]["$match"]["created_at"] = previous_bounds
                previous = await read("leads", previous_prefix, {"comparison": [{"$count": "value"}]})
                cards[0]["comparison"] = {"value": count(previous["comparison"]), "label": "Previous equal-length period; both periods use current ownership and transfer placement."}
        cards.append(metric("leads_assigned_total", "Assigned leads", count(data["assigned_total"]), "leads", "Exact existing Assigned-tab assignment-presence and rejected-exclusion rules, intersected with dashboard date and employee scope.", "/leads/assigned"))
        for lead_stage, label, route in (("fresh", "Fresh leads", "/leads"), ("assigned", "Assigned-stage leads", "/leads/assigned"), ("rejected", "Rejected leads", "/leads/rejected")):
            value = count(data["fresh"]) if lead_stage == "fresh" else stage_counts.get(lead_stage, 0)
            cards.append(metric("leads_" + lead_stage, label, value, "leads", "Existing Fresh-tab assignment-presence rules for Fresh; current persisted stage for other lead stages. Creation-date cohort, not stage-change event counts.", route))
        from app.features.leads.document_collection import CollectionFilters, pipeline
        dc_filters = CollectionFilters(assigned_to=employee, product_category=filters.product_category, source_id=filters.source_id)
        if filters.date_range != "all_time":
            from datetime import timedelta
            dc_filters.created_from = to_ist(filters.start).date()
            dc_filters.created_until = to_ist(filters.end - timedelta(microseconds=1)).date()
        dc = await read("applications", await pipeline(db, actor, dc_filters, decorate=drilldown == "document_collection"), {"total": [{"$group": {"_id": "$group_key", "name": {"$first": "$name"}, "customer_code": {"$first": "$customer.customer_code"}, "application_code": {"$first": "$application_code"}}}, {"$count": "value"}]})
        cards.append(metric("document_collection", "Document Collection", count(dc["total"]), "customer groups", "Exact existing grouped intake pipeline, creation-date filtered before grouping.", "/leads/document-collection"))
        response["sections"]["leads"] = {"cards": cards, "stages": data["stages"], "sources": source_rows, "trend": data.get("trend", []), "notes": ["Lead stages are overlapping business populations with customer-grouped intake. They are not a single additive funnel or conversion percentage.", "Lead sources show the 12 largest source groups, not an exhaustive total."]}
    if (only_sections is None or "applications" in only_sections) and (not drilldown or drilldown.startswith("applications_")) and await permitted("customer", "customers"):
        query = await ApplicationRepository(db)._ownership_scope({"is_deleted": False, **({"assigned_to": employee} if employee else {}), **({"product_category": filters.product_category} if filters.product_category else {})})
        prefix = [{"$match": query}]
        prefix += application_source_stages(filters.source_id)
        data = await read("applications", prefix, {
            "created": [{"$match": period(filters, "created_at")}, {"$count": "value"}],
            "draft": [{"$match": {"status": "draft", **period(filters, "created_at")}}, {"$count": "value"}],
            "submitted": [{"$match": {"status": "submitted", **period(filters, "submitted_at")}}, {"$count": "value"}],
        })
        response["sections"]["applications"] = {"cards": [
            metric("applications_" + key, label, count(data[key]), "applications", definition, None)
            for key, label, definition in (("created", "Applications created", "Application creation date; includes independent intentional applications."), ("draft", "Draft applications", "Current draft state, by application creation date."), ("submitted", "Applications submitted", "Current submitted state, by submitted_at, independent of creation date."))], "notes": ["Application counts are not customer counts. Approval belongs to the case workflow."]}
    if (only_sections is None or "daily" in only_sections) and (not drilldown or drilldown.startswith("daily_")) and await permitted("daily_operations", "follow-ups"):
        response["sections"]["daily"] = await daily_report(db, actor, filters, employee, selection, compact=only_sections is not None)
    from app.features.workflow_engine.constants import InsuranceStatus, LoanStatus

    loan_statuses = await permitted_case_statuses(db, actor, "loan_management", LoanStatus.ALL) if (only_sections is None or "loans" in only_sections) and (not drilldown or drilldown.startswith("loan_")) and filters.product_category != "insurance" else []
    if loan_statuses:
        from app.features.loan_management.service import LoanCaseService
        from app.features.workflow_engine.repository import ApplicationWorkflowRepository

        query = await ApplicationWorkflowRepository(db)._ownership_scope({"is_deleted": False,
            "case_type": "loan", "current_status": {"$in": loan_statuses}, **({"assigned_to": employee} if employee else {})})
        prefix = [{"$match": query}]
        prefix += case_source_stages(filters.source_id)
        paid = [{"$match": {"current_status": "disbursed", **period(filters, "loan_details.disbursed_at")}}]
        data = await read("application_workflows", prefix, {
            "stages": [{"$match": {**period(filters, "created_at"), **LoanCaseService._LOAN_MANAGEMENT_GATE}}, {"$group": {"_id": "$current_status", "count": {"$sum": 1}}}],
            "disbursements": [*paid, {"$group": {"_id": None, "count": {"$sum": 1},
                "amount": {"$sum": "$loan_details.disbursed_amount"},
                "missing": {"$sum": {"$cond": [{"$isNumber": "$loan_details.disbursed_amount"}, 0, 1]}}}}],
            "trend": [*paid, *date_series("loan_details.disbursed_at", filters)],
        })
        stages = {row["_id"]: row["count"] for row in data["stages"]}
        disbursed = data["disbursements"][0] if data["disbursements"] else {"count": 0, "amount": 0, "missing": 0}
        amount = None if disbursed["missing"] else disbursed["amount"]
        response["sections"]["loans"] = {"cards": [
            metric("loan_ready", "Ready for disbursement", stages.get("send_for_disbursement", 0), "loan cases", "Current send-for-disbursement status, by case creation date.", "/loan-management/send-for-disbursement"),
            metric("loan_rejected", "Rejected loan cases", stages.get("rejected", 0), "loan cases", "Current rejected case status, by case creation date.", "/loan-management/rejected"),
            metric("loan_disbursed", "Disbursed loan cases", disbursed["count"], "loan cases", "Current disbursed status, by actual recorded disbursement date.", "/loan-management/disbursements"),
            metric("loan_amount", "Loan Case disbursed amount", amount, "INR", "Recorded actual disbursed_amount only. Unavailable if any matching case lacks a numeric amount; never substitutes an offer.", "/loan-management/disbursements"),
            metric("loan_average", "Average disbursement", (amount / disbursed["count"]) if amount is not None and disbursed["count"] else None, "INR", "Actual recorded amount divided by disbursed cases; unavailable without complete amounts or a nonzero denominator.", "/loan-management/disbursements"),
        ], "stages": data["stages"], "trend": data["trend"], "notes": ["Loan Case and Daily disbursements are separate sources and are not added together.",
            *([f"{disbursed['missing']} disbursed cases need amount review; total and average are unavailable."] if disbursed["missing"] else [])]}
        response["sections"]["loans"]["cards"] = [card for card in response["sections"]["loans"]["cards"]
            if ("send_for_disbursement" if card["key"] == "loan_ready" else "rejected" if card["key"] == "loan_rejected" else "disbursed") in loan_statuses]
    if (only_sections is None or "invoices" in only_sections) and (not drilldown or drilldown.startswith("invoices_")) and await permitted("invoices", "invoices"):
        from app.features.invoices.service import InvoiceService

        service = InvoiceService(db, None)
        query = {**await service.scope(actor), "is_archived": {"$ne": True}}
        if filters.date_range != "all_time":
            from datetime import timedelta
            query["invoice_date"] = {"$gte": to_ist(filters.start).date().isoformat(), "$lte": to_ist(filters.end - timedelta(microseconds=1)).date().isoformat()}
        prefix = [{"$match": query}]
        if employee:
            # Never broaden InvoiceService.scope. Within that permitted population,
            # the global filter follows authoritative customer ownership; account-less
            # invoices retain the existing creator rule.
            person = await db.employees.find_one({"_id": ObjectId(employee)}, {"user_id": 1})
            personal_invoices = [{"customer_id": None, "created_by": person["user_id"]}] if person and person.get("user_id") else []
            canonical = await ApplicationRepository(db)._ownership_scope({"assigned_to": employee})
            prefix += [{"$match": {"$or": [{"$and": [{"customer_id": {"$ne": None}}, canonical]}, *personal_invoices]}}]
        # Product/source do not exist on invoices: omit rather than show unrelated totals.
        if filters.product_category or filters.source_id:
            response["sections"]["invoices"] = {"cards": [], "notes": ["Invoice totals are unavailable with product/source filters: invoice storage has no authoritative product/source relationship."]}
        else:
            data = await read("invoices", prefix, {
                "statuses": [{"$group": {"_id": "$status", "count": {"$sum": 1},
                    "amount": {"$sum": {"$convert": {"input": "$grand_total", "to": "decimal", "onError": None, "onNull": None}}},
                    "invalid": {"$sum": {"$cond": [{"$eq": [{"$convert": {"input": "$grand_total", "to": "decimal", "onError": None, "onNull": None}}, None]}, 1, 0]}}}}],
                "overdue": [{"$match": {"status": {"$in": ["issued", "partially_paid"]}, "due_date": {"$lt": to_ist(utc_now()).date().isoformat(), "$ne": ""}}}, {"$count": "value"}],
            })
            statuses = {row["_id"]: row for row in data["statuses"]}
            cards = [metric("invoices_total", "Total invoices", sum(row["count"] for row in data["statuses"]), "invoices", "Existing non-archived, non-deleted invoice scope, by invoice date.", "/invoices")]
            for status, label in (("draft", "Draft invoices"), ("issued", "Issued invoices"), ("partially_paid", "Partially paid invoices"), ("paid", "Paid invoices"), ("cancelled", "Cancelled invoices")):
                cards.append(metric("invoices_" + status, label, statuses.get(status, {}).get("count", 0), "invoices", "Stored invoice status, by invoice date; not payment-date cash flow.", "/invoices"))
            cards.append(metric("invoices_overdue", "Overdue invoices", count(data["overdue"]), "invoices", "Issued/partially-paid invoices whose due date is before today in IST, within the invoice-date cohort.", "/invoices"))
            def invoice_amount(states):
                rows = [row for row in data["statuses"] if row["_id"] in states]
                if any(row["invalid"] for row in rows):
                    return None
                value = sum((row["amount"].to_decimal() if hasattr(row["amount"], "to_decimal") else Decimal(str(row["amount"])) for row in rows), Decimal(0))
                return format(value, "f") if value.is_finite() else None

            cards += [
                metric("invoices_value", "Issued invoice value", invoice_amount({"issued", "partially_paid", "paid"}), "INR", "Face value of non-cancelled issued/partially-paid/paid invoices in the invoice-date cohort. Not cash receipts.", "/invoices"),
                metric("invoices_paid_value", "Paid-status invoice value", invoice_amount({"paid"}), "INR", "Full face value of invoices marked paid, by invoice date. Payment date is not stored; this is not selected-period cash receipts.", "/invoices"),
                metric("invoices_outstanding", "Invoice outstanding", None if statuses.get("partially_paid", {}).get("count") else invoice_amount({"issued"}), "INR", "Current balance of issued invoices in the invoice-date cohort. Unavailable if any invoice is partially paid because no partial-payment amount is stored.", "/invoices"),
            ]
            response["sections"]["invoices"] = {"cards": cards, "statuses": [{"_id": row["_id"], "count": row["count"]} for row in data["statuses"]],
                "notes": ["Invoice payment storage contains no partial payment amounts or payment ledger. Exact received/outstanding cash amounts are unavailable; invoice status must not be treated as payment-period receipts."]}
    insurance_statuses = await permitted_case_statuses(db, actor, "insurance_management", InsuranceStatus.ALL) if (only_sections is None or "insurance" in only_sections) and (not drilldown or drilldown == "policies_issued") and filters.product_category != "loan" else []
    if insurance_statuses:
        query = {"is_deleted": False, "case_type": "insurance", "current_status": {"$in": insurance_statuses}, **({"assigned_to": employee} if employee else {})}
        data = await read("application_workflows", [{"$match": query}, *case_source_stages(filters.source_id)], {
            "stages": [{"$match": period(filters, "created_at")}, {"$group": {"_id": "$current_status", "count": {"$sum": 1}}}],
            "issued": [{"$match": {"current_status": "policy_issued", **period(filters, "insurance_details.policy_issued_at")}}, {"$count": "value"}],
        })
        response["sections"]["insurance"] = {"cards": [metric("policies_issued", "Policies issued", count(data["issued"]), "insurance cases", "Current policy-issued cases, by recorded policy issue date.", "/insurance-management/policy-issued")], "stages": data["stages"]}
        if "policy_issued" not in insurance_statuses:
            response["sections"]["insurance"]["cards"] = []
    if (only_sections is None or "partners" in only_sections) and actor.role == OWNER and (not drilldown or drilldown.startswith("partners_") or drilldown.startswith("partner_") and not drilldown.startswith("partner_confirmed_")):
        from app.features.referral_partner_management.reporting import referral_pipeline

        app_scope = await ApplicationRepository(db)._ownership_scope({"is_deleted": False, "partner_attribution.partner_id": {"$type": "string"}, **({"assigned_to": employee} if employee else {}), **({"product_category": filters.product_category} if filters.product_category else {}), **period(filters, "created_at")})
        data = await read("applications", [*referral_pipeline(app_scope), *application_source_stages(filters.source_id)], {
            "total": [{"$count": "value"}],
            "states": [{"$group": {"_id": "$partner_attribution.state", "count": {"$sum": 1}}}],
            "case_states": [{"$group": {"_id": {"referral": "$partner_attribution.state", "case": "$case.current_status"}, "count": {"$sum": 1}}}],
        })
        cards = [metric("partner_referrals", "Partner referral applications", count(data["total"]), "applications", "Canonical partner-attributed applications, by application creation date and current customer assignment. Historical referral leads are not added to avoid duplicate counts.", "/referral-partners/reports")]
        counts = dict.fromkeys(("draft", "submitted", "ready", "rejected", "intake", "review"), 0)
        for row in data["case_states"]:
            state, case, n = row["_id"].get("referral"), row["_id"].get("case"), row["count"]
            counts["draft" if state == "draft" else "submitted"] += n
            if case == "send_for_disbursement":
                counts["ready"] += n
            elif case == "rejected":
                counts["rejected"] += n
            elif case == "disbursed":
                pass  # actual confirmed disbursements are reported from events
            elif state == "submitted_to_afs" and case in {None, "new_customer", "documents_pending"}:
                counts["intake"] += n
            elif state != "draft":
                counts["review"] += n
        for key, label in (("draft", "Draft referrals"), ("submitted", "Submitted referrals"), ("intake", "Referral Document Collection"), ("review", "Referrals under review"), ("ready", "Referrals ready for disbursement"), ("rejected", "Rejected referrals")):
            cards.append(metric("partner_" + key, label, counts[key], "applications", "Existing Partner referral-state/case-state classification within the application-creation cohort. Not a count of approval or submission events during the period.", "/referral-partners/reports"))
        if not employee and not filters.product_category and not filters.source_id:
            profiles = await read("referral_partners", [{"$match": {"is_deleted": False, **period(filters, "created_at")}}], {"total": [{"$count": "value"}], "accounts": [{"$group": {"_id": "$approval_status", "count": {"$sum": 1}}}], "kyc": [{"$group": {"_id": {"$ifNull": ["$kyc_status", "pending"]}, "count": {"$sum": 1}}}]})
            cards.append(metric("partners_registered", "Partners registered", count(profiles["total"]), "partners", "Partner registration date. KYC state is current; this is not a count of KYC approvals during the period.", "/referral-partners"))
            accounts = {row["_id"]: row["count"] for row in profiles["accounts"]}
            kyc = {row["_id"]: row["count"] for row in profiles["kyc"]}
            for key, label, value in (("active", "Active partners", accounts.get("active", 0)), ("pending", "Partners pending approval", accounts.get("pending_approval", 0)), ("kyc_pending", "KYC pending", kyc.get("pending", 0)), ("kyc_approved", "KYC approved", kyc.get("approved", 0))):
                cards.append(metric("partners_" + key, label, value, "partners", "Current Partner/KYC status within the registration-date cohort; not approval-event counts.", "/referral-partners/kyc-review" if key.startswith("kyc_") else "/referral-partners"))
        else:
            profiles = {"kyc": []}
        response["sections"]["partners"] = {"cards": cards, "statuses": data["states"], "notes": ["Partner profiles are not employee-owned; network registration counts are shown only for All Employees without a product filter.", "Commission and payout period totals are unavailable in this overview. Use the existing Owner financial reports for balances and payment history."], "kyc": profiles["kyc"]}
    if (only_sections is None or "employee_approvals" in only_sections) and actor.role == OWNER and (not drilldown or drilldown == "employee_pending") and not (filters.product_category or filters.source_id):
        pending = {"is_deleted": False, "onboarding.status": "pending_verification", **period(filters, "onboarding.submitted_at"), **({"_id": ObjectId(employee)} if employee else {})}
        profiles = await read("employees", [{"$match": pending}], {"pending": [{"$count": "value"}]})
        response["sections"]["employee_approvals"] = {"cards": [metric("employee_pending", "Employee profiles awaiting verification", count(profiles["pending"]), "employees", "Existing pending_verification onboarding state, by profile submitted_at. Owner only; this report does not change access or approval rules.", None)]}
    if (only_sections is None or "commission" in only_sections) and actor.role == OWNER and include_finance and (not drilldown or drilldown.startswith(("commission_", "partner_confirmed_"))):
        from pymongo.errors import OperationFailure

        from app.features.dashboard.partner_finance import finance_overview

        try:
            response["sections"]["commission"] = await finance_overview(db, filters, employee, selection, partner)
        except (ValidationError, OperationFailure):
            response["sections"]["commission"] = {"cards": [], "available": False, "notes": ["Commission reporting is unavailable. Stored financial evidence or report execution requires review; no approximate balance is shown. Existing Owner financial reports remain available."]}
        if "partners" in response["sections"]:
            response["sections"]["partners"]["notes"] = [note for note in response["sections"]["partners"]["notes"] if not note.startswith("Commission and payout period")]
    if drilldown:
        response["drilldown"] = selection.finish([card for section in response["sections"].values() for card in section["cards"]])
    return response
