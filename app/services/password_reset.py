import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.errors import ValidationFailed
from app.models import PasswordResetToken, User
from app.security import hash_password
from app.services.sessions import end_all_sessions


class InvalidResetLink(ValidationFailed):
    detail = "This link has expired or was already used. Ask for a new one."


def hash_token(token: str) -> str:
    # the token is long and random, so a plain SHA-256 is enough (bcrypt is for short passwords)
    return hashlib.sha256(token.encode()).hexdigest()


def request_reset(session: Session, email: str) -> str | None:
    """Create a reset token for this email. Returns the raw token for the email link,
    or None when no account has this email (the page answers the same in both cases)."""
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        return None
    # only the newest link works
    session.execute(delete(PasswordResetToken).where(PasswordResetToken.user_id == user.id))
    token = secrets.token_urlsafe(32)
    token_hash = hash_token(token)
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.reset_token_minutes)
    reset_token = PasswordResetToken(user_id=user.id, token_hash=token_hash, expires_at=expires_at)
    session.add(reset_token)
    session.commit()
    return token


def find_reset_token(session: Session, token: str) -> PasswordResetToken:
    """The token row if the link still works, otherwise InvalidResetLink."""
    reset_token = session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token))
    )
    if reset_token is None or reset_token.used_at or reset_token.expires_at < datetime.now(UTC):
        raise InvalidResetLink
    return reset_token


def reset_password(session: Session, token: str, new_password: str) -> User:
    """Set a new password with a token from the email. Raises InvalidResetLink."""
    reset_token = find_reset_token(session, token)
    user = reset_token.user
    user.password_hash = hash_password(new_password)
    # whoever knew the old password may still be logged in somewhere
    end_all_sessions(user)
    # the row stays, marked used, so the same link can't be used twice
    reset_token.used_at = datetime.now(UTC)
    # the link came to this mailbox, so the email is proven too
    if user.email_verified_at is None:
        user.email_verified_at = reset_token.used_at
    session.commit()
    return user
