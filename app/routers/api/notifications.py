from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.schemas.notifications import NotificationOut, UnreadCountOut
from app.services import notifications as service

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


@router.get("", response_model=list[NotificationOut])
def my_notifications(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """My notifications, newest first (FR-26)."""
    return service.list_for(session, user)


@router.get("/unread", response_model=UnreadCountOut)
def unread(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return {"unread": service.unread_count(session, user)}


@router.post("/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_read(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    service.mark_all_read(session, user)
