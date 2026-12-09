from datetime import UTC, datetime

from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.models import (AuditAction, Club, ClubCategory, ClubMembership, ClubStatus, MembershipStatus, NotificationKind, Role, User,
                        UserRole)
from app.permissions import ensure_club_leader, ensure_student, ensure_takes_part
from app.services.audit import record
from app.services.moderation import moderation_reason
from app.services.notifications import notify
from app.services.users import give_leader_role


def _visible_clubs():
    # students only see approved clubs an admin hasn't hidden
    member_count = (
        select(func.count())
        .where(ClubMembership.club_id == Club.id, ClubMembership.status == MembershipStatus.approved)
        .correlate(Club)
        .scalar_subquery()
    )
    # the leader is a member too, but has no membership row
    member_count = case((Club.leader_id.is_not(None), 1), else_=0) + member_count
    return (
        select(Club, member_count)
        .where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False))
        .options(selectinload(Club.leader))
    )


def _with_counts(session: Session, user: User, rows) -> list[Club]:
    clubs = []
    mine = dict(session.execute(
        select(ClubMembership.club_id, ClubMembership.status).where(ClubMembership.user_id == user.id)
    ).all())
    for club, count in rows:
        # extra attributes for ClubOut; they are not saved
        club.member_count = count
        club.my_membership = mine.get(club.id)
        clubs.append(club)
    return clubs


def list_clubs(session: Session, user: User, category: ClubCategory | None = None, q: str = "") -> list[Club]:
    stmt = _visible_clubs().order_by(Club.name)
    if category:
        stmt = stmt.where(Club.category == category)
    if q.strip():
        stmt = stmt.where(Club.name.ilike(f"%{q.strip()}%"))
    return _with_counts(session, user, session.execute(stmt).all())


def get_club(session: Session, user: User, club_id: int) -> Club:
    row = session.execute(_visible_clubs().where(Club.id == club_id)).first()
    if row is None:
        raise NotFound("Club not found")
    return _with_counts(session, user, [row])[0]


def get_club_or_404(session: Session, club_id: int) -> Club:
    # any status; callers decide who may see a pending or hidden club
    club = session.get(Club, club_id)
    if club is None:
        raise NotFound("Club not found")
    return club


def get_open_club(session: Session, club_id: int) -> Club:
    club = get_club_or_404(session, club_id)
    if club.status != ClubStatus.approved or club.is_hidden:
        raise NotFound("Club not found")
    return club


def members_with(session: Session, club_id: int, status: MembershipStatus) -> list[ClubMembership]:
    return list(session.scalars(
        select(ClubMembership)
        .where(ClubMembership.club_id == club_id, ClubMembership.status == status)
        .order_by(ClubMembership.requested_at)
    ))


def list_requests(session: Session, user: User, club_id: int) -> list[ClubMembership]:
    # pending join requests, for the leader only
    club = get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    return members_with(session, club_id, MembershipStatus.pending)


def my_membership(session: Session, user: User, club_id: int) -> ClubMembership | None:
    return session.scalar(
        select(ClubMembership).where(ClubMembership.club_id == club_id, ClubMembership.user_id == user.id)
    )


def _clean(name: str, description: str) -> tuple[str, str]:
    name, description = name.strip(), description.strip()
    if not name:
        raise ValidationFailed("Club name is required")
    if len(name) > 120:
        raise ValidationFailed("Club name is too long")
    if not description:
        raise ValidationFailed("Club description is required")
    return name, description


def _flush_unique_name(session: Session) -> None:
    # the unique name is checked on flush, so a taken name fails here, before any commit
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise Conflict("A club with this name already exists")


def _commit_unique_name(session: Session) -> None:
    _flush_unique_name(session)
    session.commit()


def create_club(session: Session, user: User, name: str, description: str, category: ClubCategory) -> Club:
    # FR-06: a proposal waits for an admin in /admin
    ensure_student(user)
    name, description = _clean(name, description)
    club = Club(name=name, description=description, category=category,
                status=ClubStatus.pending, requested_by=user.id)
    session.add(club)
    _flush_unique_name(session)
    # in the service so every route that proposes a club sends it; saved in one commit with the club
    notify(session, user.id, NotificationKind.club_requested,
           f'Your club "{club.name}" was submitted and is waiting for approval.', f"/clubs/{club.id}")
    record(session, user, AuditAction.club_proposed, obj=club)
    session.commit()
    return club


def update_club(session: Session, user: User, club_id: int, name: str, description: str,
                category: ClubCategory) -> Club:
    club = get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    club.name, club.description = _clean(name, description)
    club.category = category
    record(session, user, AuditAction.club_edited, obj=club)
    _commit_unique_name(session)
    return club


def delete_club(session: Session, user: User, club_id: int) -> None:
    club = get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    # the entry keeps the club's name and id after the row is gone
    record(session, user, AuditAction.club_deleted, obj=club)
    session.delete(club)
    session.commit()


def sync_leader_role(session: Session, user: User, granted_by: int) -> None:
    """The club_leader role follows leadership: kept only while the user leads an approved, visible club."""
    session.flush()
    leads = session.scalar(select(Club.id).where(
        Club.leader_id == user.id, Club.status == ClubStatus.approved, Club.is_hidden.is_(False),
    ).limit(1))
    if leads:
        give_leader_role(user, granted_by)
        return
    row = session.get(UserRole, (user.id, Role.club_leader))
    if row is not None:
        user.roles.remove(row)


def transfer_leadership(session: Session, user: User, club_id: int, new_leader_id: int,
                        reason: str | None = None) -> Club:
    """The leader (or an admin) hands the club to one of its members; the old leader stays as a member."""
    club = session.scalar(select(Club).where(Club.id == club_id).with_for_update())
    if club is None:
        raise NotFound("Club not found")
    ensure_club_leader(user, club)
    if club.status != ClubStatus.approved:
        raise Conflict("Only an approved club has a leader to change")
    # a hidden club is not active, so nobody becomes its leader
    if club.is_hidden:
        raise Conflict("Show the club again before changing its leader")
    # an admin replacing the leader writes why; the old leader gets it
    reason = moderation_reason(user, club.leader_id, reason)
    if new_leader_id == club.leader_id:
        raise Conflict("This member already leads the club")
    membership = session.scalar(select(ClubMembership).where(
        ClubMembership.club_id == club.id, ClubMembership.user_id == new_leader_id,
        ClubMembership.status == MembershipStatus.approved,
    ))
    if membership is None:
        raise NotFound("Only a member of this club can become its leader")
    new_leader, old_leader = membership.user, club.leader
    now = datetime.now(UTC)

    # the leader has no membership row, so the rows swap
    session.delete(membership)
    club.leader_id = new_leader.id
    session.add(ClubMembership(club_id=club.id, user_id=old_leader.id, status=MembershipStatus.approved,
                               decided_at=now, decided_by=user.id))
    give_leader_role(new_leader, user.id)
    # the old leader keeps the role only while leading another club
    sync_leader_role(session, old_leader, user.id)

    notify(session, new_leader.id, NotificationKind.role_granted,
           f"You are now the leader of {club.name}.", f"/clubs/{club.id}/manage")
    if reason:
        # an admin made the change, so the old leader hears about it and why
        notify(session, old_leader.id, NotificationKind.role_revoked,
               f"An admin handed {club.name} to {new_leader.full_name}. You stay in the club as a member. "
               f"Reason: {reason}",
               f"/clubs/{club.id}")
    record(session, user, AuditAction.leader_changed, obj=club, user=new_leader, reason=reason)
    session.commit()
    return club


def join_club(session: Session, user: User, club_id: int) -> ClubMembership:
    club = get_open_club(session, club_id)
    if club.leader_id == user.id:
        raise Conflict("You already lead this club")
    ensure_student(user)
    membership = my_membership(session, user, club_id)
    if membership is None:
        membership = ClubMembership(club_id=club_id, user_id=user.id, status=MembershipStatus.pending)
        session.add(membership)
    elif membership.status == MembershipStatus.approved:
        raise Conflict("Already a member")
    else:
        # a rejected student may ask again
        membership.status = MembershipStatus.pending
        membership.requested_at = datetime.now(UTC)
        membership.decided_at = None
        membership.decided_by = None
    session.commit()
    return membership


def leave_club(session: Session, user: User, club_id: int) -> None:
    club = get_club_or_404(session, club_id)
    if club.leader_id == user.id:
        raise Conflict("The club leader cannot leave this club")
    membership = my_membership(session, user, club_id)
    if membership is None:
        raise NotFound("Membership or join request not found")
    session.delete(membership)
    session.commit()


def decide_membership(session: Session, user: User, club_id: int, membership_id: int,
                      decision: MembershipStatus) -> ClubMembership:
    # FR-09: the leader approves or rejects a join request; an admin only watches
    ensure_takes_part(user)
    club = get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    # FOR UPDATE: if the leader clicks twice, the second request sees the new status and gets 409
    membership = session.get(ClubMembership, membership_id, with_for_update=True)
    if membership is None or membership.club_id != club_id:
        raise NotFound("Membership request not found")
    if membership.status != MembershipStatus.pending:
        raise Conflict("Request is not pending")
    membership.status = decision
    membership.decided_at = datetime.now(UTC)
    membership.decided_by = user.id
    kind = (NotificationKind.membership_approved if decision == MembershipStatus.approved
            else NotificationKind.membership_rejected)
    notify(session, membership.user_id, kind,
           f"Your request to join {club.name} has been {decision.value}.", f"/clubs/{club.id}")
    action = AuditAction.member_approved if decision == MembershipStatus.approved else AuditAction.member_rejected
    record(session, user, action, obj=club, user=membership.user)
    session.commit()
    return membership


def remove_member(session: Session, user: User, club_id: int, member_id: int) -> None:
    # FR-10: the leader removes a member; an admin hides the club instead
    ensure_takes_part(user)
    club = get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    if member_id == club.leader_id:
        raise Conflict("Cannot remove the club leader")
    membership = session.scalar(
        select(ClubMembership).where(ClubMembership.club_id == club_id, ClubMembership.user_id == member_id)
    )
    if membership is None:
        raise NotFound("Member not found")
    session.delete(membership)
    notify(session, member_id, NotificationKind.removed_from_club,
           f"You have been removed from {club.name}.", f"/clubs/{club.id}")
    record(session, user, AuditAction.member_removed, obj=club, user=membership.user)
    session.commit()


def list_led_clubs(session: Session, user: User) -> list[Club]:
    member_count = (
        select(func.count())
        .where(ClubMembership.club_id == Club.id, ClubMembership.status == MembershipStatus.approved)
        .correlate(Club)
        .scalar_subquery()
    )
    member_count = case((Club.leader_id.is_not(None), 1), else_=0) + member_count
    stmt = (
        select(Club, member_count)
        .where(Club.leader_id == user.id)
        .order_by(Club.name)
        .options(selectinload(Club.leader))
    )
    return _with_counts(session, user, session.execute(stmt).all())


def list_my_requests(session: Session, user: User) -> list[Club]:
    """Clubs this user proposed that are pending or rejected, newest first.
    An approved one stays until the requester opens its page once."""
    # filtering by requested_by is also the access check
    stmt = (
        select(Club)
        .where(
            Club.requested_by == user.id,
            Club.withdrawn_at.is_(None),
            or_(Club.status != ClubStatus.approved, Club.approval_unseen),
        )
        .order_by(Club.created_at.desc())
    )
    return list(session.scalars(stmt).all())


def mark_approval_seen(session: Session, user: User, club: Club) -> None:
    # first visit by the requester after approval; the club then drops out of list_my_requests
    if club.approval_unseen and club.requested_by == user.id:
        club.approval_unseen = False
        session.commit()


def withdraw_request(session: Session, user: User, club_id: int) -> None:
    """The requester withdraws a rejected proposal, so its name can be used again.
    The row stays for the admin's request history."""
    club = get_club_or_404(session, club_id)
    if club.requested_by != user.id:
        raise Forbidden("You are not the requester of this club")
    if club.status != ClubStatus.rejected:
        raise Conflict("Only a rejected club can be withdrawn")
    if club.withdrawn_at is not None:
        raise Conflict("This club has already been withdrawn")
    club.withdrawn_at = datetime.now(UTC)
    record(session, user, AuditAction.club_withdrawn, obj=club)
    session.commit()
