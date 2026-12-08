from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.common import ClubRefOut, PersonOut


class AnnouncementOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    body: str
    is_pinned: bool
    published_at: datetime
    # None = never edited
    edited_at: datetime | None
    author: PersonOut
    # None = campus-wide
    club: ClubRefOut | None


class AnnouncementIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    # None = campus-wide (staff only)
    club_id: int | None = None
    is_pinned: bool = False


class AnnouncementUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=10000)
    # None = keep as it is; only staff can change it. Where it is posted can't change
    is_pinned: bool | None = None
    # required when an admin edits someone else's post; sent to the author
    reason: str | None = Field(None, max_length=1000)
