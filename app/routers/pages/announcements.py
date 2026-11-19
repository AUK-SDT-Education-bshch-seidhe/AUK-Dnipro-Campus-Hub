from fastapi import APIRouter, Depends, Request
from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import NotFound
from app.models import Announcement, Club, ClubStatus, User
from app.services.announcements import visible_to
from app.templating import templates

router = APIRouter(include_in_schema=False)

NEWEST_FIRST = (Announcement.is_pinned.desc(), Announcement.published_at.desc(), Announcement.id.desc())


def by_source(stmt: Select, club_id: str) -> Select:
    # club_id from the filter: "" = all, "campus" = campus-wide, a number = that club
    if club_id == "campus":
        return stmt.where(Announcement.club_id.is_(None))
    if club_id.isdigit():
        return stmt.where(Announcement.club_id == int(club_id))
    return stmt


def open_clubs(session: Session) -> list[Club]:
    return list(session.scalars(
        select(Club).where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False)).order_by(Club.name)
    ))


@router.get("/announcements")
@router.get("/announcements/all")
def announcements_page(
    request: Request,
    search: str = "",
    club_id: str = "",
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    stmt = by_source(visible_to(user), club_id)
    search = search.strip()
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(or_(Announcement.title.ilike(pattern), Announcement.body.ilike(pattern)))
    announcements = session.scalars(stmt.order_by(*NEWEST_FIRST)).all()
    return templates.TemplateResponse(request, "announcements.html", {
        "announcements": announcements, "clubs": open_clubs(session), "search": search,
        "club_id": club_id, "user": user,
    })


@router.get("/announcements/last")
@router.get("/announcements/latest")
def last_announcements_page(
    request: Request,
    club_id: str = "",
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    stmt = by_source(visible_to(user), club_id)
    announcements = session.scalars(stmt.order_by(*NEWEST_FIRST).limit(6)).all()
    return templates.TemplateResponse(request, "last_announcements.html", {
        "announcements": announcements, "clubs": open_clubs(session), "club_id": club_id, "user": user,
    })


@router.get("/announcements/{announcement_id}")
def announcement_detail_page(
    request: Request,
    announcement_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    # the same rule as the feed: a club post only for that club's members
    announcement = session.scalar(visible_to(user).where(Announcement.id == announcement_id))
    if announcement is None:
        raise NotFound("Announcement not found")

    related = []
    if announcement.club_id is not None:
        related = session.scalars(
            visible_to(user)
            .where(Announcement.club_id == announcement.club_id, Announcement.id != announcement.id)
            .order_by(Announcement.published_at.desc(), Announcement.id.desc())
            .limit(3)
        ).all()

    return templates.TemplateResponse(request, "announcement.html", {
        "announcement": announcement, "related": related, "user": user,
    })
