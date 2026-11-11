from pathlib import Path

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_session
from app.deps import COOKIE_NAME, get_optional_user
from app.models import User
from app.schemas.auth import RegisterIn
from app.schemas.users import UserUpdate
from app.security import create_access_token
from app.services.users import EmailTakenError, authenticate, create_user, update_profile

templates = Jinja2Templates(directory=Path(__file__).resolve().parent.parent / "templates")

router = APIRouter(include_in_schema=False)

LABELS = {
    "email": "Email",
    "password": "Password",
    "full_name": "Full name",
    "program": "Program",
    "year_of_study": "Year of study",
}


def error_messages(exc: ValidationError) -> list[str]:
    messages = []
    for error in exc.errors():
        label = LABELS.get(error["loc"][-1], "")
        text = error["msg"].removeprefix("Value error, ")
        messages.append(f"{label}: {text}")
    return messages


def logged_in_redirect(user: User) -> RedirectResponse:
    response = RedirectResponse("/profile", status.HTTP_303_SEE_OTHER)
    response.set_cookie(
        COOKIE_NAME,
        create_access_token(user.id),
        max_age=settings.jwt_expire_minutes * 60,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/")
def home(user: User | None = Depends(get_optional_user)):
    return RedirectResponse("/profile" if user else "/login", status.HTTP_303_SEE_OTHER)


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
        return logged_in_redirect(user)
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


@router.get("/profile")
def profile_page(request: Request, user: User | None = Depends(get_optional_user)):
    if user is None:
        return RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    return templates.TemplateResponse(
        request, "profile.html", {"user": user, "errors": [], "saved": False}
    )


@router.post("/profile")
def profile_submit(
    request: Request,
    full_name: str = Form(""),
    program: str = Form(""),
    year_of_study: str = Form(""),
    user: User | None = Depends(get_optional_user),
    session: Session = Depends(get_session),
):
    if user is None:
        # a plain redirect would be swapped into the card, HX-Redirect reloads the page
        return RedirectResponse("/login", status.HTTP_303_SEE_OTHER, headers={"HX-Redirect": "/login"})
    errors, saved = [], False
    try:
        # empty field = clear the value
        data = UserUpdate(
            full_name=full_name.strip(),
            program=program.strip() or None,
            year_of_study=year_of_study or None,
        )
    except ValidationError as exc:
        errors = error_messages(exc)
    else:
        update_profile(session, user, data)
        saved = True
    return templates.TemplateResponse(
        request, "_profile_card.html", {"user": user, "errors": errors, "saved": saved}
    )
