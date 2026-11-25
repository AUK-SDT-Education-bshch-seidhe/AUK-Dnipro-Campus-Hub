from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models import EventStatus, RegistrationStatus
from app.schemas.common import ClubRefOut


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    description: str
    location: str
    starts_at: datetime
    ends_at: datetime
    registration_deadline: datetime
    capacity: int
    status: EventStatus
    # None = official campus event
    club: ClubRefOut | None
    # filled in by the service, not columns
    places_taken: int
    waitlist_count: int
    my_status: RegistrationStatus | None
    my_waitlist_position: int | None = None
