import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Identity,
                        Index, String, Text, UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.clubs import Club
    from app.models.users import User


class EventStatus(enum.StrEnum):
    published = "published"
    cancelled = "cancelled"


class RegistrationStatus(enum.StrEnum):
    registered = "registered"
    waitlisted = "waitlisted"
    cancelled = "cancelled"


class Event(Base):
    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="time_order"),
        # NULL passes a CHECK, so an event with no limit is allowed
        CheckConstraint("capacity > 0", name="capacity_positive"),
        CheckConstraint("registration_deadline <= starts_at", name="deadline_before_start"),
        Index(None, "club_id", "starts_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    # NULL = official campus event created by staff
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id", ondelete="CASCADE"))
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # None = no seat limit: everyone gets a place, there is no waitlist
    capacity: Mapped[int | None]
    registration_deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[EventStatus] = mapped_column(Enum(EventStatus, name="event_status"), server_default="published")
    is_hidden: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # set by an edit (not by cancel or hide): the page shows "edited"
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    club: Mapped["Club | None"] = relationship()
    creator: Mapped["User"] = relationship()
    registrations: Mapped[list["EventRegistration"]] = relationship(back_populates="event", passive_deletes=True)


# waitlist position is counted from created_at, not stored
class EventRegistration(Base):
    __tablename__ = "event_registrations"
    __table_args__ = (
        UniqueConstraint("event_id", "user_id"),
        Index(None, "event_id", "status", "created_at"),
        Index(None, "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[RegistrationStatus] = mapped_column(Enum(RegistrationStatus, name="registration_status"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    event: Mapped["Event"] = relationship(back_populates="registrations")
    user: Mapped["User"] = relationship()
