from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.errors import Conflict, Forbidden, NotFound
from app.models import (Announcement, Club, ClubMembership, ClubStatus, Event, EventRegistration, EventStatus,
                        MembershipStatus, NotificationKind, RegistrationStatus, Role, User, UserRole)
from app.permissions import admin_role_blocker, has_role, role_grant_blocker, student_role_blocker
from app.rate_limit import admin_password_limiter
from app.security import verify_password
from app.services.clubs import sync_leader_role
from app.services.moderation import author_of, moderation_reason
from app.services.notifications import notify

# club_leader comes with leading a club (approval or transfer), never by hand
GRANTABLE = [role for role in Role if role != Role.club_leader]

# what an admin can hide (FR-24); the URL uses these names
HIDEABLE = {"clubs": Club, "events": Event, "announcements": Announcement}


def get_or_404(session: Session, model, obj_id: int):
    obj = session.get(model, obj_id)
    if obj is None:
        raise NotFound(f"{model.__name__} {obj_id} not found")
    return obj


def search_users(session: Session, q: str = "", role: Role | None = None) -> list[User]:
    # deleted accounts hold no personal data anymore, nothing to manage there
    stmt = select(User).where(User.deleted_at.is_(None)).order_by(User.full_name).limit(50)
    if q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(User.full_name.ilike(pattern), User.email.ilike(pattern)))
    if role is not None:
        stmt = stmt.where(User.roles.any(UserRole.role == role))
    return list(session.scalars(stmt))


def admin_grant_blocker(session: Session, user: User) -> str | None:
    """Why this account can't become an admin, or None. An admin only watches and moderates,
    so the account must not take part in clubs or events: the person keeps a separate account for that."""
    message = "Admin needs a separate account: this one is in clubs or registered for events"
    if session.scalar(select(ClubMembership).where(
            ClubMembership.user_id == user.id,
            ClubMembership.status.in_([MembershipStatus.pending, MembershipStatus.approved])
    ).limit(1)):
        return message
    if session.scalar(select(Club).where(
            Club.requested_by == user.id,
            Club.status == ClubStatus.pending,
            Club.withdrawn_at.is_(None)
    ).limit(1)):
        return message
    if session.scalar(select(EventRegistration).where(
            EventRegistration.user_id == user.id,
            EventRegistration.status.in_([RegistrationStatus.registered, RegistrationStatus.waitlisted]),
            Event.status == EventStatus.published,
            Event.starts_at > datetime.now(UTC)
    ).join(Event).limit(1)):
        return message
    return None


def grant_choices(user: User) -> list[Role]:
    # what the users page offers in the select; clubs and events are checked only on submit
    return [role for role in GRANTABLE if role_grant_blocker(user, role) is None]


def make_admin_only(user: User, granted_by: int | None) -> None:
    # the admin account keeps no other role (it moderates, it doesn't take part)
    user.roles.clear()
    user.roles.append(UserRole(role=Role.admin, granted_by=granted_by))


def grant_role(session: Session, admin: User, user_id: int, role: Role, password: str | None = None) -> User:
    user = get_or_404(session, User, user_id)
    if blocker := role_grant_blocker(user, role):
        raise Conflict(blocker)
    if role == Role.admin:
        if blocker := admin_grant_blocker(session, user):
            raise Conflict(blocker)
        # a new admin gets full control, so the admin proves it is them and not someone at an open laptop
        admin_password_limiter.check(str(admin.id))
        if not verify_password(password or "", admin.password_hash):
            raise Forbidden("Enter your password to give the admin role")
        make_admin_only(user, admin.id)
        message = "You have been granted the admin role. Your other roles were removed"
    else:
        user.roles.append(UserRole(role=role, granted_by=admin.id))
        message = f"You have been granted the {role.replace('_', ' ')} role"
    notify(session, user.id, NotificationKind.role_granted, message, "/profile")
    session.commit()
    return user


def count_admins(session: Session) -> int:
    return session.scalar(
        select(func.count()).select_from(UserRole).join(User, User.id == UserRole.user_id)
        .where(UserRole.role == Role.admin, User.deleted_at.is_(None))
    )


def role_removal_blocker(session: Session, admin: User, user: User, role: Role) -> str | None:
    """Why the admin can't remove this role, or None. The users page hides the × when there is a reason."""
    if role == Role.student:
        return student_role_blocker(user)
    if role == Role.admin:
        return admin_role_blocker(admin, user, count_admins(session))
    # a leader who still leads a club must keep the role; transfer the club or hide it instead
    if role == Role.club_leader and session.scalar(select(Club.id).where(
            Club.leader_id == user.id, Club.status == ClubStatus.approved, Club.is_hidden.is_(False)).limit(1)):
        return "This user still leads a club: transfer it or hide it"
    return None


def revoke_role(session: Session, admin: User, user_id: int, role: Role) -> User:
    user = get_or_404(session, User, user_id)
    row = session.get(UserRole, (user.id, role))
    if row is None:
        raise NotFound(f"User doesn't have the {role} role")
    if blocker := role_removal_blocker(session, admin, user, role):
        raise Conflict(blocker)
    user.roles.remove(row)
    message = f"Your {role.replace('_', ' ')} role has been removed"
    # nobody is left without a role: the default one comes back
    if not user.roles:
        user.roles.append(UserRole(role=Role.student, granted_by=admin.id))
        message += ". You have the student role now"
    notify(session, user.id, NotificationKind.role_revoked, message, "/profile")
    session.commit()
    return user


def list_club_requests(session: Session) -> list[Club]:
    stmt = select(Club).where(Club.status == ClubStatus.pending).order_by(Club.created_at)
    return list(session.scalars(stmt))


def list_club_history(session: Session) -> list[Club]:
    # decided requests, latest decision first; withdrawn ones are kept here too
    stmt = (
        select(Club)
        .where(Club.status != ClubStatus.pending)
        .order_by(Club.reviewed_at.desc().nulls_last(), Club.created_at.desc())
        .options(selectinload(Club.requester), selectinload(Club.reviewer))
    )
    return list(session.scalars(stmt))


def _pending_club_for_update(session: Session, club_id: int) -> Club:
    # FOR UPDATE: two admins deciding the same club at once wait for each other,
    # and the second one sees the new status and gets 409
    club = session.scalar(select(Club).where(Club.id == club_id).with_for_update())
    if club is None:
        raise NotFound(f"Club {club_id} not found")
    if club.status != ClubStatus.pending:
        raise Conflict(f"Club is already {club.status}")
    return club


def approve_club(session: Session, admin: User, club_id: int) -> Club:
    club = _pending_club_for_update(session, club_id)
    club.status = ClubStatus.approved
    club.leader_id = club.requested_by  # FR-07
    club.reviewed_by = admin.id
    club.reviewed_at = datetime.now(UTC)
    club.approval_unseen = True

    leader = club.requester
    sync_leader_role(session, leader, admin.id)
    notify(session, leader.id, NotificationKind.club_approved,
           f'Your club "{club.name}" was approved. You are its leader now.', f"/clubs/{club.id}")
    # one commit: the club and the leader's role are saved together or not at all
    session.commit()
    return club


def reject_club(session: Session, admin: User, club_id: int, reason: str) -> Club:
    club = _pending_club_for_update(session, club_id)
    club.status = ClubStatus.rejected
    club.rejection_reason = reason
    club.reviewed_by = admin.id
    club.reviewed_at = datetime.now(UTC)
    notify(session, club.requested_by, NotificationKind.club_rejected,
           f'Your club "{club.name}" was rejected. Reason: {reason}', f"/clubs/{club.id}")
    session.commit()
    return club


def list_content(session: Session, kind: str) -> list:
    # only what the site can show: approved clubs and events that haven't ended
    model = HIDEABLE[kind]
    stmt = select(model).order_by(model.id.desc()).limit(50)
    if model is Club:
        stmt = stmt.where(Club.status == ClubStatus.approved)
    elif model is Event:
        stmt = stmt.where(Event.ends_at >= datetime.now(UTC))
    return list(session.scalars(stmt))


# how a notification names each kind
NOUNS = {"clubs": "club", "events": "event", "announcements": "post"}


def set_hidden(session: Session, admin: User, kind: str, obj_id: int, hidden: bool, reason: str | None = None):
    # hiding someone else's item needs a reason, and its author is told; showing it again needs none
    obj = get_or_404(session, HIDEABLE[kind], obj_id)
    if hidden and not obj.is_hidden:
        author_id = author_of(obj)
        reason = moderation_reason(admin, author_id, reason)
        if reason and author_id is not None:
            name = obj.name if kind == "clubs" else obj.title
            # no link: a hidden item can't be opened
            notify(session, author_id, NotificationKind.content_hidden,
                   f'An admin hid your {NOUNS[kind]} "{name}". Reason: {reason}')
    obj.is_hidden = hidden
    # a hidden club is not active: its leader loses the role, and gets it back when it is shown
    if kind == "clubs" and obj.leader is not None:
        sync_leader_role(session, obj.leader, admin.id)
    session.commit()
    return obj
