"""Exact-reference source filters for dashboard read aggregations."""

from copy import deepcopy

from app.features.dashboard.ownership_projection import oid


def application_source_stages(source):
    if not source:
        return []
    return [{"$lookup": {"from": "leads", "let": {"id": oid("$lead_id")}, "pipeline": [{"$match": {"source_id": source, "$expr": {"$eq": ["$_id", "$$id"]}}}, {"$project": {"_id": 1}}], "as": "_dashboard_source"}}, {"$match": {"_dashboard_source.0": {"$exists": True}}}]


def case_source_stages(source):
    if not source:
        return []
    return [{"$lookup": {"from": "applications", "let": {"id": oid("$application_id")}, "pipeline": [{"$match": {"is_deleted": False, "$expr": {"$eq": ["$_id", "$$id"]}}}, *application_source_stages(source), {"$project": {"_id": 1}}], "as": "_dashboard_application"}}, {"$match": {"_dashboard_application.0": {"$exists": True}}}]


class TransferReportDB:
    def __init__(self, db, filters):
        self.db, self.filters = db, filters

    def __getitem__(self, name):
        return self if name == "employee_work_transfers" else self.db[name]

    def __getattr__(self, name):
        # Collection helpers used while constructing the existing transfer plan.
        if name in {"count_documents", "find_one", "find", "distinct"}:
            return getattr(self.db.employee_work_transfers, name)
        return self[name]

    def aggregate(self, plan):
        from app.features.dashboard.analytics import period

        pipeline = deepcopy(plan)
        if not pipeline or "$facet" not in pipeline[-1]:
            raise RuntimeError("Transfer report plan changed; dashboard requires review.")
        extra = period(self.filters, "created_at")
        if self.filters.product_category:
            extra["source.product_category"] = self.filters.product_category
        additions = []
        if self.filters.source_id:
            additions.append({"$lookup": {"from": "leads", "let": {"id": oid("$source.lead_id")}, "pipeline": [{"$match": {"$expr": {"$eq": ["$_id", "$$id"]}}}, {"$project": {"source_id": 1}}], "as": "_dashboard_transfer_lead"}})
            extra["$expr"] = {"$eq": [{"$cond": [{"$eq": ["$entity", "lead"]}, "$source.source_id", {"$first": "$_dashboard_transfer_lead.source_id"}]}, self.filters.source_id]}
        return self.db.employee_work_transfers.aggregate([*pipeline[:-1], *additions, {"$match": extra}, pipeline[-1]], maxTimeMS=15000)
