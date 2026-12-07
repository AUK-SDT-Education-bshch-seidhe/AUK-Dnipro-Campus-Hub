from fastapi import Depends, Request
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database import get_session
from app.errors import Forbidden, NotAuthenticated
from app.models import Role, User
from app.permissions import has_role
from app.security import decode_access_token

# no header is fine here, the token may come from the cookie
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

COOKIE_NAME = "access_token"


def get_optional_user(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    session: Session = Depends(get_session),
) -> User | None:
    # header for API clients, cookie for the HTML pages
    token = token or request.cookies.get(COOKIE_NAME)
    user_id = decode_access_token(token) if token else None
    user = session.get(User, user_id) if user_id else None
    # a deleted account's old sessions on other devices stop working too
    if user is None or user.deleted_at is not None:
        return None
    return user


def get_current_user(user: User | None = Depends(get_optional_user)) -> User:
    # API: 401 JSON, pages: redirect to /login (see app/errors.py)
    if user is None:
        raise NotAuthenticated
    return user


def require_role(*allowed: Role):
    def checker(user: User = Depends(get_current_user)) -> User:
        if not has_role(user, *allowed):
            raise Forbidden
        return user

    return checker


# one shared object, so FastAPI runs the check once per request
admin_only = require_role(Role.admin)
