from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import FeedbackKind
from app.schemas.admin import RequesterOut


class FeedbackIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    kind: FeedbackKind
    message: str = Field(min_length=1, max_length=5000)
    # the page it is about, e.g. /events/3
    page: str | None = Field(None, max_length=200)
    # only read from a guest; a logged-in user is answered at their account email
    contact_email: str | None = Field(None, max_length=255)

    @field_validator("page")
    @classmethod
    def check_page(cls, v: str | None) -> str | None:
        # a path on this site only: the admin page links to it
        if v and (not v.startswith("/") or v.startswith("//")):
            return None
        return v or None

    @field_validator("contact_email")
    @classmethod
    def check_email(cls, v: str | None) -> str | None:
        if not v:
            return None
        if "@" not in v or " " in v:
            raise ValueError("Enter a valid email, or leave it empty")
        return v.lower()


class FeedbackOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: FeedbackKind
    message: str
    page: str | None
    # None: sent by a guest
    user: RequesterOut | None
    contact_email: str | None
    created_at: datetime
    # None: still open
    resolved_at: datetime | None


class FeedbackDoneIn(BaseModel):
    done: bool
