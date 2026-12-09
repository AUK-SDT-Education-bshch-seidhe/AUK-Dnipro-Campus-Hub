from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import Conflict, NotFound
from app.models import Announcement, AuditAction, Club, Event, Report, ReportReason, User
from app.permissions import ensure_takes_part, is_participant
from app.services.announcements import visible_to
from app.services.audit import OBJECT_TYPES, record
from app.services.clubs import get_club
from app.services.events import get_event
from app.services.moderation import author_of

MODELS = {name: model for model, name in OBJECT_TYPES.items()}
# the names the admin hide routes use for the same things
HIDE_KINDS = {"club": "clubs", "event": "events", "post": "announcements"}
LINKS = {"club": "/clubs/{}", "event": "/events/{}", "post": "/announcements/{}"}


def find_target(session: Session, user: User, object_type: str, object_id: int) -> Club | Event | Announcement:
    """The item as this user can see it; NotFound for anything they can't open (hidden, another club's post)."""
    if object_type == "club":
        return get_club(session, user, object_id)
    if object_type == "event":
        return get_event(session, user, object_id)
    if object_type == "post":
        post = session.scalar(visible_to(user).where(Announcement.id == object_id))
        if post is not None:
            return post
    raise NotFound("Nothing to report here")


def label(obj: Club | Event | Announcement) -> str:
    return obj.name if isinstance(obj, Club) else obj.title


def can_report(user: User, obj: Club | Event | Announcement) -> bool:
    # the pages show the link only where sending works: not on your own things, not for an admin
    return author_of(obj) != user.id and is_participant(user)


def send(session: Session, user: User, object_type: str, object_id: int, reason: ReportReason,
         details: str | None) -> Report:
    # an admin doesn't report, they hide it themselves
    ensure_takes_part(user)
    obj = find_target(session, user, object_type, object_id)
    if author_of(obj) == user.id:
        raise Conflict("You can't report your own " + ("club" if object_type == "club" else object_type))
    report = Report(reporter_id=user.id, object_type=object_type, object_id=object_id, reason=reason,
                    details=(details or "").strip() or None)
    session.add(report)
    try:
        session.commit()
    except IntegrityError:
        # the one-open-report index: this person's earlier report is still waiting
        session.rollback()
        raise Conflict("You have already reported this. We will look at it.")
    return report


@dataclass
class ReportedItem:
    object_type: str
    object_id: int
    label: str
    link: str
    is_hidden: bool
    reports: list[Report]


def list_open(session: Session) -> list[ReportedItem]:
    """Open reports, one entry per item, the item reported first at the top."""
    rows = session.scalars(select(Report).where(Report.resolved_at.is_(None)).order_by(Report.created_at))
    items: dict[tuple[str, int], ReportedItem] = {}
    for report in rows:
        key = (report.object_type, report.object_id)
        if key not in items:
            obj = session.get(MODELS[report.object_type], report.object_id)
            # a deleted club: nothing left to decide
            if obj is None:
                continue
            items[key] = ReportedItem(report.object_type, report.object_id, label(obj),
                                      LINKS[report.object_type].format(report.object_id), obj.is_hidden, [])
        items[key].reports.append(report)
    return list(items.values())


def close(session: Session, admin: User, obj: Club | Event | Announcement, outcome: str) -> int:
    """Mark every open report on the item as handled (no commit: the caller saves it with its action)."""
    object_type = OBJECT_TYPES[type(obj)]
    reports = session.scalars(select(Report).where(
        Report.object_type == object_type, Report.object_id == obj.id, Report.resolved_at.is_(None)))
    now, count = datetime.now(UTC), 0
    for report in reports:
        report.resolved_at, report.resolved_by, report.outcome = now, admin.id, outcome
        count += 1
    return count


def dismiss(session: Session, admin: User, object_type: str, object_id: int) -> None:
    """The item is fine: its reports are closed and it stays visible."""
    obj = session.get(MODELS[object_type], object_id) if object_type in MODELS else None
    if obj is None:
        raise NotFound("Nothing to dismiss")
    if close(session, admin, obj, "dismissed") == 0:
        raise Conflict("These reports are already handled")
    record(session, admin, AuditAction.reports_dismissed, obj=obj)
    session.commit()
