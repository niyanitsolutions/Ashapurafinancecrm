from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

StageType = Literal[
    "development", "unit_testing", "developer_approval", "owner_approval", "final_result"
]
Status = Literal[
    "Not Started",
    "Pending",
    "In Progress",
    "Completed",
    "Failed",
    "On Hold",
    "Rejected",
    "Approved",
]
STAGES = {
    "development": "Development",
    "unit_testing": "Unit Testing",
    "developer_approval": "Developer Approval",
    "owner_approval": "Owner Approval",
    "final_result": "Final Result",
}
STATUSES = [
    "Not Started",
    "Pending",
    "In Progress",
    "Completed",
    "Failed",
    "On Hold",
    "Rejected",
    "Approved",
]
SUCCESS = {"Completed", "Approved"}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


DeveloperName = Annotated[str, StringConstraints(strip_whitespace=False, max_length=200)]


class TaskCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    developer_name: DeveloperName | None = None
    developer_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    due_dates: dict[StageType, date | None] = Field(default_factory=dict)
    request_key: UUID


class TaskEdit(Input):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=10000)
    developer_name: DeveloperName | None = None
    developer_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    version: int = Field(ge=1)


class StageEdit(Input):
    status: Status
    due_date: date | None = None
    completed_date: date | None = None
    responsible_id: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{24}$")
    clear_completed_date: bool = False
    version: int = Field(ge=1)


class CommentCreate(Input):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    @field_validator("text")
    @classmethod
    def meaningful_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Enter a nonempty comment.")
        return value

    text: str = Field(min_length=1, max_length=10000)
    request_key: UUID


class Filters(Input):
    search: str = Field(default="", max_length=200)
    developer_id: str = Field(default="", max_length=24)
    developer_name: str = Field(default="", max_length=200)
    status: Literal[
        "",
        "Not Started",
        "In Progress",
        "Pending Approval",
        "Failed",
        "Rejected",
        "On Hold",
        "Completed",
    ] = ""
    tab: Literal["all", "in_progress", "pending", "completed"] = "all"
    overdue: bool = False
    date_from: date | None = None
    date_to: date | None = None
    page: int = Field(default=1, ge=1, le=100000)
    page_size: int = Field(default=20, ge=1, le=100)


def overall(stages: list[dict]) -> str:
    """Failures/holds win; delivery requires all five successful stages."""
    values = [stage["status"] for stage in stages]
    for value in ["Failed", "Rejected", "On Hold"]:
        if value in values:
            return value
    if all(value in SUCCESS for value in values):
        return "Completed"
    if any(
        stage["type"] in {"developer_approval", "owner_approval"} and stage["status"] not in SUCCESS
        for stage in stages
    ) and all(
        stage["status"] in SUCCESS
        for stage in stages
        if stage["type"] in {"development", "unit_testing"}
    ):
        return "Pending Approval"
    if all(value in {"Not Started", "Pending"} for value in values):
        return "Not Started"
    return "In Progress"
