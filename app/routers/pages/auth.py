from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_session
from app.deps import COOKIE_NAME, get_optional_user
from app.models import User
from app.routers.pages.common import error_messages
from app.schemas.auth import RegisterIn
from app.security import create_access_token
from app.services.users import EmailTakenError, authenticate, create_user
from app.templating import templates

router = APIRouter(include_in_schema=False)


def logged_in_redirect(user: User, to: str = "/announcements") -> RedirectResponse:
    response = RedirectResponse(to, status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        COOKIE_NAME,
        create_access_token(user.id),
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/")
def home(request: Request, user: User | None = Depends(get_optional_user)):
    if user:
        return RedirectResponse("/announcements", status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(request, "landing.html", {"user": None})


@router.get("/register")
def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {"form": {}, "errors": []})


@router.post("/register")
def register_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    full_name: str = Form(""),
    session: Session = Depends(get_session),
):
    form = {"email": email, "full_name": full_name}
    try:
        data = RegisterIn(email=email, password=password, full_name=full_name)
        user = create_user(session, data)
    except ValidationError as exc:
        errors, code = error_messages(exc), status.HTTP_422_UNPROCESSABLE_CONTENT
    except EmailTakenError:
        errors, code = ["Email: already registered"], status.HTTP_409_CONFLICT
    else:
        # new accounts fill in their program and year first
        return logged_in_redirect(user, to="/profile")
    return templates.TemplateResponse(
        request, "register.html", {"form": form, "errors": errors}, status_code=code
    )


@router.get("/login")
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"email": "", "error": None})


@router.post("/login")
def login_submit(
    request: Request,
    email: str = Form(""),
    password: str = Form(""),
    session: Session = Depends(get_session),
):
    user = authenticate(session, email, password)
    if user is None:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"email": email, "error": "Incorrect email or password"},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return logged_in_redirect(user)


@router.post("/logout")
def logout():
    response = RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    response.delete_cookie(COOKIE_NAME)
    return response
