from app.errors import Forbidden
from app.models import Club, Event, Role, User


def has_role(user: User, *roles: Role) -> bool:
    return any(r.role in roles for r in user.roles)


def ensure_club_leader(user: User, club: Club) -> None:
    if club.leader_id == user.id or has_role(user, Role.admin):
        return
    raise Forbidden("Only the club leader can do this")


def ensure_can_manage_event(user: User, event: Event) -> None:
    if has_role(user, Role.admin):
        return
    if event.created_by == user.id:
        return
    if event.club is not None and event.club.leader_id == user.id:
        return
    if event.club is None and has_role(user, Role.staff):
        return
    raise Forbidden("You can't manage this event")


def ensure_can_post(user: User, club: Club | None) -> None:
    # no club = campus-wide announcement
    if club is None:
        if has_role(user, Role.staff, Role.admin):
            return
        raise Forbidden("Only staff can post to the whole campus")
    ensure_club_leader(user, club)
