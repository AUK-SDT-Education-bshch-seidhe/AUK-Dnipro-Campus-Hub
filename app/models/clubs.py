import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (Boolean, CheckConstraint, DateTime, Enum, ForeignKey, Identity,
                        Index, String, Text, UniqueConstraint, func, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.users import User


class ClubCategory(enum.StrEnum):
    academic = "academic"
    arts = "arts"
    sports = "sports"
    technology = "technology"
    social = "social"
    volunteering = "volunteering"
    other = "other"


class ClubStatus(enum.StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class MembershipStatus(enum.StrEnum):
    pending = "pending"
    approved = "approved"
    rejected = "rejected"


class Club(Base):
    __tablename__ = "clubs"
    __table_args__ = (
        CheckConstraint("status <> 'rejected' OR rejection_reason IS NOT NULL", name="rejected_has_reason"),
        CheckConstraint("status <> 'approved' OR leader_id IS NOT NULL", name="approved_has_leader"),
        Index(None, "status", "category"),
        # a withdrawn request stays as history but frees its name
        Index("uq_clubs_name_active", "name", unique=True, postgresql_where=text("withdrawn_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[ClubCategory] = mapped_column(Enum(ClubCategory, name="club_category"))
    status: Mapped[ClubStatus] = mapped_column(Enum(ClubStatus, name="club_status"), server_default="pending")
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # set to requested_by when an admin approves the club (FR-07)
    leader_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_hidden: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # true from the approval until the requester first opens the club page
    approval_unseen: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # set when the requester withdraws a rejected request
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    requester: Mapped["User"] = relationship(foreign_keys=[requested_by])
    leader: Mapped["User | None"] = relationship(foreign_keys=[leader_id])
    reviewer: Mapped["User | None"] = relationship(foreign_keys=[reviewed_by])
    memberships: Mapped[list["ClubMembership"]] = relationship(back_populates="club", passive_deletes=True)


# join requests and members in one table; leaving or being removed deletes the row (FR-10)
class ClubMembership(Base):
    __tablename__ = "club_memberships"
    __table_args__ = (
        UniqueConstraint("club_id", "user_id"),
        Index(None, "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    club_id: Mapped[int] = mapped_column(ForeignKey("clubs.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[MembershipStatus] = mapped_column(Enum(MembershipStatus, name="membership_status"), server_default="pending")
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    club: Mapped["Club"] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship(foreign_keys=[user_id])
