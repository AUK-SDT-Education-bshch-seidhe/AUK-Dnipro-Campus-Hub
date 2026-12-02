from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.errors import NotFound
from app.models import Notification, NotificationKind, User


def notify(session: Session, user_id: int, kind: NotificationKind, message: str, link: str | None = None) -> None:
    # no commit here: the caller saves the decision and the notification together
    notification = Notification(user_id=user_id, kind=kind, message=message, link=link)
    session.add(notification)


def unread_count(session: Session, user: User) -> int:
    stmt = select(func.count()).where(
        Notification.user_id == user.id,
        Notification.is_read.is_(False),
    )
    return session.scalar(stmt)


def list_for(session: Session, user: User, limit: int = 50) -> list[Notification]:
    stmt = (
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt))


def mark_all_read(session: Session, user: User) -> None:
    # one UPDATE for all rows, nothing is loaded into Python
    stmt = (
        update(Notification)
        .where(Notification.user_id == user.id, Notification.is_read.is_(False))
        .values(is_read=True)
    )
    session.execute(stmt)
    session.commit()


def open_notification(session: Session, user: User, notification_id: int) -> str | None:
    notification = session.get(Notification, notification_id)
    # someone else's notification looks the same as a missing one
    if notification is None or notification.user_id != user.id:
        raise NotFound("Notification not found")
    notification.is_read = True
    session.commit()
    return notification.link
