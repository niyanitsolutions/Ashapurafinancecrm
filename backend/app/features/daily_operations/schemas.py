import re
from datetime import date as CalendarDate
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.features.daily_operations.bank_options import BankChoice


def phone_number(value: str) -> str:
    if not value:
        return value
    from app.shared.customer_identity import normalize_mobile

    try:
        return normalize_mobile(value)
    except ValueError:
        pass
    normalized = re.sub(r"[\s()+-]", "", value)
    if not normalized.isdigit() or not 7 <= len(normalized) <= 15:
        raise ValueError("Enter a valid customer phone number.")
    return normalized


FollowStatus = str


class FollowUpInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    idempotency_key: str | None = Field(default=None, pattern=r"^[a-zA-Z0-9_-]{16,100}$")
    separate_activity_reason: str = Field(default="", max_length=1000)
    identity_review_reason: str = Field(default="", max_length=1000)
    review_customer_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    date: CalendarDate
    lead_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    case_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    customer_name: str = Field(default="", max_length=200)
    customer_number: str = Field(default="", max_length=30)
    loan_type: str = Field(default="", max_length=200)
    employee_name: str = Field(default="", max_length=200)
    assigned_to: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    bank: str = Field(default="", max_length=200)
    banks: list[BankChoice] | None = Field(default=None, min_length=1, max_length=30)
    status: FollowStatus = Field(default="FOLLOW UP PENDING", min_length=1, max_length=100)
    remarks: str = Field(default="", max_length=4000)
    remarks_date: CalendarDate
    next_action: str = Field(default="", max_length=1000)
    due_date: CalendarDate | None = None
    reeligible_date: CalendarDate | None = None
    reeligible_period: Literal["3", "6", "9", "12", "custom", "no"] | None = None
    rejection_reason: str = Field(default="", max_length=2000)
    approved_bank_name: str | None = Field(default=None, max_length=200)
    approved_amount: float | None = Field(default=None, gt=0, multiple_of=0.01, allow_inf_nan=False)
    disbursed_amount: float | None = Field(default=None, gt=0, multiple_of=0.01, allow_inf_nan=False)
    disbursed_at: CalendarDate | None = None
    topup_enabled: bool = False
    topup_period: Literal["3", "4", "6", "12", "no", "custom"] = "no"
    topup_eligibility_date: CalendarDate | None = None
    topup_remarks: str = Field(default="", max_length=2000)

    _phone = field_validator("customer_number")(phone_number)

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        from app.features.daily_operations.reeligible import is_reeligible

        if is_reeligible(self.status) and self.reeligible_period != "no" and not self.reeligible_date:
            raise ValueError("Re-Eligible Date is required for Re-Eligible status.")
        if self.reeligible_period == "no" and self.reeligible_date:
            raise ValueError("No Re-Eligible duration requires an empty date.")
        if is_reeligible(self.status) and not self.remarks:
            raise ValueError("Remarks are required for Re-Eligible status.")
        if self.due_date and self.due_date < self.date:
            raise ValueError("FOLLOW PENDING cannot be before DATE.")
        if self.status in {"FOLLOW UP PENDING", "NEXT FOLLOW UP"} and (
            not self.due_date or not self.next_action
        ):
            raise ValueError("Open follow-ups require FOLLOW PENDING and a next action.")
        if self.status in {"REJECTED", "REJECTED WITH REASON"} and not self.rejection_reason:
            raise ValueError("REJECTED WITH REASON requires a rejection reason.")
        if self.status in {"DISBURSE", "REJECTED", "REJECTED WITH REASON"} and self.due_date:
            raise ValueError("Resolved follow-ups cannot have a pending due date.")
        if (
            not self.lead_id
            and not self.case_id
            and (not self.customer_name or not self.customer_number)
        ):
            raise ValueError("Enter the customer name and number, or choose an existing customer.")
        return self


class FollowUpUpdate(FollowUpInput):
    version: int = Field(ge=1)


class IssueInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    date: CalendarDate
    inquiry: str = Field(min_length=1, max_length=4000)
    priority: Literal["low", "medium", "high", "urgent"] = "medium"
    assigned_to: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    employee_name: str = Field(default="", max_length=200)
    status: Literal["OPEN", "IN PROGRESS", "RESOLVED", "REOPENED"] = "OPEN"
    resolution_notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def validate_resolution(self) -> Self:
        if self.status == "RESOLVED" and not self.resolution_notes:
            raise ValueError("Resolution Notes are required to resolve an issue.")
        if self.status != "RESOLVED" and self.resolution_notes:
            raise ValueError(
                "Resolution Notes belong to a resolved issue; history retains prior notes."
            )
        return self


class IssueUpdate(IssueInput):
    version: int = Field(ge=1)


class ProgressActionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    case_id: str = Field(pattern=r"^[a-fA-F0-9]{24}$")
    date: CalendarDate
    next_action: str = Field(min_length=1, max_length=1000)
    due_date: CalendarDate


class ProgressInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    date: CalendarDate
    customer_name: str = Field(default="", max_length=200)
    customer_number: str = Field(default="", max_length=30)
    loan_type: str = Field(default="", max_length=200)
    bank: str = Field(default="", max_length=200)
    status: str = Field(default="Application login", min_length=1, max_length=200)
    next_action: str = Field(default="", max_length=1000)
    due_date: CalendarDate | None = None
    remarks: str = Field(default="", max_length=4000)
    employee_name: str = Field(default="", max_length=200)
    assigned_to: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    case_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    login_date: CalendarDate | None = None
    approved_amount: float | None = Field(default=None, ge=0, multiple_of=0.01, allow_inf_nan=False)
    disbursed_amount: float | None = Field(
        default=None, ge=0, multiple_of=0.01, allow_inf_nan=False
    )
    disbursed_at: CalendarDate | None = None
    _phone = field_validator("customer_number")(phone_number)

    @model_validator(mode="after")
    def validate_entry(self) -> Self:
        if not self.case_id and (
            not self.customer_name or not self.customer_number or not self.bank
        ):
            raise ValueError("Customer name, number and bank are required.")
        if self.due_date and self.due_date < self.date:
            raise ValueError("Next follow-up cannot be before DATE.")
        if self.disbursed_amount is not None and not self.disbursed_at:
            raise ValueError("Enter a disbursement date with the recorded amount.")
        return self


class ProgressUpdate(ProgressInput):
    version: int = Field(ge=0)


class DeleteRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int = Field(ge=0)
    reason: str = Field(default="Removed from Daily Update", min_length=3, max_length=1000)
