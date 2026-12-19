"""Bounded drill-downs over the same already-authorized reporting pipelines."""

from dataclasses import dataclass, field

from app.core.exceptions import ValidationError


@dataclass
class ReportSelection:
    key: str | None = None
    page: int = 1
    stage: str | None = None
    result: dict = field(default_factory=dict)

    def branch(self, collection, branches, *, daily_workflow=None):
        key = self.key
        if not key:
            return None
        extra = {}
        branch = None
        if collection == "leads" and key.startswith("leads_"):
            branch = "fresh" if key == "leads_fresh" else "assigned_total" if key == "leads_assigned_total" else "total"
            if key in {"leads_assigned", "leads_rejected"}:
                extra = {"stage": key.removeprefix("leads_")}
            elif key == "leads_total" and self.stage:
                extra = {"stage": self.stage}
        elif collection == "applications":
            if key == "document_collection" and set(branches) == {"total"}:
                branch = "total"
            elif key.startswith("applications_"):
                branch = key.removeprefix("applications_")
            elif key.startswith("partner_") and "states" in branches:
                branch = "total"
                if key == "partner_draft":
                    extra = {"partner_attribution.state": "draft"}
                elif key == "partner_submitted":
                    extra = {"partner_attribution.state": {"$ne": "draft"}}
                elif key == "partner_ready":
                    extra = {"case.current_status": "send_for_disbursement"}
                elif key == "partner_rejected":
                    extra = {"case.current_status": "rejected"}
                elif key == "partner_intake":
                    extra = {"partner_attribution.state": "submitted_to_afs", "case.current_status": {"$in": [None, "new_customer", "documents_pending"]}}
                elif key == "partner_review":
                    extra = {"partner_attribution.state": {"$ne": "draft"}, "case.current_status": {"$nin": ["disbursed", "send_for_disbursement", "rejected"]}, "$nor": [{"partner_attribution.state": "submitted_to_afs", "case.current_status": {"$in": [None, "new_customer", "documents_pending"]}}]}
        elif collection == "application_workflows":
            if key.startswith("loan_") and "disbursements" in branches:
                branch = "disbursements" if key in {"loan_disbursed", "loan_amount", "loan_average"} else "stages"
                if key in {"loan_ready", "loan_rejected"}:
                    extra = {"current_status": "send_for_disbursement" if key == "loan_ready" else "rejected"}
            elif key == "policies_issued" and "issued" in branches:
                branch = "issued"
        elif collection == "invoices" and key.startswith("invoices_"):
            suffix = key.removeprefix("invoices_")
            branch = "overdue" if suffix == "overdue" else "statuses"
            if suffix in {"draft", "issued", "partially_paid", "paid", "cancelled"}:
                extra = {"status": suffix}
            elif suffix == "value":
                extra = {"status": {"$in": ["issued", "partially_paid", "paid"]}}
            elif suffix == "paid_value":
                extra = {"status": "paid"}
            elif suffix == "outstanding":
                extra = {"status": {"$in": ["issued", "partially_paid"]}}
        elif collection == "referral_partners" and key.startswith("partners_"):
            branch = "total"
            if key == "partners_active":
                extra = {"approval_status": "active"}
            elif key == "partners_pending":
                extra = {"approval_status": "pending_approval"}
            elif key == "partners_kyc_pending":
                extra = {"$or": [{"kyc_status": "pending"}, {"kyc_status": None}]}
            elif key == "partners_kyc_approved":
                extra = {"kyc_status": "approved"}
        elif collection == "employees" and key == "employee_pending":
            branch = "pending"
        elif collection == "daily_follow_ups" and daily_workflow:
            suffix = key.removeprefix("daily_")
            expected = {"total": "normal", "pending": "normal", "next": "normal", "overdue": "normal", "due_today": "normal", "upcoming": "normal", "amount": "disburse"}.get(suffix, suffix)
            if expected == daily_workflow:
                branch = suffix if suffix in {"overdue", "due_today", "upcoming"} else "total"
                if suffix in {"pending", "next"}:
                    extra = {"status": "FOLLOW UP PENDING" if suffix == "pending" else "NEXT FOLLOW UP"}
        if branch not in branches:
            return None
        records = list(branches[branch])
        # Count/group result stages are report reducers. Drill-downs retain the
        # underlying rows. Customer grouping in a count branch remains intact.
        if records and ("$count" in records[-1] or "$group" in records[-1] and branch in {"statuses", "stages", "disbursements"}):
            records = records[:-1]
        return [*records, *([{"$match": extra}] if extra else [])]

    def extend(self, collection, branches, *, daily_workflow=None):
        records = self.branch(collection, branches, daily_workflow=daily_workflow)
        if records is None:
            return branches
        return {**branches,
            "selected_items": [*records, {"$sort": {"_id": 1}}, {"$skip": (self.page - 1) * 20}, {"$limit": 20},
                {"$project": {"_id": 0, "id": {"$toString": "$_id"},
                    "reference": {"$ifNull": ["$lead_code", {"$ifNull": ["$application_code", {"$ifNull": ["$invoice_number", {"$ifNull": ["$customer_code", {"$ifNull": ["$employee_code", {"$ifNull": ["$partner_code", "Record reference unavailable"]}]}]}]}]}]},
                    "name": {"$ifNull": ["$full_name", {"$ifNull": ["$customer_name", {"$ifNull": ["$customer.name", {"$ifNull": ["$display_name", "$name"]}]}]}]},
                    "status": {"$ifNull": ["$current_status", "$status"]}}}],
            "selected_total": [*records, {"$count": "value"}],
        }

    def capture(self, collection, data):
        if "selected_items" not in data:
            return
        routes = {"leads": "/leads/", "applications": "/applications/", "application_workflows": "/loan-management/cases/", "invoices": "/invoices/"}
        if self.key == "policies_issued":
            routes["application_workflows"] = "/insurance-cases/"
        self.result = {"items": [{**row, "route": routes[collection] + row["id"] if collection in routes and self.key != "document_collection" else "/daily-operations/follow-ups?record=" + row["id"] if collection == "daily_follow_ups" else "/employees/" + row["id"] + "/onboarding" if collection == "employees" else None} for row in data["selected_items"]],
            "total": data["selected_total"][0]["value"] if data["selected_total"] else 0,
            "page": self.page, "page_size": 20}

    def finish(self, cards):
        if not self.key:
            return None
        if self.key not in {card["key"] for card in cards} or not self.result:
            raise ValidationError("This metric has no available authorized record drill-down.")
        return self.result
