from app.errors import ValidationFailed
from app.models import Announcement, Club, Event, Role, User
from app.permissions import has_role


def author_of(obj: Club | Event | Announcement) -> int | None:
    # who is told when an admin changes or hides it; a club with no leader yet: who asked for it
    if isinstance(obj, Club):
        return obj.leader_id or obj.requested_by
    if isinstance(obj, Event):
        return obj.created_by
    return obj.author_id


def is_moderating(user: User, author_id: int | None) -> bool:
    """An admin changes someone else's content: a reason is needed and the author is told."""
    return has_role(user, Role.admin) and user.id != author_id


def moderation_reason(user: User, author_id: int | None, reason: str | None) -> str | None:
    """The cleaned reason when the user is moderating, None when they change their own content."""
    # own content: a reason sent anyway is ignored
    if not is_moderating(user, author_id):
        return None
    if reason is None or not reason.strip():
        raise ValidationFailed("Write the reason: the author gets it.")
    return reason.strip()
