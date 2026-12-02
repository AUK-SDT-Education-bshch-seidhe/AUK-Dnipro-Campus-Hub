from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.services import notifications as service
from app.templating import templates

router = APIRouter(prefix="/notifications", include_in_schema=False)


@router.get("")
def notifications_page(request: Request, user: User = Depends(get_current_user),
                       session: Session = Depends(get_session)):
    return templates.TemplateResponse(request, "notifications.html", {
        "user": user, "notifications": service.list_for(session, user),
    })


@router.post("/read")
def mark_all_read(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    service.mark_all_read(session, user)
    return RedirectResponse("/notifications", status.HTTP_303_SEE_OTHER)


@router.post("/{notification_id}/open")
def open_notification(notification_id: int, user: User = Depends(get_current_user),
                      session: Session = Depends(get_session)):
    link = service.open_notification(session, user, notification_id)
    return RedirectResponse(link or "/notifications", status.HTTP_303_SEE_OTHER)


# loaded by htmx into the header on every page, so pages don't each count notifications
@router.get("/badge")
def badge(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return templates.TemplateResponse(request, "_notification_badge.html", {
        "unread": service.unread_count(session, user),
    })
