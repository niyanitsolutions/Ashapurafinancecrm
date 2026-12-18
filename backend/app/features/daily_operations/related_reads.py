"""Related references for one bounded Customer page, without per-row queries."""

from app.features.customer.ownership_reads import OwnershipReadBatch
from app.shared.bounded_reads import batches


async def attach_related(db, items, employee_id=None):
    targets = {(row["assignment_subject_kind"], row["assignment_subject_id"]): row for row in items if row.get("assignment_subject_id") and not row.get("identity_warning")}
    if not targets:
        return
    ownership = await OwnershipReadBatch(db).load([{"customer_id": sid} if kind == "customer" else {"user_id": sid} for kind, sid in targets])
    cids = [sid for kind, sid in targets if kind == "customer"]
    uids = [sid for kind, sid in targets if kind == "registered_user"] + [row["user_id"] for row in ownership.customers.values()]
    query = {"is_deleted": False, "$or": [{"customer_id": {"$in": cids}}, {"customer_id": None, "user_id": {"$in": uids}}]}
    for row in targets.values():
        row["related_applications"] = []
    projection = {"application_code": 1, "product_id": 1, "status": 1, "customer_id": 1, "user_id": 1, "assigned_to": 1, "assignment_origin": 1, "active_work_transfer_id": 1, "created_at": 1}
    async for rows in batches(db.applications, query, projection):
        for app in rows:
            effective = ownership.project(app)
            target = targets.get((effective.get("assignment_subject_kind"), effective.get("assignment_subject_id")))
            if target is not None and (employee_id is None or effective.get("assigned_to") == employee_id):
                target["related_applications"].append({"id": str(app["_id"]), "code": app["application_code"], "product_id": app["product_id"], "status": app["status"], "_created": app.get("created_at")})
    for row in targets.values():
        row["related_applications"].sort(key=lambda app: (str(app.get("_created") or ""), app["id"]))
        for app in row["related_applications"]:
            app.pop("_created")
