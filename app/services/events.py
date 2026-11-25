from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.errors import NotFound
from app.models import Club, Event, EventRegistration, EventStatus, RegistrationStatus, User


def _count(status: RegistrationStatus):
    return (
        select(func.count())
        .where(EventRegistration.event_id == Event.id, EventRegistration.status == status)
        .correlate(Event)
        .scalar_subquery()
    )


def _visible_events(user: User):
    my_status = (
        select(EventRegistration.status)
        .where(EventRegistration.event_id == Event.id, EventRegistration.user_id == user.id)
        .correlate(Event)
        .scalar_subquery()
    )
    return (
        select(Event, _count(RegistrationStatus.registered), _count(RegistrationStatus.waitlisted), my_status)
        .outerjoin(Club, Event.club_id == Club.id)
        # hidden events, and events of hidden clubs, are not shown
        .where(Event.is_hidden.is_(False), or_(Club.id.is_(None), Club.is_hidden.is_(False)))
        .options(selectinload(Event.club))
    )


def _fill(rows) -> list[Event]:
    events = []
    for event, taken, waiting, mine in rows:
        # extra attributes for EventOut; they are not saved
        event.places_taken = taken
        event.waitlist_count = waiting
        event.my_status = mine
        event.my_waitlist_position = None
        events.append(event)
    return events


def list_events(session: Session, user: User, club_id: int | None = None,
                start: datetime | None = None, end: datetime | None = None) -> list[Event]:
    stmt = (
        _visible_events(user)
        .where(Event.status == EventStatus.published, Event.ends_at >= (start or datetime.now(UTC)))
        .order_by(Event.starts_at)
    )
    if end is not None:
        stmt = stmt.where(Event.starts_at <= end)
    if club_id is not None:
        stmt = stmt.where(Event.club_id == club_id)
    return _fill(session.execute(stmt).all())


def waitlist_position(session: Session, event_id: int, user_id: int) -> int | None:
    # counted, not stored: 1 + the number of people who joined the waitlist before me
    mine = session.scalar(select(EventRegistration.created_at).where(
        EventRegistration.event_id == event_id,
        EventRegistration.user_id == user_id,
        EventRegistration.status == RegistrationStatus.waitlisted,
    ))
    if mine is None:
        return None
    return 1 + session.scalar(select(func.count()).where(
        EventRegistration.event_id == event_id,
        EventRegistration.status == RegistrationStatus.waitlisted,
        EventRegistration.created_at < mine,
    ))


def get_event(session: Session, user: User, event_id: int) -> Event:
    # cancelled events still open, so people can see what happened
    row = session.execute(_visible_events(user).where(Event.id == event_id)).first()
    if row is None:
        raise NotFound("Event not found")
    event = _fill([row])[0]
    event.my_waitlist_position = waitlist_position(session, event.id, user.id)
    return event
