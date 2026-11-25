from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import ValidationFailed
from app.models import User
from app.schemas.events import EventOut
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


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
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
