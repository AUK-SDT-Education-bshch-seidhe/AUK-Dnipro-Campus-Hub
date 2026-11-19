from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user, get_optional_user
from app.models import Announcement, Club, ClubStatus, User

from app.templating import templates

router = APIRouter(include_in_schema=False)


def visible_announcements():
    return (
        select(Announcement)
        .join(User, Announcement.author_id == User.id)
        .where(Announcement.is_hidden.is_(False))
    )


@router.get("/announcements")
@router.get("/announcements/all")
def announcements_page(
    request: Request,
    search: str = "",
    club_id: int | None = None,
    session: Session = Depends(get_session),
    user: User | None = Depends(get_optional_user),
):
    stmt = visible_announcements().outerjoin(Club, Announcement.club_id == Club.id).where(
        or_(Announcement.club_id.is_(None), (Club.status == ClubStatus.approved) & Club.is_hidden.is_(False))
    )
    search = search.strip()
    if search:
        pattern = f"%{search}%"
        stmt = stmt.where(or_(Announcement.title.ilike(pattern), Announcement.body.ilike(pattern)))
    
    stmt.where(Announcement.club_id.is_(club_id))

    announcements = session.scalars(
        stmt.order_by(Announcement.is_pinned.desc(), Announcement.published_at.desc(), Announcement.id.desc())
    ).all()
    clubs = session.scalars(
        select(Club)
        .where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False))
        .order_by(Club.name)
    ).all()
    return templates.TemplateResponse(
        request,
        "announcements.html",
        {"announcements": announcements, "clubs": clubs, "search": search, "club_id": club_id, "user": user},
    )


@router.get("/announcements/last")
@router.get("/announcements/latest")
def last_announcements_page(
    request: Request,
    club_id: int | None = None,
    session: Session = Depends(get_session),
    user: User | None = Depends(get_optional_user),
):
    stmt = visible_announcements().outerjoin(Club, Announcement.club_id == Club.id).where(
        or_(Announcement.club_id.is_(None), (Club.status == ClubStatus.approved) & Club.is_hidden.is_(False))
    )
    stmt.where(Announcement.club_id.is_(club_id))

    announcements = session.scalars(
        stmt.order_by(Announcement.is_pinned.desc(), Announcement.published_at.desc(), Announcement.id.desc()).limit(6)
    ).all()
    clubs = session.scalars(
        select(Club)
        .where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False))
        .order_by(Club.name)
    ).all()
    return templates.TemplateResponse(
        request,
        "last_announcements.html",
        {"announcements": announcements, "clubs": clubs, "club_id": club_id, "user": user},
    )


@router.get("/announcements/{announcement_id}")
def announcement_detail_page(
    request: Request,
    announcement_id: int,
    session: Session = Depends(get_session),
    user: User | None = Depends(get_optional_user),
):
    announcement = session.get(Announcement, announcement_id)
    if announcement is None or announcement.is_hidden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Announcement not found")
    if announcement.club_id is not None:
        club = session.get(Club, announcement.club_id)
        if club is None or club.status != ClubStatus.approved or club.is_hidden:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Announcement not found")

    related = []
    if announcement.club_id is not None:
        related_stmt = (
            visible_announcements()
            .where(Announcement.club_id == announcement.club_id, Announcement.id != announcement.id)
            .order_by(Announcement.published_at.desc(), Announcement.id.desc())
            .limit(3)
        )
        related = session.scalars(related_stmt).all()

    return templates.TemplateResponse(
        request,
        "announcement.html",
        {"announcement": announcement, "related": related, "user": user},
    )

