from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_session
from app.deps import clear_login_cookie, get_login, get_optional_user, set_login_cookie
from app.errors import TooManyRequests
from app.models import User
from app.routers.pages.common import error_messages
from app.mailer import send_password_changed, send_reset_link, send_verification_link
from app.rate_limit import client_ip, forgot_password_limiter, login_limiter, register_limiter
from app.schemas.auth import NewPasswordIn, RegisterIn
from app.security import create_access_token
from app.services.email_verification import InvalidVerifyLink, confirm_email, verification_url
from app.services.password_reset import InvalidResetLink, find_reset_token, request_reset, reset_password
from app.services.sessions import Login, end_session
from app.services.users import EmailTakenError, authenticate, create_user
from app.templating import templates

router = APIRouter(include_in_schema=False)


def logged_in_redirect(user: User, to: str = "/announcements") -> RedirectResponse:
    response = RedirectResponse(to, status.HTTP_303_SEE_OTHER)
    set_login_cookie(response, create_access_token(user.id))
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
    background: BackgroundTasks,
    email: str = Form(""),
    password: str = Form(""),
    full_name: str = Form(""),
    session: Session = Depends(get_session),
):
    form = {"email": email, "full_name": full_name}
    try:
        register_limiter.check(client_ip(request))
        data = RegisterIn(email=email, password=password, full_name=full_name)
        user = create_user(session, data)
    except ValidationError as exc:
        errors, code = error_messages(exc), status.HTTP_422_UNPROCESSABLE_CONTENT
    except EmailTakenError:
        errors, code = ["Email: already registered"], status.HTTP_409_CONFLICT
    except TooManyRequests as exc:
        errors, code = [exc.detail], exc.status_code
    else:
        # no login yet: the account opens after the email link is followed
        background.add_task(send_verification_link, user.email, verification_url(user))
        return templates.TemplateResponse(request, "check_email.html", {
            "email": user.email, "hours": settings.verify_email_hours,
        })
    return templates.TemplateResponse(
        request, "register.html", {"form": form, "errors": errors}, status_code=code
    )


# short messages for redirects to /login?done=...
LOGIN_NOTICES = {
    "verified": "Your email is confirmed. You can log in now.",
    "reset": "Your password is changed. Log in with the new one.",
    "logged_out": "You are logged out on all devices.",
}


@router.get("/login")
def login_page(request: Request, done: str = ""):
    return templates.TemplateResponse(request, "login.html", {
        "email": "", "error": None, "notice": LOGIN_NOTICES.get(done),
    })


@router.post("/login")
def login_submit(
    request: Request,
    background: BackgroundTasks,
    email: str = Form(""),
    password: str = Form(""),
    session: Session = Depends(get_session),
):
    # the form again with the message, not the error page: "back" from there
    # would land on an earlier POST answer, which the browser can't show without sending it again
    try:
        login_limiter.check(email)
    except TooManyRequests as exc:
        return templates.TemplateResponse(
            request, "login.html", {"email": email, "error": exc.detail}, status_code=exc.status_code,
        )
    user = authenticate(session, email, password)
    if user is None:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"email": email, "error": "Incorrect email or password"},
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    if user.email_verified_at is None:
        # the password is right, so it is safe to say why and to send a fresh link
        background.add_task(send_verification_link, user.email, verification_url(user))
        return templates.TemplateResponse(
            request,
            "login.html",
            {"email": email, "error": f"Confirm your email first. We sent a new link to {user.email}."},
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return logged_in_redirect(user)


@router.get("/verify-email")
def verify_email(request: Request, token: str = "", session: Session = Depends(get_session)):
    try:
        confirm_email(session, token)
    except InvalidVerifyLink as exc:
        return templates.TemplateResponse(request, "verify_email.html", {"error": exc.detail},
                                          status_code=status.HTTP_422_UNPROCESSABLE_CONTENT)
    # no automatic login: the user signs in with the password, like after a reset
    return RedirectResponse("/login?done=verified", status.HTTP_303_SEE_OTHER)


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
    try:
        forgot_password_limiter.check(email)
    except TooManyRequests as exc:
        return templates.TemplateResponse(
            request, "forgot_password.html", {"sent": False, "errors": [exc.detail]}, status_code=exc.status_code,
        )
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
    background: BackgroundTasks,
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
        background.add_task(send_password_changed, user.email)
        # OWASP: after a reset the user logs in the usual way, the link doesn't log them in
        return RedirectResponse("/login?done=reset", status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request, "reset_password.html",
        {"token": token if keep_form else "", "errors": errors},
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
    )


@router.post("/logout")
def logout(login: Login | None = Depends(get_login), session: Session = Depends(get_session)):
    # deleting the cookie isn't enough: a copied token would still work until it expires
    if login:
        end_session(session, login.token)
    response = RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    clear_login_cookie(response)
    return response
