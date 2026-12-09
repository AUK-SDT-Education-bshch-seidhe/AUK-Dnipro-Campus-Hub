import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Identity, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.users import User


class FeedbackKind(enum.StrEnum):
    problem = "problem"
    idea = "idea"
    other = "other"


class Feedback(Base):
    """A note from someone trying the site, read by the admins (the main tool of the staff preview)."""
    __tablename__ = "feedback"
    __table_args__ = (
        # the admin page lists open items first, newest first
        Index(None, "resolved_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    # None: sent without logging in (e.g. someone who can't log in)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    kind: Mapped[FeedbackKind] = mapped_column(Enum(FeedbackKind, name="feedback_kind"))
    message: Mapped[str] = mapped_column(Text)
    # the page the feedback link was clicked on, e.g. /events/3
    page: Mapped[str | None] = mapped_column(String(200))
    # only for a guest who wants an answer; a logged-in user is answered at their account email
    contact_email: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # set when an admin marks it done
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
    resolver: Mapped["User | None"] = relationship(foreign_keys=[resolved_by])
