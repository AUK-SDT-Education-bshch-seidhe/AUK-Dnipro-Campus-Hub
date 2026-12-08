from app.errors import Forbidden
from app.models import Announcement, Club, Event, Role, User


def has_role(user: User, *roles: Role) -> bool:
    return any(r.role in roles for r in user.roles)


def student_role_blocker(user: User) -> str | None:
    """Why the student role can't be taken from this user, or None when it can."""
    if has_role(user, Role.club_leader):
        return "A club leader is a student and keeps this role"
    if not has_role(user, Role.staff, Role.admin):
        return "Only staff and admin accounts can drop the student role"
    return None


def admin_role_blocker(actor: User, user: User, admin_count: int) -> str | None:
    """Why the actor can't take the admin role from this user, or None when they can."""
    if actor.id != user.id:
        return "An admin gives up only their own admin role"
    if admin_count <= 1:
        return "The last admin can't give up the role"
    return None


def ensure_student(user: User) -> None:
    # clubs are for students; staff and admin who dropped the role give them back to an admin
    if not has_role(user, Role.student):
        raise Forbidden("Only students can join or propose clubs")


def ensure_club_leader(user: User, club: Club) -> None:
    if has_role(user, Role.admin):
        return
    # a hidden club is not active: its leader can't manage it until an admin shows it again
    if club.leader_id == user.id and not club.is_hidden:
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


def ensure_can_manage_announcement(user: User, announcement: Announcement) -> None:
    # who may edit an announcement: the same people as for an event
    if has_role(user, Role.admin):
        return
    if announcement.author_id == user.id:
        return
    # a club post: the club's current leader (the club may have a new leader since)
    if announcement.club is not None and announcement.club.leader_id == user.id:
        return
    # a campus-wide post: any staff member
    if announcement.club is None and has_role(user, Role.staff):
        return
    raise Forbidden("You can't manage this announcement")
