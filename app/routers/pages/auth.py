from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_session
from app.deps import COOKIE_NAME, get_optional_user
from app.models import User
from app.routers.pages.common import error_messages
from app.mailer import send_reset_link
from app.schemas.auth import NewPasswordIn, RegisterIn
from app.security import create_access_token
from app.services.password_reset import InvalidResetLink, find_reset_token, request_reset, reset_password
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


@router.get("/forgot-password")
def forgot_password_page(request: Request):
    return templates.TemplateResponse(request, "forgot_password.html", {"sent": False})


@router.post("/forgot-password")
def forgot_password_submit(
    request: Request,
    background: BackgroundTasks,
    email: str = Form(""),
    session: Session = Depends(get_session),
):
    token = request_reset(session, email)
    if token:
        # sent after the response, so a known email doesn't answer slower than an unknown one
        background.add_task(send_reset_link, email.strip().lower(),
                            f"{settings.app_url}/reset-password?token={token}")
    # the same answer either way: the page must not tell which emails have an account
    return templates.TemplateResponse(request, "forgot_password.html", {
        "sent": True, "minutes": settings.reset_token_minutes,
    })


@router.get("/reset-password")
def reset_password_page(request: Request, token: str = "", session: Session = Depends(get_session)):
    # check the link when it is opened, not only after the form is sent
    try:
        find_reset_token(session, token)
    except InvalidResetLink as exc:
        return templates.TemplateResponse(request, "reset_password.html", {"token": "", "errors": [exc.detail]})
    return templates.TemplateResponse(request, "reset_password.html", {"token": token, "errors": []})


@router.post("/reset-password")
def reset_password_submit(
    request: Request,
    token: str = Form(""),
    password: str = Form(""),
    session: Session = Depends(get_session),
):
    try:
        data = NewPasswordIn(password=password)
        user = reset_password(session, token, data.password)
    except ValidationError as exc:
        errors, keep_form = error_messages(exc), True
    except InvalidResetLink as exc:
        errors, keep_form = [exc.detail], False
    else:
        return logged_in_redirect(user)
    return templates.TemplateResponse(
        request, "reset_password.html",
        {"token": token if keep_form else "", "errors": errors},
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


@router.post("/logout")
def logout():
    response = RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    response.delete_cookie(COOKIE_NAME)
    return response
