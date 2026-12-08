from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Identity, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.clubs import Club
    from app.models.users import User


class Announcement(Base):
    __tablename__ = "announcements"
    __table_args__ = (
        # the feed: one club's (or campus-wide) posts, pinned first, newest first
        Index(None, "club_id", "is_pinned", "published_at"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # NULL = campus-wide, posted by staff
    club_id: Mapped[int | None] = mapped_column(ForeignKey("clubs.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    is_pinned: Mapped[bool] = mapped_column(Boolean, server_default="false")
    is_hidden: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # set by an edit (not by pin or hide): the page shows "edited"
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    author: Mapped["User"] = relationship()
    club: Mapped["Club | None"] = relationship()
