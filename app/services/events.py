from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.errors import Conflict, NotFound, ValidationFailed
from app.models import Club, Event, EventRegistration, EventStatus, NotificationKind, RegistrationStatus, User
from app.services.notifications import notify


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


def _lock_event(session: Session, event_id: int) -> Event:
    # two sign-ups for the same event wait for each other, so the last place isn't given twice
    event = session.scalar(select(Event).where(Event.id == event_id).with_for_update())
    if event is None or event.is_hidden or (event.club is not None and event.club.is_hidden):
        raise NotFound("Event not found")
    return event


def _my_registration(session: Session, event_id: int, user_id: int) -> EventRegistration | None:
    return session.scalar(select(EventRegistration).where(
        EventRegistration.event_id == event_id, EventRegistration.user_id == user_id,
    ))


def _count_registered(session: Session, event_id: int) -> int:
    return session.scalar(select(func.count()).where(
        EventRegistration.event_id == event_id, EventRegistration.status == RegistrationStatus.registered,
    ))


def _first_waitlisted(session: Session, event_id: int) -> EventRegistration | None:
    # id breaks ties when two rows have the same created_at
    return session.scalar(
        select(EventRegistration)
        .where(EventRegistration.event_id == event_id, EventRegistration.status == RegistrationStatus.waitlisted)
        .order_by(EventRegistration.created_at, EventRegistration.id)
        .limit(1)
    )


def register(session: Session, user: User, event_id: int) -> EventRegistration:
    # FR-14: a place if there is one, otherwise the waitlist
    event = _lock_event(session, event_id)

    if event.status == EventStatus.cancelled:
        raise Conflict("Event is cancelled")
    if event.registration_deadline < datetime.now(UTC):
        raise ValidationFailed("Registration deadline has passed")

    registration = _my_registration(session, event.id, user.id)

    if registration is not None and registration.status != RegistrationStatus.cancelled:
        raise Conflict("You are already registered for this event")

    status = (RegistrationStatus.registered if _count_registered(session, event.id) < event.capacity
              else RegistrationStatus.waitlisted)

    if registration is None:
        registration = EventRegistration(event_id=event.id, user_id=user.id, status=status)
        session.add(registration)
    else:
        # registering again after cancelling: back to the end of the queue
        registration.status = status
        registration.created_at = datetime.now(UTC)
    session.commit()
    return registration


def cancel_registration(session: Session, user: User, event_id: int) -> None:
    # FR-15: cancelling a place gives it to the first student on the waitlist
    event = _lock_event(session, event_id)
    registration = _my_registration(session, event.id, user.id)
    if registration is None or registration.status == RegistrationStatus.cancelled:
        raise NotFound("You are not registered for this event")
    if event.starts_at <= datetime.now(UTC):
        raise ValidationFailed("The event has already started")

    had_place = registration.status == RegistrationStatus.registered
    registration.status = RegistrationStatus.cancelled

    if had_place:
        first_waitlisted = _first_waitlisted(session, event.id)
        if first_waitlisted is not None:
            first_waitlisted.status = RegistrationStatus.registered
            notify(session, first_waitlisted.user_id, NotificationKind.waitlist_promoted,
                   f'A place opened up: you are now registered for "{event.title}".', f"/events/{event.id}")
    session.commit()
