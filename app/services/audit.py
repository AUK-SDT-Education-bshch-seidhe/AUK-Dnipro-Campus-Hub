from sqlalchemy import or_, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.models import Announcement, AuditAction, AuditEntry, Club, Event, User

# how the log names each kind of object
OBJECT_TYPES = {Club: "club", Event: "event", Announcement: "post"}

# the filter on the activity page: a group of related actions
GROUPS = {
    "clubs": [AuditAction.club_proposed, AuditAction.club_approved, AuditAction.club_rejected,
              AuditAction.club_withdrawn, AuditAction.club_edited, AuditAction.club_deleted,
              AuditAction.leader_changed],
    "members": [AuditAction.member_approved, AuditAction.member_rejected, AuditAction.member_removed],
    "roles": [AuditAction.role_granted, AuditAction.role_revoked, AuditAction.owner_changed],
    "events": [AuditAction.event_created, AuditAction.event_edited, AuditAction.event_cancelled],
    "posts": [AuditAction.post_created, AuditAction.post_edited],
    "moderation": [AuditAction.club_hidden, AuditAction.club_shown, AuditAction.event_hidden,
                   AuditAction.event_shown, AuditAction.post_hidden, AuditAction.post_shown,
                   AuditAction.reports_dismissed],
    "accounts": [AuditAction.account_deleted],
}

PAGE_SIZE = 100


def record(session: Session, actor: User | None, action: AuditAction, *,
           obj: Club | Event | Announcement | None = None, user: User | None = None,
           details: str | None = None, reason: str | None = None) -> None:
    """Add a log entry to the session; the caller's commit saves it together with the action itself."""
    entry = AuditEntry(actor_id=actor.id if actor else None, action=action,
                       user_id=user.id if user else None, details=details, reason=reason)
    if obj is not None:
        # a new event or post gets its id from the database
        if obj.id is None:
            session.flush()
        entry.object_type = OBJECT_TYPES[type(obj)]
        entry.object_id = obj.id
        entry.object_label = obj.name if isinstance(obj, Club) else obj.title
    session.add(entry)


def list_entries(session: Session, group: str | None = None, q: str = "",
                 before: int | None = None) -> list[AuditEntry]:
    """Latest first, PAGE_SIZE at a time; `before` is the id of the last entry on the previous page."""
    stmt = (select(AuditEntry).order_by(AuditEntry.id.desc()).limit(PAGE_SIZE)
            .options(selectinload(AuditEntry.actor), selectinload(AuditEntry.user)))
    if group in GROUPS:
        stmt = stmt.where(AuditEntry.action.in_(GROUPS[group]))
    if before is not None:
        stmt = stmt.where(AuditEntry.id < before)
    if q := q.strip():
        # the person who acted, the person it was about, or the club / event / post name
        pattern = f"%{q}%"
        actor, person = aliased(User), aliased(User)
        stmt = (stmt.outerjoin(actor, AuditEntry.actor_id == actor.id)
                .outerjoin(person, AuditEntry.user_id == person.id)
                .where(or_(actor.full_name.ilike(pattern), actor.email.ilike(pattern),
                           person.full_name.ilike(pattern), person.email.ilike(pattern),
                           AuditEntry.object_label.ilike(pattern))))
    return list(session.scalars(stmt))
