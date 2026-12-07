from fastapi import APIRouter, BackgroundTasks, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import COOKIE_NAME, get_current_user, get_optional_user
from app.mailer import send_account_deleted
from app.models import User
from app.routers.pages.common import error_messages
from app.schemas.users import UserUpdate
from app.security import verify_password
from app.services.account_deletion import delete_account, deletion_blockers
from app.services.sessions import end_all_sessions
from app.services.users import update_profile
from app.templating import templates

router = APIRouter(include_in_schema=False)


def profile_response(request: Request, session: Session, user: User, delete_errors: list[str] | None = None,
                     status_code: int = 200):
    return templates.TemplateResponse(request, "profile.html", {
        "user": user, "errors": [], "saved": False,
        "blockers": deletion_blockers(session, user), "delete_errors": delete_errors or [],
    }, status_code=status_code)


@router.get("/profile")
def profile_page(request: Request, user: User | None = Depends(get_optional_user),
                 session: Session = Depends(get_session)):
    if user is None:
        return RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    return profile_response(request, session, user)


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


@router.post("/profile/logout-everywhere")
def logout_everywhere(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    end_all_sessions(user)
    session.commit()
    response = RedirectResponse("/login?done=logged_out", status.HTTP_303_SEE_OTHER)
    response.delete_cookie(COOKIE_NAME)
    return response


@router.post("/profile/delete")
def delete_account_submit(
    request: Request,
    background: BackgroundTasks,
    email: str = Form(""),
    password: str = Form(""),
    understood: str = Form(""),
    user: User | None = Depends(get_optional_user),
    session: Session = Depends(get_session),
):
    if user is None:
        return RedirectResponse("/login", status.HTTP_303_SEE_OTHER)
    # the dialog checks these too; the server decides
    errors = []
    if understood != "yes":
        errors.append("Tick the box to confirm that you understand.")
    if email.strip().lower() != user.email:
        errors.append("Email: this isn't the email of your account.")
    # the password again, like sudo mode on GitHub: an open laptop is not enough to delete the account
    if not verify_password(password, user.password_hash):
        errors.append("Password: incorrect.")
    if errors or deletion_blockers(session, user):
        return profile_response(request, session, user, errors, status.HTTP_422_UNPROCESSABLE_CONTENT)

    address = user.email
    delete_account(session, user)
    background.add_task(send_account_deleted, address)
    response = templates.TemplateResponse(request, "account_deleted.html", {})
    response.delete_cookie(COOKIE_NAME)
    return response
