"""Deleting an account: the owner's personal data goes, the things they posted stay.

The users row is kept as "Deleted user": events, announcements and club requests point to their
author with ON DELETE RESTRICT, and a club's history shouldn't lose its posts.
"""
import secrets
from datetime import UTC, datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.errors import Conflict
from app.models import (Club, ClubMembership, ClubStatus, Event, EventRegistration, EventStatus, Notification,
                        PasswordResetToken, RegistrationStatus, Role, TimetableEntry, User, UserRole)
from app.permissions import has_role
from app.security import hash_password
from app.services.events import promote_from_waitlist

DELETED_NAME = "Deleted user"


def led_clubs(session: Session, user: User) -> list[Club]:
    return list(session.scalars(select(Club).where(Club.leader_id == user.id).order_by(Club.name)))


def is_last_admin(session: Session, user: User) -> bool:
    if not has_role(user, Role.admin):
        return False
    others = session.scalar(
        select(func.count()).select_from(UserRole)
        .join(User, User.id == UserRole.user_id)
        .where(UserRole.role == Role.admin, UserRole.user_id != user.id, User.deleted_at.is_(None))
    )
    return others == 0


def deletion_blockers(session: Session, user: User) -> list[str]:
    """Reasons the account can't be deleted yet; empty when it can."""
    reasons = [
        f"You lead {club.name}. Hand the club to another member or delete it first."
        for club in led_clubs(session, user)
    ]
    if is_last_admin(session, user):
        reasons.append("You are the only admin. Make someone else an admin first.")
    return reasons


def _free_places(session: Session, user: User) -> None:
    # the user's places at upcoming events go to the waitlist, as if they cancelled
    now = datetime.now(UTC)
    upcoming = session.scalars(
        select(Event)
        .join(EventRegistration, EventRegistration.event_id == Event.id)
        .where(
            EventRegistration.user_id == user.id,
            EventRegistration.status == RegistrationStatus.registered,
            Event.status == EventStatus.published,
            Event.starts_at > now,
        )
        .order_by(Event.id)
        .with_for_update(of=Event)
    ).all()
    for event in upcoming:
        registration = session.scalar(select(EventRegistration).where(
            EventRegistration.event_id == event.id, EventRegistration.user_id == user.id,
        ))
        registration.status = RegistrationStatus.cancelled
        promote_from_waitlist(session, event)
    session.execute(delete(EventRegistration).where(EventRegistration.user_id == user.id))


def _close_club_requests(session: Session, user: User, now: datetime) -> None:
    # nobody is left to answer about a proposal, so it leaves the queue but stays in the admin history
    requests = session.scalars(select(Club).where(
        Club.requested_by == user.id, Club.status != ClubStatus.approved, Club.withdrawn_at.is_(None),
    ))
    for club in requests:
        if club.status == ClubStatus.pending:
            club.status = ClubStatus.rejected
            club.rejection_reason = "The requester deleted their account."
            club.reviewed_at = now
        club.withdrawn_at = now


def delete_account(session: Session, user: User) -> None:
    """Remove the user's personal data and keep the row as "Deleted user". Raises Conflict when blocked."""
    reasons = deletion_blockers(session, user)
    if reasons:
        raise Conflict(" ".join(reasons))
    now = datetime.now(UTC)

    _free_places(session, user)
    _close_club_requests(session, user, now)
    for model in (ClubMembership, TimetableEntry, Notification, PasswordResetToken, UserRole):
        session.execute(delete(model).where(model.user_id == user.id))

    user.full_name = DELETED_NAME
    # .invalid is a reserved domain, and the id keeps the address unique
    user.email = f"deleted-{user.id}@deleted.invalid"
    # nobody knows this password, so nobody can log in
    user.password_hash = hash_password(secrets.token_urlsafe(32))
    user.program = None
    user.year_of_study = None
    user.email_verified_at = None
    user.deleted_at = now
    session.commit()
    session.expire(user, ["roles"])
