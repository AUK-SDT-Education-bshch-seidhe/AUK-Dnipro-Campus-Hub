from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.errors import Conflict, Forbidden, NotFound, ValidationFailed
from app.models import (AuditAction, Club, ClubStatus, Event, EventRegistration, EventStatus, NotificationKind,
                        RegistrationStatus, Role, User)
from app.permissions import ensure_can_manage_event, ensure_club_leader, ensure_takes_part, has_role
from app.schemas.events import EventCreate, EventUpdate
from app.services.audit import record
from app.services.moderation import moderation_reason
from app.services.notifications import notify
from app.templating import local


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


def _count_waitlisted(session: Session, event_id: int) -> int:
    return session.scalar(select(func.count()).where(
        EventRegistration.event_id == event_id, EventRegistration.status == RegistrationStatus.waitlisted,
    ))


def has_room(event: Event, registered: int) -> bool:
    # no limit: always room
    return event.capacity is None or registered < event.capacity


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
    ensure_takes_part(user)
    event = _lock_event(session, event_id)

    if event.status == EventStatus.cancelled:
        raise Conflict("Event is cancelled")
    if event.registration_deadline < datetime.now(UTC):
        raise ValidationFailed("Registration deadline has passed")

    registration = _my_registration(session, event.id, user.id)

    if registration is not None and registration.status != RegistrationStatus.cancelled:
        raise Conflict("You are already registered for this event")

    status = (RegistrationStatus.registered if has_room(event, _count_registered(session, event.id))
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
        promote_from_waitlist(session, event)
    session.commit()


def promote_from_waitlist(session: Session, event: Event) -> None:
    # a place opened up: the first student on the waitlist gets it (no commit, the caller commits)
    first_waitlisted = _first_waitlisted(session, event.id)
    if first_waitlisted is not None:
        first_waitlisted.status = RegistrationStatus.registered
        notify(session, first_waitlisted.user_id, NotificationKind.waitlist_promoted,
               f'A place opened up: you are now registered for "{event.title}".', f"/events/{event.id}")


def can_create_events(user: User) -> bool:
    # an admin edits and cancels events, but doesn't create them
    return has_role(user, Role.club_leader, Role.staff) and not has_role(user, Role.admin)


def can_manage(user: User, event: Event) -> bool:
    # for the page: show the "Manage event" link or not
    try:
        ensure_can_manage_event(user, event)
    except Forbidden:
        return False
    return True


def creatable_clubs(session: Session, user: User) -> list[Club]:
    # clubs this user may create events for: the ones they lead
    stmt = select(Club).where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False),
                              Club.leader_id == user.id).order_by(Club.name)
    return list(session.scalars(stmt))


def _campus(value: datetime) -> datetime:
    # the form sends a time without a zone; it means campus time
    if value.tzinfo is None:
        return value.replace(tzinfo=ZoneInfo(settings.campus_timezone))
    return value


def _checked_times(data: EventUpdate) -> tuple[datetime, datetime, datetime]:
    # the same rules for a new event and an edited one
    starts_at = _campus(data.starts_at)
    ends_at = _campus(data.ends_at)
    deadline = _campus(data.registration_deadline)
    if starts_at <= datetime.now(UTC):
        raise ValidationFailed("The event must start in the future")
    if ends_at <= starts_at:
        raise ValidationFailed("The event must end after it starts")
    if deadline > starts_at:
        raise ValidationFailed("Registration must close before the event starts")
    return starts_at, ends_at, deadline


def _people_going(session: Session, event_id: int) -> list[int]:
    # ids of everyone registered or on the waitlist
    return list(session.scalars(select(EventRegistration.user_id).where(
        EventRegistration.event_id == event_id,
        EventRegistration.status.in_([RegistrationStatus.registered, RegistrationStatus.waitlisted]),
    )))


def create_event(session: Session, user: User, data: EventCreate) -> Event:
    # FR-11: a leader creates an event for their club, staff an official one;
    # FR-12: it is published straight away
    ensure_takes_part(user)
    if data.club_id is not None:
        club = session.get(Club, data.club_id)
        if club is None or club.status != ClubStatus.approved or club.is_hidden:
            raise NotFound("Club not found")
        ensure_club_leader(user, club)
    elif not has_role(user, Role.staff):
        raise Forbidden("Only staff can create campus-wide events")

    starts_at, ends_at, deadline = _checked_times(data)
    event = Event(
        club_id=data.club_id,
        created_by=user.id,
        title=data.title,
        description=data.description,
        location=data.location,
        starts_at=starts_at,
        ends_at=ends_at,
        registration_deadline=deadline,
        capacity=data.capacity,
        status=EventStatus.published,
    )
    session.add(event)
    record(session, user, AuditAction.event_created, obj=event)
    session.commit()
    return event


def cancel_event(session: Session, user: User, event_id: int) -> Event:
    # FR-16: the organizer cancels; everyone registered or waiting is told
    event = _lock_event(session, event_id)
    ensure_can_manage_event(user, event)
    if event.status == EventStatus.cancelled:
        raise Conflict("This event is already cancelled")
    event.status = EventStatus.cancelled
    for user_id in _people_going(session, event.id):
        notify(session, user_id, NotificationKind.event_cancelled,
               f'"{event.title}" was cancelled by the organizer.', f"/events/{event.id}")
    record(session, user, AuditAction.event_cancelled, obj=event)
    session.commit()
    return event


def update_event(session: Session, user: User, event_id: int, data: EventUpdate) -> Event:
    # the organizer fixes or moves the event; the club (organizer) stays the same
    event = _lock_event(session, event_id)
    ensure_can_manage_event(user, event)
    if event.status == EventStatus.cancelled:
        raise Conflict("A cancelled event can't be edited")
    if event.starts_at <= datetime.now(UTC):
        raise ValidationFailed("The event has already started")
    starts_at, ends_at, deadline = _checked_times(data)
    reason = moderation_reason(user, event.created_by, data.reason)
    registered = _count_registered(session, event.id)

    # people who already have a place keep it
    if data.capacity is not None and data.capacity < registered:
        raise ValidationFailed(f"Capacity can't be less than the {registered} people already registered")

    # what the people going must hear about (aware datetimes compare by the moment, campus time vs UTC is fine);
    # title, description and capacity changes are not news for them
    moved = (starts_at, ends_at, deadline, data.location) != (event.starts_at, event.ends_at,
                                                              event.registration_deadline, event.location)

    # places the change opens: the whole waitlist when the limit is removed, the difference when it grows
    # (an event with no limit has no waitlist, so setting a limit opens nothing)
    free = 0
    if data.capacity is None:
        free = _count_waitlisted(session, event.id)
    elif event.capacity is not None and data.capacity > event.capacity:
        free = data.capacity - event.capacity

    event.title = data.title
    event.description = data.description
    event.location = data.location
    event.starts_at = starts_at
    event.ends_at = ends_at
    event.registration_deadline = deadline
    event.capacity = data.capacity
    event.edited_at = datetime.now(UTC)

    # the waitlist moves up into the new places (nothing happens when it is empty)
    for _ in range(free):
        promote_from_waitlist(session, event)

    if moved:
        for user_id in _people_going(session, event.id):
            notify(session, user_id, NotificationKind.event_changed,
                   f'"{event.title}" changed: now {local(event.starts_at)} at {event.location}.',
                   f"/events/{event.id}")
    if reason:
        notify(session, event.created_by, NotificationKind.content_edited,
               f'An admin edited your event "{event.title}". Reason: {reason}', f"/events/{event.id}")
    record(session, user, AuditAction.event_edited, obj=event, reason=reason)
    session.commit()
    return event


def attendees(session: Session, user: User, event_id: int) -> tuple[list[EventRegistration], list[EventRegistration]]:
    # FR-16: the organizer sees who is going and the waitlist in order
    event = session.get(Event, event_id)
    if event is None:
        raise NotFound("Event not found")
    ensure_can_manage_event(user, event)
    rows = session.scalars(
        select(EventRegistration)
        .where(
            EventRegistration.event_id == event_id,
            EventRegistration.status.in_([RegistrationStatus.registered, RegistrationStatus.waitlisted]),
        )
        .options(selectinload(EventRegistration.user))
        .order_by(EventRegistration.created_at, EventRegistration.id)
    ).all()
    registered = [r for r in rows if r.status == RegistrationStatus.registered]
    waitlisted = [r for r in rows if r.status == RegistrationStatus.waitlisted]
    return registered, waitlisted
