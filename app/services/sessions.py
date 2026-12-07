from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.models import RevokedSession, User
from app.security import AccessToken, create_access_token, decode_access_token


@dataclass
class Login:
    user: User
    token: AccessToken


def check_token(session: Session, raw_token: str) -> Login | None:
    """The user behind a token, or None if the token is bad, logged out or too old."""
    token = decode_access_token(raw_token)
    if token is None:
        return None
    if token.auth_time + timedelta(days=settings.session_max_days) < datetime.now(UTC):
        return None
    if session.get(RevokedSession, token.session_id) is not None:
        return None
    # roles are loaded now: most pages check them, and the error page uses them after the session closes
    user = session.get(User, token.user_id, options=[selectinload(User.roles)])
    if user is None or user.deleted_at is not None:
        return None
    # auth_time, not issued_at: a refreshed token of an old login must not pass
    if user.tokens_valid_after and token.auth_time < user.tokens_valid_after:
        return None
    return Login(user, token)


def needs_refresh(token: AccessToken) -> bool:
    return datetime.now(UTC) - token.issued_at >= timedelta(hours=settings.session_refresh_hours)


def refresh(token: AccessToken) -> str:
    """A new token for the same login: same session id and login time, new expiry."""
    return create_access_token(token.user_id, token.session_id, token.auth_time)


def end_session(session: Session, token: AccessToken) -> None:
    """Log out: every token of this login stops working."""
    now = datetime.now(UTC)
    # no cron on the free hosting, so old rows are cleaned up here
    session.execute(delete(RevokedSession).where(RevokedSession.expires_at < now))
    if session.get(RevokedSession, token.session_id) is None:
        # no token of this login lives past the hard limit, so the row isn't needed after it
        expires_at = token.auth_time + timedelta(days=settings.session_max_days)
        session.add(RevokedSession(session_id=token.session_id, expires_at=expires_at))
    session.commit()


def end_all_sessions(user: User) -> None:
    """Every login made before now stops working. The caller commits."""
    # whole seconds, like auth_time in the token, so a login right after this still works
    user.tokens_valid_after = datetime.now(UTC).replace(microsecond=0)
