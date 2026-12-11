"""Exact-reference ownership synchronization; never infer identity from contact data."""

from bson import ObjectId

from app.core.exceptions import ConflictError


async def document(db, collection, rid):
    if not ObjectId.is_valid(rid):
        return None
    return await db[collection].find_one({"_id": ObjectId(rid), "is_deleted": False})


async def authority(db, daily):
    """Return the existing linked ownership source or a specific review reason."""
    if (
        daily.get("identity_state") == "manual_review"
        or daily.get("identity_review_state") == "pending"
    ):
        return None, "identity_review_pending"
    key = daily.get("working_key") or ""
    for prefix, field in [
        ("application:", "application_id"),
        ("lead:", "lead_id"),
        ("case:", "case_id"),
    ]:
        if key.startswith(prefix) and key[len(prefix) :] != daily.get(field):
            return None, "conflicting_working_key"
    app = (
        await document(db, "applications", daily.get("application_id"))
        if daily.get("application_id")
        else None
    )
    lead = await document(db, "leads", daily.get("lead_id")) if daily.get("lead_id") else None
    case = (
        await document(db, "application_workflows", daily.get("case_id"))
        if daily.get("case_id")
        else None
    )
    for key, row in [("application_id", app), ("lead_id", lead), ("case_id", case)]:
        if daily.get(key) and not row:
            return None, "missing_reference"
    if app and lead and app.get("lead_id") != str(lead["_id"]):
        return None, "conflicting_application_lead"
    if case and app and case.get("application_id") != str(app["_id"]):
        return None, "conflicting_case_application"
    if case and lead and not app:
        linked = await document(db, "applications", case.get("application_id"))
        if not linked or linked.get("lead_id") != str(lead["_id"]):
            return None, "conflicting_case_lead"
    source = app or case or lead
    if not source:
        return None, "customer_only_manual_ownership" if daily.get(
            "customer_id"
        ) else "unlinked_manual_record"
    if daily.get("customer_id") and source.get("customer_id") != daily["customer_id"]:
        return None, "conflicting_customer_reference"
    if app and case and app.get("assigned_to") != case.get("assigned_to"):
        return None, "conflicting_case_owner"
    return ("applications" if app else "application_workflows" if case else "leads", source), None


async def sync_rows(db, rows, employee_id):
    employee = await document(db, "employees", employee_id)
    if not employee:
        raise ConflictError("Authoritative employee is unavailable; review ownership.")
    changed = []
    for row in rows:
        if (
            row.get("assigned_to") == employee_id
            and row.get("employee_name") == employee["display_name"]
        ):
            continue
        update = await db.daily_follow_ups.update_one(
            {
                "_id": row["_id"],
                "version": row.get("version", 1),
                "assigned_to": row.get("assigned_to"),
                "is_deleted": False,
            },
            {
                "$set": {"assigned_to": employee_id, "employee_name": employee["display_name"]},
                "$inc": {"version": 1},
            },
        )
        if update.modified_count != 1:
            raise ConflictError("Daily ownership changed concurrently; review again.")
        changed.append(
            {
                "id": str(row["_id"]),
                "old_employee_id": row.get("assigned_to"),
                "employee_id": employee_id,
            }
        )
    return changed


async def sync_source(db, collection, rid):
    """Called inside the existing automatic-allocation transaction, with no turn."""
    field = "application_id" if collection == "applications" else "lead_id"
    refs = [{field: rid}]
    if collection == "applications":
        async for case in db.application_workflows.find(
            {"application_id": rid, "is_deleted": False}, {"_id": 1}
        ):
            refs.append({"case_id": str(case["_id"])})
    rows = await db.daily_follow_ups.find({"$or": refs, "is_deleted": False}).to_list(None)
    groups = {}
    for row in rows:
        resolved, reason = await authority(db, row)
        if reason:
            raise ConflictError("Linked Daily ownership requires review: " + reason)
        source = resolved[1]
        if not source.get("assigned_to"):
            raise ConflictError("Linked Daily ownership source is unassigned.")
        groups.setdefault(source["assigned_to"], []).append(row)
    for employee, linked in groups.items():
        await sync_rows(db, linked, employee)
