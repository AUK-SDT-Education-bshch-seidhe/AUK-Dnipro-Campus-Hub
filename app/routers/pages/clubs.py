from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import ClubCategory, User
from app.services import clubs as service
from app.services import events as event_service
from app.templating import templates

router = APIRouter(prefix="/clubs", include_in_schema=False)


@router.get("")
def clubs_page(
    request: Request,
    category: ClubCategory | None = None,
    q: str = "",
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    clubs = service.list_clubs(session, user, category, q)
    return templates.TemplateResponse(request, "clubs/list.html", {
        "user": user, "clubs": clubs, "categories": list(ClubCategory), "category": category, "q": q,
    })


@router.get("/{club_id}")
def club_page(request: Request, club_id: int, user: User = Depends(get_current_user),
              session: Session = Depends(get_session)):
    club = service.get_club(session, user, club_id)
    events = event_service.list_events(session, user, club_id=club.id)
    return templates.TemplateResponse(request, "clubs/detail.html", {"user": user, "club": club, "events": events})
