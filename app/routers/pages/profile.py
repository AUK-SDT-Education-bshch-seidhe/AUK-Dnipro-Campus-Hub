from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_optional_user
from app.models import User
from app.routers.pages.common import error_messages
from app.schemas.users import UserUpdate
from app.services.users import update_profile
from app.templating import templates

router = APIRouter(include_in_schema=False)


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
