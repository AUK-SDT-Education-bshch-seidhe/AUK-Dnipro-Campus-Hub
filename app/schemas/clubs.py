from pydantic import BaseModel, ConfigDict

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
