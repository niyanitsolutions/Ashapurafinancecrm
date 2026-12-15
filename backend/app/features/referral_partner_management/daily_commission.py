"""Bridge a saved canonical Daily Follow-up disbursement to the existing ledger.

No loan workflow transition is performed. The receipt identifies the actual
Daily Follow-up record and version that confirmed the disbursement.
"""

from bson import ObjectId

from app.core.exceptions import ConflictError, ValidationError
from app.features.customer.models import Application
from app.features.referral_partner_management.finance import PartnerFinance, minor
from app.features.referral_partner_management.session_db import PartnerSessionDB
from app.features.workflow_engine.models import ApplicationWorkflow


async def post(db, row, actor, *, dry_run=False):
    if not isinstance(db, PartnerSessionDB):
        raise TypeError("Daily commission requires the Daily Follow-up transaction.")
    aid = row.get("application_id")
    if (
        row.get("status") != "DISBURSE"
        or not ObjectId.is_valid(aid)
        or row.get("working_key") != f"application:{aid}"
    ):
        return
    application = await db.applications.find_one(
        {
            "_id": ObjectId(aid),
            "is_deleted": False,
            "status": "submitted",
            "product_category": "loan",
        }
    )
    case = await db.application_workflows.find_one(
        {"application_id": aid, "is_deleted": False, "case_type": "loan"}
    )
    if not application or not case:
        return "missing_application_or_case"
    finance = PartnerFinance(db)
    attribution = await finance.referral_attribution(application)
    if not attribution or (
        not attribution.get("released_at") and attribution.get("origin") != "legacy_lead"
    ):
        return (
            "unverified_attribution_requires_review"
            if application.get("partner_attribution")
            else "direct_not_eligible"
        )
    try:
        amount = minor(row.get("disbursed_amount"))
        approved = minor(row.get("approved_amount"))
    except ValidationError:
        return "invalid_disbursement_evidence"
    if (
        amount <= 0
        or approved < amount
        or not row.get("disbursed_at")
        or not row.get("approved_bank_name")
    ):
        return
    event_id = "daily:" + str(row["_id"])
    existing = (case.get("loan_details") or {}).get("partner_disbursements", [])
    event = next((item for item in existing if item["event_id"] == event_id), None)
    app_model, case_model = (
        Application.model_validate(application),
        ApplicationWorkflow.model_validate(case),
    )
    if event:
        if event["amount_minor"] != amount or event.get("approved_amount_minor") != approved:
            if not dry_run:
                await finance.commission_exception(
                    case_model,
                    app_model,
                    event,
                    actor,
                    "daily_disbursement_correction_requires_review",
                    attribution["partner_id"],
                )
            return "daily_disbursement_correction_requires_review"
        if await db.commission_entries.find_one({"case_id": str(case["_id"]), "is_deleted": False}):
            return "existing_financial_history_preserved"
    elif existing or await db.commission_entries.find_one(
        {"case_id": str(case["_id"]), "is_deleted": False}
    ):
        # Never add a second earning for the same business disbursement reported
        # through Loan Management or an older financial ledger.
        return "existing_financial_history_preserved"
    else:
        history = next(
            (
                item
                for item in row.get("history", [])
                if item.get("after", {}).get("status") == "DISBURSE"
            ),
            None,
        )
        if not history or not history.get("at"):
            return "missing_confirmed_history"
        if (
            history["after"].get("disbursed_amount") is None
            or history["after"].get("approved_amount") is None
        ):
            return "missing_confirmed_history"
        if (
            minor(history["after"]["disbursed_amount"]) != amount
            or minor(history["after"]["approved_amount"]) != approved
        ):
            return "historical_amount_correction_requires_review"
        event = {
            "event_id": event_id,
            "source": "daily_follow_up",
            "daily_follow_up_id": str(row["_id"]),
            "daily_follow_up_version": row["version"],
            "amount_minor": amount,
            "approved_amount_minor": approved,
            "partner_id": attribution["partner_id"],
            "referral_id": attribution["referral_id"],
            "confirmed_at": history["at"],
        }
        if dry_run:
            rule = await finance.matching_rule(
                attribution["partner_id"], application["product_id"], event["confirmed_at"]
            )
            return "eligible" if rule else "missing_or_conflicting_rule"
        changed = await db.application_workflows.update_one(
            {"_id": case["_id"], "version": case["version"]},
            {"$push": {"loan_details.partner_disbursements": event}, "$inc": {"version": 1}},
        )
        if changed.modified_count != 1:
            raise ConflictError("Financial evidence changed. Reload before saving again.")
        case = await db.application_workflows.find_one({"_id": case["_id"]})
        case_model = ApplicationWorkflow.model_validate(case)
    if dry_run:
        if await db.commission_entries.find_one({"case_id": str(case["_id"]), "is_deleted": False}):
            return "existing_financial_history_preserved"
        rule = await finance.matching_rule(
            attribution["partner_id"], application["product_id"], event["confirmed_at"]
        )
        return "eligible" if rule else "missing_or_conflicting_rule"
    await finance.post_disbursement(case_model, app_model, event, actor)
    return (
        "posted"
        if await db.commission_entries.find_one(
            {"case_id": str(case["_id"]), "postings.event_id": event_id}
        )
        else "requires_owner_review"
    )


async def confirmed(db, application_id, event):
    if event.get("source") != "daily_follow_up" or not ObjectId.is_valid(
        event.get("daily_follow_up_id")
    ):
        return False
    row = await db.daily_follow_ups.find_one(
        {
            "_id": ObjectId(event["daily_follow_up_id"]),
            "application_id": application_id,
            "working_key": f"application:{application_id}",
            "status": "DISBURSE",
            "is_deleted": False,
        }
    )
    return bool(
        row
        and row.get("disbursed_at")
        and row.get("approved_bank_name")
        and minor(row.get("disbursed_amount")) == event["amount_minor"]
        and minor(row.get("approved_amount")) == event.get("approved_amount_minor")
    )
