from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app.config import settings
from app.errors import ValidationFailed
from app.models import User
from app.security import VERIFY_EMAIL, create_token, decode_token


class InvalidVerifyLink(ValidationFailed):
    detail = "This link has expired or isn't valid. Log in and we will send you a new one."


def verification_url(user: User) -> str:
    # a signed token, not a table row: opening the link twice does no harm, so it doesn't need to be single use
    token = create_token(user.id, VERIFY_EMAIL, timedelta(hours=settings.verify_email_hours))
    return f"{settings.app_url}/verify-email?token={token}"


def confirm_email(session: Session, token: str) -> User:
    """Mark the account from the email link as verified. Raises InvalidVerifyLink."""
    user_id = decode_token(token, VERIFY_EMAIL)
    user = session.get(User, user_id) if user_id else None
    if not user:
        raise InvalidVerifyLink()
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
    session.commit()
    return user
