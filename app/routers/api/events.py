from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import ValidationFailed
from app.models import User
from app.schemas.common import PersonOut
from app.schemas.events import EventCreate, EventOut, EventUpdate, RegistrationOut
from app.services import events as service

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=list[EventOut])
def list_events(
    club_id: int | None = None,
    start: datetime | None = Query(None, alias="from", description="default: now"),
    end: datetime | None = Query(None, alias="to"),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if start and end and end < start:
        raise ValidationFailed("'to' must be after 'from'")
    return service.list_events(session, user, club_id, start, end)


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(data: EventCreate, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Club leader for their club, staff for an official event (FR-11, FR-12)."""
    event = service.create_event(session, user, data)
    return service.get_event(session, user, event.id)


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return service.get_event(session, user, event_id)


@router.put("/{event_id}", response_model=EventOut)
def update_event(event_id: int, data: EventUpdate, user: User = Depends(get_current_user),
                 session: Session = Depends(get_session)):
    """Organizer edits the whole event (every field is sent; the club can't change).
    More places move people up from the waitlist; a new time, place or deadline notifies everyone going."""
    service.update_event(session, user, event_id, data)
    return service.get_event(session, user, event_id)


@router.post("/{event_id}/registration", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def register(event_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Take a place, or join the waitlist when the event is full (FR-14)."""
    service.register(session, user, event_id)
    return service.get_event(session, user, event_id)


@router.delete("/{event_id}/registration", status_code=status.HTTP_204_NO_CONTENT)
def cancel_registration(event_id: int, user: User = Depends(get_current_user),
                        session: Session = Depends(get_session)):
    """Cancel; the first student on the waitlist gets the place (FR-15)."""
    service.cancel_registration(session, user, event_id)


@router.post("/{event_id}/cancel", response_model=EventOut)
def cancel_event(event_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Organizer cancels the event; everyone registered is notified (FR-16)."""
    event = service.cancel_event(session, user, event_id)
    return service.get_event(session, user, event.id)


@router.get("/{event_id}/registrations", response_model=list[RegistrationOut])
def list_registrations(event_id: int, user: User = Depends(get_current_user),
                       session: Session = Depends(get_session)):
    """Who is going, then the waitlist in order; organizer only (FR-16)."""
    registered, waitlisted = service.attendees(session, user, event_id)
    rows = [
        RegistrationOut(user=PersonOut.model_validate(r.user), status=r.status, created_at=r.created_at)
        for r in registered
    ]
    rows += [
        RegistrationOut(user=PersonOut.model_validate(r.user), status=r.status, created_at=r.created_at,
                        waitlist_position=position)
        for position, r in enumerate(waitlisted, start=1)
    ]
    return rows
