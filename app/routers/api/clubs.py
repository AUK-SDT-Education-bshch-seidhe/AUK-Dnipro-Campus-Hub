from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import ClubCategory, User
from app.schemas.clubs import ClubOut
from app.services import clubs as service

router = APIRouter(prefix="/api/clubs", tags=["clubs"])


@router.get("", response_model=list[ClubOut])
def list_clubs(
    category: ClubCategory | None = None,
    q: str = "",
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return service.list_clubs(session, user, category, q)


@router.get("/{club_id}", response_model=ClubOut)
def get_club(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return service.get_club(session, user, club_id)
