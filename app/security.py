import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.config import settings

ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, password_hash: str) -> bool:
    return bcrypt.checkpw(password.encode(), password_hash.encode())


# every token says what it is for, so an email link can't be used as a login token or the other way round
ACCESS = "access"
VERIFY_EMAIL = "verify_email"


def create_token(user_id: int, purpose: str, lifetime: timedelta) -> str:
    payload = {"sub": str(user_id), "purpose": purpose, "exp": datetime.now(UTC) + lifetime}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_token(token: str, purpose: str) -> int | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]})
    except jwt.InvalidTokenError:
        return None
    if payload.get("purpose") != purpose:
        return None
    return int(payload["sub"])


@dataclass
class AccessToken:
    user_id: int
    session_id: str  # the same for every token of one login, so logout can end all of them
    issued_at: datetime
    auth_time: datetime  # when the user typed the password; doesn't change on refresh


def create_access_token(user_id: int, session_id: str | None = None, auth_time: datetime | None = None) -> str:
    """A new login if session_id is None, otherwise a fresh token for the same login."""
    now = datetime.now(UTC).replace(microsecond=0)
    auth_time = auth_time or now
    # a token lives session_days, but never past the hard limit counted from the login
    expires = min(now + timedelta(days=settings.session_days), auth_time + timedelta(days=settings.session_max_days))
    payload = {
        "sub": str(user_id),
        "purpose": ACCESS,
        "sid": session_id or secrets.token_hex(16),
        "iat": int(now.timestamp()),
        "auth_time": int(auth_time.timestamp()),
        "exp": int(expires.timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def decode_access_token(token: str) -> AccessToken | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM],
                             options={"require": ["exp", "sub", "sid", "iat", "auth_time"]})
    except jwt.InvalidTokenError:
        return None
    if payload.get("purpose") != ACCESS:
        return None
    return AccessToken(
        user_id=int(payload["sub"]),
        session_id=payload["sid"],
        issued_at=datetime.fromtimestamp(payload["iat"], UTC),
        auth_time=datetime.fromtimestamp(payload["auth_time"], UTC),
    )
