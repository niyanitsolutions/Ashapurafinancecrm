"""Read-only portal views of canonical case and Daily Follow-up state."""

from app.features.daily_operations.follow_status import effective_status
from app.utils.datetime import utc_now


async def application_requirements(db, application, schema):
    from app.features.customer.models import RequiredDocumentDefinition

    case = await db.application_workflows.find_one(
        {"application_id": application.require_id(), "is_deleted": False},
        {"pending_document_type_ids": 1},
    )
    requested = set((case or {}).get("pending_document_type_ids", []))
    requirements = [
        item.model_copy(update={"required": True})
        if item.document_type_id in requested and not item.hidden
        else item
        for item in schema.required_documents
    ]
    known = {item.document_type_id for item in requirements}
    requirements.extend(
        RequiredDocumentDefinition(
            document_type_id=type_id, section="Requested documents", required=True
        )
        for type_id in sorted(requested - known)
    )
    return schema.model_copy(update={"required_documents": requirements})


DAILY_STATUSES = {
    "FOLLOW UP": ("follow_up", "Follow-up"),
    "FOLLOW UP PENDING": ("follow_up_pending", "Follow-up Pending"),
    "NEXT FOLLOW UP": ("next_follow_up", "Next Follow-up"),
    "DISBURSE": ("disbursed", "Disbursed"),
    "REJECTED": ("rejected", "Rejected"),
    "REJECTED WITH REASON": ("rejected", "Rejected"),
    "CASE ON HOLD WITH REASON": ("on_hold", "On Hold"),
    "Re-Eligible": ("re_eligible", "Re-Eligible"),
}


def daily_status(row, *, at=None):
    status = effective_status(row["status"], row.get("due_date"), at or utc_now())
    if status in DAILY_STATUSES:
        return DAILY_STATUSES[status]
    if str(status).startswith("custom:"):
        # This is an actual saved custom Follow-up option, not a loan-stage
        # inference from its human-readable name.
        return "follow_up", row.get("status_label") or "Follow-up"
    return "under_review", "Under Review"


async def application_state(db, application, *, customer=True):
    aid = application.require_id()
    case = await db.application_workflows.find_one({"application_id": aid, "is_deleted": False})
    daily = await db.daily_follow_ups.find_one(
        {"application_id": aid, "working_key": f"application:{aid}", "is_deleted": False}
    )
    raw_status = (case or {}).get("current_status")
    use_daily = bool(
        daily
        and raw_status not in {"disbursed", "rejected", "policy_issued"}
        and (
            not (case or {}).get("moved_to_loan_management_at")
            or daily["status"] in {"DISBURSE", "REJECTED", "REJECTED WITH REASON"}
        )
    )
    definitions = (
        await db.workflow_definitions.find(
            {
                "case_type": (case or {}).get("case_type", application.product_category),
                "is_deleted": False,
            }
        )
        .sort("sequence", 1)
        .to_list(None)
        if case
        else []
    )
    definition = next((item for item in definitions if item["status"] == raw_status), None)
    status = raw_status or application.status
    label = (definition or {}).get("label") or status.replace("_", " ").title()
    if use_daily:
        status, label = daily_status(daily)
    elif raw_status == "send_for_disbursement":
        status = "approved"
    elif raw_status == "new_customer" and not (case or {}).get("moved_to_loan_management_at"):
        status, label = "document_collection", "Document Collection"
    if application.status == "draft" and not use_daily:
        status, label = "draft", "Draft"
    stages = [
        item["status"]
        for item in definitions
        if item["status"] not in {"rejected", "cancelled", "on_hold"}
    ]
    progress = (
        round(100 * (stages.index(raw_status) + 1) / len(stages)) if raw_status in stages else 0
    )
    if status in {"disbursed", "policy_issued"}:
        progress = 100
    details = (case or {}).get("loan_details") or {}
    financial = daily if use_daily else details
    financial = financial or {}
    approved = financial.get("approved_amount") if use_daily else details.get("offered_amount")
    disbursed = financial.get("disbursed_amount")
    result = {
        "processing_status": status,
        "processing_status_label": "Approved" if status == "approved" else label,
        "current_stage_label": label,
        "disbursed_at": financial.get("disbursed_at"),
    }
    if application.status != "draft":
        result["progress_percent"] = progress
    from app.features.customer.financial_visibility import effective_visibility

    approved_visible, disbursed_visible = await effective_visibility(db, "customer", application.customer_id) if customer else (True, True)
    if approved_visible:
        result["approved_amount"] = approved
    if disbursed_visible:
        result["disbursed_amount"] = disbursed
    return result, daily if use_daily else None


def document_state(requirement, documents):
    """Presentation only: don't change submission/verification gates."""
    current = [doc for doc in documents if doc.document_type_id == requirement.document_type_id]
    accepted = [
        doc
        for doc in current
        if doc.document_status == "uploaded" and doc.verification_status != "rejected"
    ]
    if requirement.front_back_upload:
        uploaded = {"front", "back"}.issubset({doc.side for doc in accepted})
    else:
        uploaded = bool(accepted)
    verification = (
        "rejected"
        if any(doc.verification_status == "rejected" for doc in current)
        else "verified"
        if current and all(doc.verification_status == "verified" for doc in current)
        else "pending"
        if current
        else None
    )
    if not uploaded and verification == "verified":
        verification = "pending"
    return uploaded, verification
