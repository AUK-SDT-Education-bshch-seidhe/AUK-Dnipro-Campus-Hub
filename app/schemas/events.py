from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.models import EventStatus, RegistrationStatus
from app.schemas.common import ClubRefOut, PersonOut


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
    # None = never edited
    edited_at: datetime | None
    # None = official campus event
    club: ClubRefOut | None
    # filled in by the service, not columns
    places_taken: int
    waitlist_count: int
    my_status: RegistrationStatus | None
    my_waitlist_position: int | None = None


class EventUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1)
    location: str = Field(min_length=1, max_length=200)
    # a time without a zone is read as campus time
    starts_at: datetime
    ends_at: datetime
    registration_deadline: datetime
    capacity: int = Field(gt=0)


class EventCreate(EventUpdate):
    # None = official campus event (staff only); the organizer can't be changed later
    club_id: int | None = None


class RegistrationOut(BaseModel):
    user: PersonOut
    status: RegistrationStatus
    created_at: datetime
    waitlist_position: int | None = None
