from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import ClubCategory, ClubStatus, Role


class RoleIn(BaseModel):
    role: Role
    # the admin's own password, needed only to give the admin role
    password: str | None = None


class PasswordIn(BaseModel):
    # the admin's own password, needed only to give up their own admin role
    password: str | None = None


class OwnerIn(BaseModel):
    user_id: int
    # the owner's own password
    password: str | None = None


class RejectIn(BaseModel):
    reason: str = Field(min_length=1, max_length=1000)

    model_config = ConfigDict(str_strip_whitespace=True)


class HiddenIn(BaseModel):
    is_hidden: bool
    # required to hide someone else's item; sent to the author
    reason: str | None = Field(None, max_length=1000)


class HiddenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    is_hidden: bool


class RequesterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    email: str


class ClubReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    category: ClubCategory
    status: ClubStatus
    requester: RequesterOut
    leader_id: int | None
    rejection_reason: str | None
    created_at: datetime
    reviewed_at: datetime | None


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    # None: done from the server
    actor: RequesterOut | None
    # the person the action is about
    user: RequesterOut | None
    # club / event / post, with its name at that moment
    object_type: str | None
    object_id: int | None
    object_label: str | None
    details: str | None
    reason: str | None
    created_at: datetime
