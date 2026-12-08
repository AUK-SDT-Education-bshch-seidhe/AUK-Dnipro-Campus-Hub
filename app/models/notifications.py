import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Identity, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.users import User


class NotificationKind(enum.StrEnum):
    club_requested = "club_requested"
    club_approved = "club_approved"
    club_rejected = "club_rejected"
    membership_approved = "membership_approved"
    membership_rejected = "membership_rejected"
    removed_from_club = "removed_from_club"
    role_granted = "role_granted"
    role_revoked = "role_revoked"
    waitlist_promoted = "waitlist_promoted"
    event_cancelled = "event_cancelled"
    # time, place or deadline of an event you go to changed
    event_changed = "event_changed"
    # an admin edited or hid your event / announcement; the message has the reason
    content_edited = "content_edited"
    content_hidden = "content_hidden"


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index(None, "user_id", "is_read", "created_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[NotificationKind] = mapped_column(Enum(NotificationKind, name="notification_kind"))
    message: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(200))
    is_read: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship()
