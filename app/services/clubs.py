from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.errors import NotFound
from app.models import Club, ClubCategory, ClubMembership, ClubStatus, MembershipStatus, User


def _visible_clubs():
    # students only see approved clubs an admin hasn't hidden
    member_count = (
        select(func.count())
        .where(ClubMembership.club_id == Club.id, ClubMembership.status == MembershipStatus.approved)
        .correlate(Club)
        .scalar_subquery()
    )
    return (
        select(Club, member_count)
        .where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False))
        .options(selectinload(Club.leader))
    )


def _with_counts(session: Session, user: User, rows) -> list[Club]:
    clubs = []
    mine = dict(session.execute(
        select(ClubMembership.club_id, ClubMembership.status).where(ClubMembership.user_id == user.id)
    ).all())
    for club, count in rows:
        # extra attributes for ClubOut; they are not saved
        club.member_count = count
        club.my_membership = mine.get(club.id)
        clubs.append(club)
    return clubs


def list_clubs(session: Session, user: User, category: ClubCategory | None = None, q: str = "") -> list[Club]:
    stmt = _visible_clubs().order_by(Club.name)
    if category:
        stmt = stmt.where(Club.category == category)
    if q.strip():
        stmt = stmt.where(Club.name.ilike(f"%{q.strip()}%"))
    return _with_counts(session, user, session.execute(stmt).all())


def get_club(session: Session, user: User, club_id: int) -> Club:
    row = session.execute(_visible_clubs().where(Club.id == club_id)).first()
    if row is None:
        raise NotFound("Club not found")
    return _with_counts(session, user, [row])[0]
