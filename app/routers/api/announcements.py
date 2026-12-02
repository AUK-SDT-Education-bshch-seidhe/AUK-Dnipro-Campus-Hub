from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.schemas.announcements import AnnouncementIn, AnnouncementOut
from app.services import announcements as service

router = APIRouter(prefix="/api/announcements", tags=["announcements"])


@router.get("", response_model=list[AnnouncementOut])
def feed(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return service.feed(session, user)


@router.post("", response_model=AnnouncementOut, status_code=status.HTTP_201_CREATED)
def post_announcement(body: AnnouncementIn, user: User = Depends(get_current_user),
                      session: Session = Depends(get_session)):
    """Staff post campus-wide; a club leader posts to their club (FR-20)."""
    return service.create_announcement(session, user, body.title, body.body, body.club_id, body.is_pinned)
