from itertools import groupby

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.services import events as service
from app.templating import local, templates

router = APIRouter(prefix="/events", include_in_schema=False)


@router.get("")
def events_page(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    events = service.list_events(session, user)
    # one heading per day, in campus time
    days = [(day, list(items)) for day, items in groupby(events, key=lambda e: local(e.starts_at, "%A %d %B"))]
    return templates.TemplateResponse(request, "events/list.html", {"user": user, "days": days})


@router.get("/{event_id}")
def event_page(request: Request, event_id: int, user: User = Depends(get_current_user),
               session: Session = Depends(get_session)):
    event = service.get_event(session, user, event_id)
    return templates.TemplateResponse(request, "events/detail.html", {"user": user, "event": event})


@router.post("/{event_id}/register")
def register(event_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    service.register(session, user, event_id)
    return RedirectResponse(f"/events/{event_id}", status.HTTP_303_SEE_OTHER)


@router.post("/{event_id}/cancel-registration")
def cancel_registration(event_id: int, user: User = Depends(get_current_user),
                        session: Session = Depends(get_session)):
    service.cancel_registration(session, user, event_id)
    return RedirectResponse(f"/events/{event_id}", status.HTTP_303_SEE_OTHER)
