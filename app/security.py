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


def create_access_token(user_id: int) -> str:
    return create_token(user_id, ACCESS, timedelta(minutes=settings.jwt_expire_minutes))


def decode_access_token(token: str) -> int | None:
    return decode_token(token, ACCESS)
