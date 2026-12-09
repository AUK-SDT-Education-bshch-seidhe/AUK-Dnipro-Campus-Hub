from datetime import datetime

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import Conflict, Forbidden, ValidationFailed
from app.models import Role, User
from app.permissions import ensure_can_manage_event, has_role, is_participant
from app.schemas.events import EventCreate, EventUpdate
from app.services import events as service
from app.services import reports as report_service
from app.services.moderation import is_moderating
from app.templating import local, templates

router = APIRouter(prefix="/events", include_in_schema=False)

EMPTY_FORM = {
    "title": "", "description": "", "location": "", "starts_at": "", "ends_at": "",
    "registration_deadline": "", "capacity": "", "club_id": "",
}


# only a shortcut for the form page: create_event checks the club and role again
def creator(user: User = Depends(get_current_user)) -> User:
    if not service.can_create_events(user):
        raise Forbidden("Only club leaders and staff can create events")
    return user


def _when(value: str, label: str) -> datetime:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{label} must be a date and time")


def _form_page(request: Request, user: User, session: Session, values: dict, errors: list[str],
               status_code: int = 200, event=None):
    # event=None: the create form; an event: the edit form for it
    return templates.TemplateResponse(request, "events/form.html", {
        "user": user,
        "form": values,
        "errors": errors,
        "event": event,
        # an admin editing someone else's event writes a reason for the author
        "moderating": event is not None and is_moderating(user, event.created_by),
        "clubs": service.creatable_clubs(session, user),
        "can_post_official": has_role(user, Role.staff, Role.admin),
    }, status_code=status_code)


def _form_data(values: dict) -> EventUpdate:
    # raises ValidationError or ValueError with a message for the form
    return EventUpdate(
        title=values["title"].strip(),
        description=values["description"].strip(),
        location=values["location"].strip(),
        starts_at=_when(values["starts_at"], "Start"),
        ends_at=_when(values["ends_at"], "End"),
        registration_deadline=_when(values["registration_deadline"], "Registration deadline"),
        # an empty field: no seat limit
        capacity=values["capacity"].strip() or None,
        reason=values.get("reason") or None,
    )


def _form_values(event) -> dict:
    # the event as the form shows it: campus time in the datetime-local format
    when = "%Y-%m-%dT%H:%M"
    return {
        "title": event.title, "description": event.description, "location": event.location,
        "starts_at": local(event.starts_at, when), "ends_at": local(event.ends_at, when),
        "registration_deadline": local(event.registration_deadline, when),
        "capacity": "" if event.capacity is None else str(event.capacity), "club_id": str(event.club_id or ""),
    }


def _messages(exc: ValidationError) -> list[str]:
    return [f"{str(error['loc'][-1]).replace('_', ' ').capitalize()}: {error['msg'].removeprefix('Value error, ')}"
            for error in exc.errors()]


@router.get("")
def events_page(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    events = service.list_events(session, user)
    return templates.TemplateResponse(request, "events/list.html", {
        "user": user,
        "events": events,
        "organized": {event.id for event in events if service.can_manage(user, event)},
        "can_create": service.can_create_events(user),
    })


@router.get("/new")
def new_event_page(request: Request, club_id: str = "", user: User = Depends(creator),
                   session: Session = Depends(get_session)):
    # ?club_id= preselects the club when the leader comes from the club's manage page
    return _form_page(request, user, session, {**EMPTY_FORM, "club_id": club_id}, [])


@router.post("/new")
def create_event_submit(
    request: Request,
    title: str = Form(""),
    description: str = Form(""),
    location: str = Form(""),
    starts_at: str = Form(""),
    ends_at: str = Form(""),
    registration_deadline: str = Form(""),
    capacity: str = Form(""),
    club_id: str = Form(""),
    user: User = Depends(creator),
    session: Session = Depends(get_session),
):
    values = {
        "title": title, "description": description, "location": location, "starts_at": starts_at,
        "ends_at": ends_at, "registration_deadline": registration_deadline, "capacity": capacity,
        "club_id": club_id,
    }
    try:
        data = EventCreate(**_form_data(values).model_dump(exclude={"reason"}), club_id=int(club_id) if club_id else None)
    except ValidationError as exc:
        return _form_page(request, user, session, values, _messages(exc), 422)
    except ValueError as exc:
        return _form_page(request, user, session, values, [str(exc)], 422)

    try:
        event = service.create_event(session, user, data)
    except ValidationFailed as exc:
        return _form_page(request, user, session, values, [exc.detail], 422)
    return RedirectResponse(f"/events/{event.id}", status_code=303)


@router.get("/{event_id}/manage")
def manage_event_page(request: Request, event_id: int, user: User = Depends(get_current_user),
                      session: Session = Depends(get_session)):
    event = service.get_event(session, user, event_id)
    registered, waitlisted = service.attendees(session, user, event_id)
    return templates.TemplateResponse(request, "events/manage.html", {
        "user": user,
        "event": event,
        "registered": registered,
        "waitlisted": waitlisted,
        "can_manage": True,
    })


@router.get("/{event_id}/edit")
def edit_event_page(request: Request, event_id: int, user: User = Depends(get_current_user),
                    session: Session = Depends(get_session)):
    event = service.get_event(session, user, event_id)
    ensure_can_manage_event(user, event)
    return _form_page(request, user, session, _form_values(event), [], event=event)


@router.post("/{event_id}/edit")
def edit_event_submit(
    request: Request,
    event_id: int,
    title: str = Form(""),
    description: str = Form(""),
    location: str = Form(""),
    starts_at: str = Form(""),
    ends_at: str = Form(""),
    registration_deadline: str = Form(""),
    capacity: str = Form(""),
    reason: str = Form(""),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    event = service.get_event(session, user, event_id)
    ensure_can_manage_event(user, event)
    values = {
        "title": title, "description": description, "location": location, "starts_at": starts_at,
        "ends_at": ends_at, "registration_deadline": registration_deadline, "capacity": capacity,
        "club_id": str(event.club_id or ""), "reason": reason,
    }
    try:
        service.update_event(session, user, event_id, _form_data(values))
    except ValidationError as exc:
        return _form_page(request, user, session, values, _messages(exc), 422, event=event)
    except ValueError as exc:
        return _form_page(request, user, session, values, [str(exc)], 422, event=event)
    except (ValidationFailed, Conflict) as exc:
        return _form_page(request, user, session, values, [exc.detail], 422, event=event)
    return RedirectResponse(f"/events/{event_id}", status_code=303)


@router.post("/{event_id}/cancel")
def cancel_event_submit(event_id: int, confirm: str = Form(""), user: User = Depends(get_current_user),
                        session: Session = Depends(get_session)):
    event = service.get_event(session, user, event_id)
    ensure_can_manage_event(user, event)
    # the dialog checks this too; the server decides, in case the page was bypassed
    if confirm.strip() != event.title.strip():
        raise ValidationFailed(f"To confirm, type the event title exactly: {event.title}")
    service.cancel_event(session, user, event_id)
    return RedirectResponse(f"/events/{event_id}", status_code=303)


@router.get("/{event_id}")
def event_page(request: Request, event_id: int, user: User = Depends(get_current_user),
               session: Session = Depends(get_session)):
    event = service.get_event(session, user, event_id)
    can_manage = service.can_manage(user, event)
    registered, waitlisted = service.attendees(session, user, event_id) if can_manage else ([], [])
    return templates.TemplateResponse(request, "events/detail.html", {
        "user": user,
        "event": event,
        "can_manage": can_manage,
        "can_register": is_participant(user),
        "can_report": report_service.can_report(user, event),
        "registered": registered,
        "waitlisted": waitlisted,
    })


@router.post("/{event_id}/register")
def register(event_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    service.register(session, user, event_id)
    return RedirectResponse(f"/events/{event_id}", status.HTTP_303_SEE_OTHER)


@router.post("/{event_id}/cancel-registration")
def cancel_registration(event_id: int, user: User = Depends(get_current_user),
                        session: Session = Depends(get_session)):
    service.cancel_registration(session, user, event_id)
    return RedirectResponse(f"/events/{event_id}", status.HTTP_303_SEE_OTHER)
