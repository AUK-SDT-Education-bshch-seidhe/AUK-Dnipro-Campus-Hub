import enum
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Enum, ForeignKey, Identity, Index, String, Text, func, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.users import User


class ReportReason(enum.StrEnum):
    spam = "spam"
    offensive = "offensive"
    wrong_info = "wrong_info"
    privacy = "privacy"
    other = "other"


class Report(Base):
    """Someone flags a club, event or post that breaks the rules; an admin hides it or dismisses the reports."""
    __tablename__ = "reports"
    __table_args__ = (
        # one open report per person per item: a second click doesn't count twice
        Index("uq_reports_one_open", "reporter_id", "object_type", "object_id", unique=True,
              postgresql_where=text("resolved_at IS NULL")),
        Index(None, "object_type", "object_id"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    reporter_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # club / event / post, the same names as the activity log; no foreign key, like the log
    object_type: Mapped[str] = mapped_column(String(20))
    object_id: Mapped[int]
    reason: Mapped[ReportReason] = mapped_column(Enum(ReportReason, name="report_reason"))
    details: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # set when an admin hides the item or dismisses its reports
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    # "hidden" or "dismissed"
    outcome: Mapped[str | None] = mapped_column(String(20))

    reporter: Mapped["User | None"] = relationship(foreign_keys=[reporter_id])
