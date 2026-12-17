"""Bounded, Owner-reviewed recovery; preview is read-only and the default."""

from collections import Counter

from bson import ObjectId
from pydantic import BaseModel, Field

from app.core.exceptions import ForbiddenError, NotFoundError, ValidationError
from app.features.customer.assisted_pin import initialize
from app.features.referral_partner_management.daily_commission import post
from app.features.referral_partner_management.kyc import audit
from app.features.referral_partner_management.session_db import PartnerSessionDB


class RecoveryRecord(BaseModel):
    id: str = Field(pattern=r"^[a-fA-F0-9]{24}$")
    version: int | None = Field(default=None, ge=0)


class RecoveryRequest(BaseModel):
    records: list[RecoveryRecord] = Field(min_length=1, max_length=100)
    apply: bool = False
    record_type: str = Field(default="daily_follow_up", pattern="^(daily_follow_up|application)$")


async def recover(db, actor, payload, *, pins=False):
    if actor.role != "owner":
        raise ForbiddenError("Owner access is required.")
    if payload.apply and any(record.version is None for record in payload.records):
        raise ValidationError("Apply requires each version returned by the dry-run preview.")
    results = []
    account_outcomes = {}
    eligible_accounts = {"employee": set(), "partner": set()}
    for record in payload.records:
        async with await db.client.start_session() as session, session.start_transaction():
            bound = PartnerSessionDB(db, session)
            collection = bound.applications if pins else bound.daily_follow_ups
            if not pins and payload.record_type == "application":
                collection = bound.applications
            row = await collection.find_one({"_id": ObjectId(record.id), "is_deleted": False})
            reason = "missing_record"
            if row and payload.apply and row.get("version", 0) != record.version:
                reason = "changed_since_preview"
            elif row and pins:
                cid, uid = row.get("customer_id"), row.get("user_id")
                customer = (
                    await bound.customers.find_one(
                        {"_id": ObjectId(cid), "user_id": uid, "is_deleted": False}
                    )
                    if ObjectId.is_valid(cid) and ObjectId.is_valid(uid)
                    else None
                )
                if customer:
                    try:
                        dob = customer.get("date_of_birth")
                        if not dob and not await bound.users.count_documents(
                            {"_id": ObjectId(uid), "pin_hash": {"$type": "string"}}
                        ):
                            from app.features.customer.field_validation import is_field_visible
                            from app.features.customer.service import CustomerService

                            schema = await CustomerService(bound, None).get_form_definition_by_id(
                                row["form_definition_id"]
                            )
                            for field in schema.fields:
                                if (
                                    field.key in {"date_of_birth", "dob"}
                                    and not field.hidden
                                    and is_field_visible(field, row.get("form_data", {}))
                                ):
                                    dob = row.get("form_data", {}).get(field.key)
                                    if dob:
                                        break
                        reason = await initialize(
                            bound, uid, cid, dob, actor, record.id, dry_run=not payload.apply
                        )
                    except ValidationError:
                        reason = "invalid_dob"
                    except NotFoundError:
                        reason = "missing_schema_requires_review"
                else:
                    reason = "missing_account_linkage"
            elif row and not pins and payload.record_type == "application":
                reason = await reconcile_application(bound, row, actor, dry_run=not payload.apply)
            elif row:
                reason = (
                    await post(bound, row, actor, dry_run=not payload.apply)
                    or "not_confirmed_disbursement"
                )
            if pins:
                account_key = (row or {}).get("user_id") or f"record:{record.id}"
                account_outcomes.setdefault(reason, set()).add(account_key)
                if reason in {"eligible", "initialized"}:
                    origin = (
                        "partner"
                        if (row.get("partner_attribution") or {}).get("origin") == "manual"
                        else "employee"
                    )
                    eligible_accounts[origin].add(account_key)
            if payload.apply:
                await audit(
                    bound,
                    session,
                    actor,
                    "assisted_pin_recovery_reviewed"
                    if pins
                    else "partner_commission_recovery_reviewed",
                    record_id=record.id,
                    outcome=reason,
                )
            results.append(
                {
                    "id": record.id,
                    "version": row.get("version", 0) if row else None,
                    "result": reason,
                }
            )
    # No DOB, credential, mobile or credential-derived values are returned.
    result = {
        "dry_run": not payload.apply,
        "total": len(results),
        "counts": dict(Counter(row["result"] for row in results)),
        "records": results,
    }
    if pins:
        result["account_summary"] = {
            "unique_account_references": len(set().union(*account_outcomes.values())),
            "eligible_employee_accounts": len(eligible_accounts["employee"]),
            "eligible_partner_accounts": len(eligible_accounts["partner"]),
            "initialized_accounts": len(account_outcomes.get("initialized", set())),
            "existing_pins_preserved": len(account_outcomes.get("existing_pin_preserved", set())),
            "missing_or_invalid_dob": len(
                account_outcomes.get("missing_dob", set())
                | account_outcomes.get("invalid_dob", set())
            ),
            "uncertain_origin": len(account_outcomes.get("uncertain_origin", set())),
            "missing_linkage": len(account_outcomes.get("missing_account_linkage", set())),
            "manual_review_records": sum(
                row["result"] not in {"eligible", "initialized", "existing_pin_preserved"}
                for row in results
            ),
        }
    return result


async def reconcile_application(db, row, actor, *, dry_run):
    """Use stored confirmed events, never fabricate historical disbursements."""
    from app.features.customer.models import Application
    from app.features.referral_partner_management.finance import PartnerFinance
    from app.features.workflow_engine.models import ApplicationWorkflow

    aid = str(row["_id"])
    case = await db.application_workflows.find_one({"application_id": aid, "is_deleted": False, "case_type": "loan"})
    if not case:
        return "missing_application_or_case"
    if row.get("status") != "submitted" or case.get("current_status") in {"rejected", "cancelled"}:
        return "not_confirmed_disbursement"
    existing = await db.commission_entries.find_one({"case_id": str(case["_id"]), "is_deleted": False})
    if existing:
        # A legacy/adjusted/paid ledger is authoritative history, never replaced.
        return "existing_financial_history_preserved" if await PartnerFinance(db).ledger_application(existing) else "existing_financial_history_requires_review"
    daily = await db.daily_follow_ups.find_one({"application_id": aid, "working_key": f"application:{aid}", "status": "DISBURSE", "is_deleted": False})
    if daily:
        return await post(db, daily, actor, dry_run=dry_run) or "not_confirmed_disbursement"
    if case.get("current_status") != "disbursed" or row.get("status") != "submitted":
        return "not_confirmed_disbursement"
    finance = PartnerFinance(db)
    attribution = await finance.referral_attribution(row)
    if not attribution:
        return "unverified_attribution_requires_review" if row.get("partner_attribution") else "direct_not_eligible"
    events = (case.get("loan_details") or {}).get("partner_disbursements", [])
    if not events:
        return "missing_confirmed_history"
    for event in events:
        if event.get("partner_id") != attribution["partner_id"] or event.get("referral_id") != attribution["referral_id"] or not event.get("confirmed_at") or event.get("amount_minor", 0) <= 0:
            return "invalid_disbursement_evidence"
        if not await finance.matching_rule(attribution["partner_id"], row["product_id"], event["confirmed_at"]):
            return "missing_or_conflicting_rule"
    if dry_run:
        return "eligible"
    # Touch the same canonical Case version used by disbursement to serialize
    # concurrent recovery/disbursement; transaction conflicts roll back all writes.
    changed = await db.application_workflows.update_one({"_id": case["_id"], "version": case["version"]}, {"$inc": {"version": 1}})
    if changed.modified_count != 1:
        return "changed_since_preview"
    for event in events:
        await finance.post_disbursement(ApplicationWorkflow.model_validate(case), Application.model_validate(row), event, actor)
    return "posted" if await db.commission_entries.find_one({"case_id": str(case["_id"]), "is_deleted": False}) else "requires_owner_review"
