from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import ClubCategory, MembershipStatus
from app.schemas.common import PersonOut


class ClubOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str
    category: ClubCategory
    leader: PersonOut | None
    # filled in by the service, not columns
    member_count: int
    my_membership: MembershipStatus | None


class ClubIn(BaseModel):
    """A club proposal (FR-06) or the leader's edit (FR-10)."""
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1, max_length=5000)
    category: ClubCategory


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    club_id: int
    user: PersonOut
    status: MembershipStatus
    requested_at: datetime
    decided_at: datetime | None


class NewLeaderIn(BaseModel):
    member_id: int
    # needed when an admin replaces someone else's leader; the old leader gets it
    reason: str | None = None
