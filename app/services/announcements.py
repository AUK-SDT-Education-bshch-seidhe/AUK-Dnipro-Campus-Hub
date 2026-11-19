from sqlalchemy import Select, or_, select
from sqlalchemy.orm import Session, selectinload

from app.models import Announcement, Club, ClubMembership, MembershipStatus, User


def visible_to(user: User) -> Select:
    # FR-21: campus-wide posts + posts of clubs I'm a member of or lead
    my_clubs = select(ClubMembership.club_id).where(
        ClubMembership.user_id == user.id, ClubMembership.status == MembershipStatus.approved
    ).union(select(Club.id).where(Club.leader_id == user.id))
    return (
        select(Announcement)
        .outerjoin(Club, Announcement.club_id == Club.id)
        .where(
            Announcement.is_hidden.is_(False),
            or_(Announcement.club_id.is_(None), Announcement.club_id.in_(my_clubs)),
            or_(Club.id.is_(None), Club.is_hidden.is_(False)),
        )
        .options(selectinload(Announcement.author), selectinload(Announcement.club))
    )


def feed(session: Session, user: User, limit: int = 50) -> list[Announcement]:
    stmt = visible_to(user).order_by(Announcement.is_pinned.desc(), Announcement.published_at.desc()).limit(limit)
    return list(session.scalars(stmt))
