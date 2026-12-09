from fastapi import Depends, Request, Response
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_session
from app.errors import Forbidden, NotAuthenticated
from app.models import Role, User
from app.monitoring import set_user
from app.permissions import has_role
from app.services.sessions import Login, check_token, needs_refresh, refresh

# no header is fine here, the token may come from the cookie
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)

COOKIE_NAME = "access_token"


def set_login_cookie(response: Response, token: str) -> None:
    # secure: in production the browser sends the cookie only over https
    response.set_cookie(COOKIE_NAME, token, max_age=settings.session_days * 24 * 3600,
                        httponly=True, samesite="lax", secure=settings.is_production)


def clear_login_cookie(response: Response) -> None:
    # same flags as set_login_cookie, so the browser matches and removes that cookie
    response.delete_cookie(COOKIE_NAME, httponly=True, samesite="lax", secure=settings.is_production)


def get_login(
    request: Request,
    token: str | None = Depends(oauth2_scheme),
    session: Session = Depends(get_session),
) -> Login | None:
    # header for API clients, cookie for the HTML pages
    from_cookie = token is None
    token = token or request.cookies.get(COOKIE_NAME)
    login = check_token(session, token) if token else None
    if login:
        set_user(login.user.id)
    # an active user stays logged in: main.py puts this fresh token into the cookie.
    # API clients call /api/auth/refresh themselves
    if login and from_cookie and needs_refresh(login.token):
        request.state.fresh_token = refresh(login.token)
    return login


def get_optional_user(login: Login | None = Depends(get_login)) -> User | None:
    return login.user if login else None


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
