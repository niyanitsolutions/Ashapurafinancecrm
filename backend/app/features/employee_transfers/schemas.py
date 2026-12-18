from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.features.daily_operations.schemas import FollowUpUpdate


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entity: Literal["lead", "application", "daily"]
    record_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    version: int | None = Field(default=None, ge=1)


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    records: list[Record] = Field(min_length=1, max_length=100)


class Create(Selection):
    destination_employee_id: str = Field(pattern=r"^[a-f0-9]{24}$")
    reason: str = Field(default="", max_length=1000)
    request_key: UUID
    confirmed: Literal[True]


class Save(FollowUpUpdate):
    request_key: UUID
