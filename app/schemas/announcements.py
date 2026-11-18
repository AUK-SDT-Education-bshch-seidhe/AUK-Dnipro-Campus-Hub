from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.schemas.common import ClubRefOut, PersonOut


class AnnouncementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    is_pinned: bool
    published_at: datetime
    author: PersonOut
    # None = campus-wide
    club: ClubRefOut | None
