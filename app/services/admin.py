from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.errors import Conflict, Forbidden, NotFound
from app.models import (Announcement, AuditAction, Club, ClubMembership, ClubStatus, Event, EventRegistration, EventStatus,
                        MembershipStatus, NotificationKind, RegistrationStatus, Role, User, UserRole)
from app.permissions import admin_role_blocker, has_role, role_grant_blocker, student_role_blocker
from app.rate_limit import admin_password_limiter
from app.security import verify_password
from app.services.audit import record
from app.services.reports import close as close_reports
from app.services.clubs import sync_leader_role
from app.services.moderation import author_of, moderation_reason
from app.services.notifications import notify

# club_leader comes with leading a club (approval or transfer), owner is passed on; neither is given by hand
GRANTABLE = [role for role in Role if role not in (Role.club_leader, Role.owner)]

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


def grant_choices(actor: User, user: User) -> list[Role]:
    # what the users page offers in the select; clubs and events are checked only on submit
    return [role for role in GRANTABLE if role_grant_blocker(user, role) is None
            and (role != Role.admin or has_role(actor, Role.owner))]


def make_admin_only(user: User, granted_by: int | None) -> None:
    # the admin account keeps no other role (it moderates, it doesn't take part)
    user.roles.clear()
    user.roles.append(UserRole(role=Role.admin, granted_by=granted_by))


def grant_role(session: Session, admin: User, user_id: int, role: Role, password: str | None = None) -> User:
    user = get_or_404(session, User, user_id)
    if blocker := role_grant_blocker(user, role):
        raise Conflict(blocker)
    if role == Role.admin:
        if not has_role(admin, Role.owner):
            raise Forbidden("Only the owner gives the admin role")
        if blocker := admin_grant_blocker(session, user):
            raise Conflict(blocker)
        # a new admin gets full control, so the owner proves it is them and not someone at an open laptop
        check_password(admin, password, "Enter your password to give the admin role")
        make_admin_only(user, admin.id)
        message = "You have been granted the admin role. Your other roles were removed"
    else:
        user.roles.append(UserRole(role=role, granted_by=admin.id))
        message = f"You have been granted the {role.replace('_', ' ')} role"
    notify(session, user.id, NotificationKind.role_granted, message, "/profile")
    record(session, admin, AuditAction.role_granted, user=user, details=role)
    session.commit()
    return user


def check_password(actor: User, password: str | None, message: str) -> None:
    # limited per account, so a stolen session can't guess the password
    admin_password_limiter.check(str(actor.id))
    if not verify_password(password or "", actor.password_hash):
        raise Forbidden(message)


def get_owner(session: Session) -> User | None:
    return session.scalar(select(User).join(UserRole, UserRole.user_id == User.id).where(UserRole.role == Role.owner))


def move_owner(session: Session, user: User, granted_by: int | None) -> None:
    """Make the user the owner; the old owner stays an admin."""
    old = session.scalar(select(UserRole).where(UserRole.role == Role.owner))
    if old is not None:
        session.delete(old)
        # the database allows one owner row: the old one must be gone before the new one is written
        session.flush()
    session.refresh(user)
    user.roles.append(UserRole(role=Role.owner, granted_by=granted_by))


def transfer_owner(session: Session, owner: User, user_id: int, password: str | None) -> User:
    if not has_role(owner, Role.owner):
        raise Forbidden("Only the owner passes the owner role on")
    user = get_or_404(session, User, user_id)
    if user.id == owner.id:
        raise Conflict("You are the owner already")
    if user.deleted_at is not None or not has_role(user, Role.admin):
        raise Conflict("Only another admin can become the owner")
    check_password(owner, password, "Enter your password to pass the owner role on")
    move_owner(session, user, owner.id)
    notify(session, user.id, NotificationKind.role_granted,
           "You are the owner now: you give and take the admin role", "/profile")
    record(session, owner, AuditAction.owner_changed, user=user)
    session.commit()
    session.refresh(owner)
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
    if role == Role.owner:
        return "The owner role is passed on: make another admin the owner"
    if role == Role.admin:
        if blocker := admin_role_blocker(admin, user):
            return blocker
        # a safety net for a database with no owner (e.g. before the owner migration ran)
        if count_admins(session) <= 1:
            return "The last admin keeps the role"
        return None
    # a leader who still leads a club must keep the role; transfer the club or hide it instead
    if role == Role.club_leader and session.scalar(select(Club.id).where(
            Club.leader_id == user.id, Club.status == ClubStatus.approved, Club.is_hidden.is_(False)).limit(1)):
        return "This user still leads a club: transfer it or hide it"
    return None


def is_giving_up_admin(admin: User, user: User, role: Role) -> bool:
    # the admin removes their own admin role: no way back without the owner, so it asks for the password
    return role == Role.admin and admin.id == user.id


def revoke_role(session: Session, admin: User, user_id: int, role: Role, password: str | None = None) -> User:
    user = get_or_404(session, User, user_id)
    row = session.get(UserRole, (user.id, role))
    if row is None:
        raise NotFound(f"User doesn't have the {role} role")
    if blocker := role_removal_blocker(session, admin, user, role):
        raise Conflict(blocker)
    if is_giving_up_admin(admin, user, role):
        check_password(admin, password, "Enter your password to give up the admin role")
    user.roles.remove(row)
    message = f"Your {role.replace('_', ' ')} role has been removed"
    # nobody is left without a role: the default one comes back
    if not user.roles:
        user.roles.append(UserRole(role=Role.student, granted_by=admin.id))
        message += ". You have the student role now"
    notify(session, user.id, NotificationKind.role_revoked, message, "/profile")
    record(session, admin, AuditAction.role_revoked, user=user, details=role)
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
    record(session, admin, AuditAction.club_approved, obj=club)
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
    record(session, admin, AuditAction.club_rejected, obj=club, reason=reason)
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


# how a notification and the log name each kind
NOUNS = {"clubs": "club", "events": "event", "announcements": "post"}


def set_hidden(session: Session, admin: User, kind: str, obj_id: int, hidden: bool, reason: str | None = None):
    # hiding someone else's item needs a reason, and its author is told; showing it again needs none
    obj = get_or_404(session, HIDEABLE[kind], obj_id)
    changed = obj.is_hidden != hidden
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
    # clicking hide on a hidden item changes nothing, so nothing is logged
    if changed:
        action = AuditAction(f"{NOUNS[kind]}_{'hidden' if hidden else 'shown'}")
        record(session, admin, action, obj=obj, reason=reason if hidden else None)
        # hidden from any admin page: its reports are handled
        if hidden:
            close_reports(session, admin, obj, "hidden")
    session.commit()
    return obj
