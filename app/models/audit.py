import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Identity, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.users import User


class AuditAction(enum.StrEnum):
    club_proposed = "club_proposed"
    club_approved = "club_approved"
    club_rejected = "club_rejected"
    club_withdrawn = "club_withdrawn"
    club_edited = "club_edited"
    club_deleted = "club_deleted"
    club_hidden = "club_hidden"
    club_shown = "club_shown"
    leader_changed = "leader_changed"
    member_approved = "member_approved"
    member_rejected = "member_rejected"
    member_removed = "member_removed"
    role_granted = "role_granted"
    role_revoked = "role_revoked"
    owner_changed = "owner_changed"
    event_created = "event_created"
    event_edited = "event_edited"
    event_cancelled = "event_cancelled"
    event_hidden = "event_hidden"
    event_shown = "event_shown"
    post_created = "post_created"
    post_edited = "post_edited"
    post_hidden = "post_hidden"
    post_shown = "post_shown"
    # an admin looked at the reports on an item and left it visible
    reports_dismissed = "reports_dismissed"
    account_deleted = "account_deleted"


class AuditEntry(Base):
    """One action someone took: who, what, on which club / event / post or person, when and why.
    Rows are only added, never changed."""
    __tablename__ = "audit_log"
    __table_args__ = (
        Index(None, "created_at"),
        Index(None, "object_type", "object_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    # None: done from the server (create_admin, remove_admin, set_owner)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # a string, not a database enum: a new action needs no migration
    action: Mapped[str] = mapped_column(String(40))
    # the person the action is about (a new admin, a removed member); shown by the live row,
    # so a deleted account appears as "Deleted user" and the log keeps no copy of their name
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    # club / event / announcement: no foreign key, the entry outlives a deleted club
    object_type: Mapped[str | None] = mapped_column(String(20))
    object_id: Mapped[int | None]
    # the name or title at that moment, for a renamed or deleted object
    object_label: Mapped[str | None] = mapped_column(String(200))
    # e.g. which role was given
    details: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    actor: Mapped["User | None"] = relationship(foreign_keys=[actor_id])
    user: Mapped["User | None"] = relationship(foreign_keys=[user_id])
