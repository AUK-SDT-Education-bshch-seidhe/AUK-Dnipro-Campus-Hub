from app.errors import Forbidden
from app.models import Announcement, Club, Event, Role, User


def has_role(user: User, *roles: Role) -> bool:
    return any(r.role in roles for r in user.roles)


def student_role_blocker(user: User) -> str | None:
    """Why the student role can't be taken from this user, or None when it can."""
    if has_role(user, Role.club_leader):
        return "A club leader is a student and keeps this role"
    if not has_role(user, Role.staff, Role.admin):
        return "Only staff accounts can drop the student role"
    return None


def role_grant_blocker(user: User, role: Role) -> str | None:
    """Why this role can't be given to the user, or None. Only the roles are checked here;
    clubs and events of a future admin are checked by admin_grant_blocker in app/services/admin.py."""
    if role is Role.club_leader:
        return "The club leader role comes with leading a club: approve a club or transfer one"
    if role is Role.owner:
        return "The owner role is passed on by the owner, not given"
    if has_role(user, role):
        return f"User already has the {role} role"
    if has_role(user, Role.admin):
        return "An admin account has no other roles: use a separate account"
    if role is Role.admin and has_role(user, Role.club_leader):
        return "A club leader can't become an admin: the club would have no leader"
    return None


def admin_role_blocker(actor: User, user: User) -> str | None:
    """Why the actor can't take the admin role from this user, or None when they can."""
    # the owner is always an admin, so there is always someone to manage the app
    if has_role(user, Role.owner):
        return "The owner keeps the admin role: make another admin the owner first"
    if actor.id != user.id and not has_role(actor, Role.owner):
        return "Only the owner takes the admin role from another admin"
    return None


def ensure_student(user: User) -> None:
    # clubs are for students; staff and admin who dropped the role give them back to an admin
    if not has_role(user, Role.student):
        raise Forbidden("Only students can join or propose clubs")


def is_participant(user: User) -> bool:
    # an admin only watches and moderates; taking part needs a separate account
    return not has_role(user, Role.admin)


def ensure_takes_part(user: User) -> None:
    if not is_participant(user):
        raise Forbidden("An admin account only moderates: use a separate account to take part")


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
    ensure_takes_part(user)
    # no club = campus-wide announcement
    if club is None:
        if has_role(user, Role.staff):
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
