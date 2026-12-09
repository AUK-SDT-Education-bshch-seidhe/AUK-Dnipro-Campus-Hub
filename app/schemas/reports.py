from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models import ReportReason

ObjectType = Literal["club", "event", "post"]


class ReportIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    object_type: ObjectType
    object_id: int
    reason: ReportReason
    details: str | None = Field(None, max_length=1000)


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime


class ReportLineOut(BaseModel):
    # who reported is not shown, only why
    model_config = ConfigDict(from_attributes=True)

    reason: ReportReason
    details: str | None
    created_at: datetime


class ReportedItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    object_type: ObjectType
    object_id: int
    label: str
    is_hidden: bool
    reports: list[ReportLineOut]
