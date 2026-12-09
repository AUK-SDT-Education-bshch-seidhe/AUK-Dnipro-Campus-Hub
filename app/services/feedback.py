from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.errors import NotFound
from app.models import Feedback, User
from app.schemas.feedback import FeedbackIn


def send(session: Session, user: User | None, data: FeedbackIn) -> Feedback:
    feedback = Feedback(
        user_id=user.id if user else None, kind=data.kind, message=data.message, page=data.page,
        # a logged-in user already has an email on the account
        contact_email=None if user else data.contact_email,
    )
    session.add(feedback)
    session.commit()
    return feedback


def list_feedback(session: Session, done: bool = False) -> list[Feedback]:
    # open: oldest first, so nothing waits forever; done: the latest first
    stmt = select(Feedback).options(selectinload(Feedback.user)).limit(200)
    if done:
        stmt = stmt.where(Feedback.resolved_at.is_not(None)).order_by(Feedback.resolved_at.desc())
    else:
        stmt = stmt.where(Feedback.resolved_at.is_(None)).order_by(Feedback.created_at)
    return list(session.scalars(stmt))


def count_open(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Feedback).where(Feedback.resolved_at.is_(None)))


def set_done(session: Session, admin: User, feedback_id: int, done: bool) -> Feedback:
    feedback = session.get(Feedback, feedback_id)
    if feedback is None:
        raise NotFound("Feedback not found")
    # clicking twice keeps the first time and admin
    if done and feedback.resolved_at is None:
        feedback.resolved_at = datetime.now(UTC)
        feedback.resolved_by = admin.id
    elif not done:
        feedback.resolved_at = None
        feedback.resolved_by = None
    session.commit()
    return feedback
