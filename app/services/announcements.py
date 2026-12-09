from datetime import UTC, datetime

from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from app.errors import Forbidden, NotFound, ValidationFailed
from app.models import (Announcement, AuditAction, Club, ClubMembership, ClubStatus, MembershipStatus, NotificationKind, Role,
                        User)
from app.permissions import ensure_can_manage_announcement, ensure_can_post, has_role
from app.services.audit import record
from app.services.clubs import get_open_club
from app.services.moderation import moderation_reason
from app.services.notifications import notify


def visible_to(user: User) -> Select:
    # FR-21: campus-wide posts + posts of clubs I'm a member of or lead; an admin sees every club's posts
    stmt = (
        select(Announcement)
        .outerjoin(Club, Announcement.club_id == Club.id)
        .where(Announcement.is_hidden.is_(False), or_(Club.id.is_(None), Club.is_hidden.is_(False)))
        .options(selectinload(Announcement.author), selectinload(Announcement.club))
    )
    if has_role(user, Role.admin):
        return stmt
    my_clubs = select(ClubMembership.club_id).where(
        ClubMembership.user_id == user.id, ClubMembership.status == MembershipStatus.approved
    ).union(select(Club.id).where(Club.leader_id == user.id))
    return stmt.where(or_(Announcement.club_id.is_(None), Announcement.club_id.in_(my_clubs)))


def feed(session: Session, user: User, limit: int = 50) -> list[Announcement]:
    stmt = visible_to(user).order_by(Announcement.is_pinned.desc(), Announcement.published_at.desc()).limit(limit)
    return list(session.scalars(stmt))


def postable_clubs(session: Session, user: User) -> list[Club]:
    # clubs this user may post to: the ones they lead
    stmt = select(Club).where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False),
                              Club.leader_id == user.id).order_by(Club.name)
    return list(session.scalars(stmt))


def can_post(session: Session, user: User) -> bool:
    # an admin edits and hides posts, but doesn't write them
    if has_role(user, Role.admin):
        return False
    return has_role(user, Role.staff) or bool(postable_clubs(session, user))


def create_announcement(session: Session, user: User, title: str, body: str,
                        club_id: int | None, is_pinned: bool = False) -> Announcement:
    # FR-20: staff post campus-wide (club_id None), a leader posts to their own club
    title, body = title.strip(), body.strip()
    if not title or not body:
        raise ValidationFailed("Title and text are required")
    club = get_open_club(session, club_id) if club_id is not None else None
    ensure_can_post(user, club)
    if is_pinned and not has_role(user, Role.staff, Role.admin):
        raise Forbidden("Only staff can pin announcements")
    announcement = Announcement(author_id=user.id, club_id=club_id, title=title, body=body, is_pinned=is_pinned)
    session.add(announcement)
    record(session, user, AuditAction.post_created, obj=announcement)
    session.commit()
    return announcement


def get_for_edit(session: Session, user: User, announcement_id: int) -> Announcement:
    # hidden posts, and posts of hidden clubs, can't be opened, so they can't be edited either
    announcement = session.get(Announcement, announcement_id)
    if (announcement is None or announcement.is_hidden
            or (announcement.club is not None and announcement.club.is_hidden)):
        raise NotFound("Announcement not found")
    ensure_can_manage_announcement(user, announcement)
    return announcement


def update_announcement(session: Session, user: User, announcement_id: int, title: str, body: str,
                        is_pinned: bool | None = None, reason: str | None = None) -> Announcement:
    # the text changes; where it is posted stays the same
    announcement = get_for_edit(session, user, announcement_id)
    title, body = title.strip(), body.strip()
    if not title or not body:
        raise ValidationFailed("Title and text are required")
    reason = moderation_reason(user, announcement.author_id, reason)
    if is_pinned is not None and is_pinned != announcement.is_pinned:
        if not has_role(user, Role.staff, Role.admin):
            raise Forbidden("Only staff can pin announcements")
        announcement.is_pinned = is_pinned
    announcement.title = title
    announcement.body = body
    announcement.edited_at = datetime.now(UTC)
    if reason:
        notify(session, announcement.author_id, NotificationKind.content_edited,
               f'An admin edited your post "{announcement.title}". Reason: {reason}',
               f"/announcements/{announcement.id}")
    record(session, user, AuditAction.post_edited, obj=announcement, reason=reason)
    session.commit()
    return announcement
