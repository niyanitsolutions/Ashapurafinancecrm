"""Disbursement and eligibility live on the canonical linked working record."""

from calendar import monthrange
from datetime import date, datetime
from typing import Any

from app.core.exceptions import ValidationError
from app.utils.datetime import ist_date_to_utc_midnight, to_ist

FIELDS = {
    "approved_bank_name",
    "approved_amount",
    "disbursed_amount",
    "disbursed_at",
    "topup_enabled",
    "topup_period",
    "topup_eligibility_date",
    "topup_remarks",
}


def day(value: Any) -> date | None:
    if isinstance(value, datetime):
        return to_ist(value).date()
    return value if isinstance(value, date) else None


def add_months(start: date, months: int) -> date:
    index = start.year * 12 + start.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(start.day, monthrange(year, month + 1)[1]))


def prepare(payload: Any, data: dict[str, Any], old: dict[str, Any] | None) -> None:
    previous = old or {}
    for key in FIELDS - payload.model_fields_set:
        data[key] = previous.get(key, data.get(key))
    supplied = {
        key
        for key in FIELDS & payload.model_fields_set
        if data.get(key) != previous.get(key, type(payload).model_fields[key].default)
    }
    # Old clients and historical DISBURSE rows remain readable/editable; incomplete
    # historical rows never enter the disbursement lists or totals.
    if data["status"] != "DISBURSE":
        if supplied and any(data.get(k) != previous.get(k) for k in supplied):
            raise ValidationError("Disbursement settings require DISBURSE status.")
        return
    if (
        not previous.get("application_id")
        or previous.get("working_key") != f"application:{previous.get('application_id')}"
    ):
        raise ValidationError(
            "Open the original application Daily Follow-up to save a disbursement."
        )
    if not {"topup_enabled", "topup_period"}.issubset(payload.model_fields_set):
        raise ValidationError("Choose Top-up Eligibility explicitly for DISBURSE.")
    approved, paid = data.get("approved_amount"), data.get("disbursed_amount")
    if (
        not data.get("approved_bank_name")
        or not approved
        or not paid
        or not data.get("disbursed_at")
    ):
        raise ValidationError(
            "Approved bank, positive approved/disbursed amounts and disbursement date are required."
        )
    if paid > approved:
        raise ValidationError("Disbursed Amount cannot exceed Approved Amount.")
    bank_names = {bank["name"] for bank in data.get("banks", [])}
    if data["approved_bank_name"] not in bank_names:
        raise ValidationError("Choose the approved bank from the selected Bank / NBFC options.")
    start = day(data["disbursed_at"])
    if not start:
        raise ValidationError("A valid disbursement date is required.")
    enabled, period = data.get("topup_enabled"), data.get("topup_period")
    if not enabled or period == "no":
        data["topup_eligibility_date"] = None
        return
    changed = any(
        data.get(k) != previous.get(k) for k in ("topup_enabled", "topup_period", "disbursed_at")
    )
    if period in {"3", "4", "6", "12"}:
        if changed or not previous.get("topup_eligibility_date"):
            data["topup_eligibility_date"] = ist_date_to_utc_midnight(
                add_months(start, int(period))
            )
        else:
            data["topup_eligibility_date"] = previous["topup_eligibility_date"]
    elif period != "custom":
        raise ValidationError("Choose a top-up eligibility period.")
    eligibility = day(data.get("topup_eligibility_date"))
    if not eligibility or eligibility < start:
        raise ValidationError("Next eligibility date cannot be before the disbursement date.")


def workflow_filter(workflow: str, now: datetime) -> dict[str, Any]:
    query: dict[str, Any] = {
        "status": "DISBURSE",
        "approved_bank_name": {"$type": "string", "$ne": ""},
        "approved_amount": {"$gt": 0},
        "disbursed_amount": {"$gt": 0},
        "disbursed_at": {"$type": "date"},
        "$expr": {"$lte": ["$disbursed_amount", "$approved_amount"]},
        "$or": [{"application_id": {"$type": "string"}}, {"case_id": {"$type": "string"}}],
    }
    if workflow in {"topup", "topup_upcoming"}:
        query.update(
            topup_enabled=True,
            topup_period={"$in": ["3", "4", "6", "12", "custom"]},
            topup_eligibility_date={
                "$type": "date",
                ("$gt" if workflow == "topup_upcoming" else "$lte"): ist_date_to_utc_midnight(
                    to_ist(now).date()
                ),
            },
        )
    return query
