from typing import Literal

from fastapi import APIRouter, Depends, Form, Request, Response
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import admin_only
from app.errors import AppError
from app.models import Club, Role, User
from app.routers.pages.reports import REASONS as REPORT_REASONS
from app.schemas.admin import RejectIn
from app.services import admin as service
from app.services import audit
from app.services import feedback as feedback_service
from app.services import reports as report_service
from app.templating import templates

# not logged in -> /login, logged in without the admin role -> 403 page
router = APIRouter(prefix="/admin", include_in_schema=False, dependencies=[Depends(admin_only)])

Kind = Literal["clubs", "events", "announcements"]
ReportedType = Literal["club", "event", "post"]


def club_row(request: Request, club: Club, error: str | None = None, status_code: int = 200):
    return templates.TemplateResponse(
        request, "admin/_club_row.html", {"club": club, "error": error}, status_code=status_code
    )


def removal_blocker(session: Session, admin: User):
    # the template asks it per role, so the × shows only where removing works
    return lambda row, role: service.role_removal_blocker(session, admin, row, role)


def grant_choices(admin: User):
    # only the owner is offered the admin role
    return lambda row: service.grant_choices(admin, row)


def user_row(request: Request, session: Session, admin: User, row: User,
             error: str | None = None, status_code: int = 200):
    return templates.TemplateResponse(
        request, "admin/_user_row.html",
        {"user": admin, "row": row, "roles": list(Role), "grant_choices": grant_choices(admin), "error": error,
         "removal_blocker": removal_blocker(session, admin)},
        status_code=status_code,
    )


@router.get("")
def club_requests(request: Request, admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    clubs = service.list_club_requests(session)
    history = service.list_club_history(session)
    return templates.TemplateResponse(request, "admin/requests.html", {
        "user": admin, "clubs": clubs, "history": history,
    })


@router.post("/clubs/{club_id}/approve")
def approve_club(
    request: Request,
    club_id: int,
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    try:
        club = service.approve_club(session, admin, club_id)
    except AppError as exc:
        session.rollback()
        return club_row(request, service.get_or_404(session, Club, club_id), exc.detail, exc.status_code)
    return club_row(request, club)


@router.post("/clubs/{club_id}/reject")
def reject_club(
    request: Request,
    club_id: int,
    reason: str = Form(""),
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    try:
        data = RejectIn(reason=reason)
        club = service.reject_club(session, admin, club_id, data.reason)
    except ValidationError:
        return club_row(request, service.get_or_404(session, Club, club_id), "Write a reason for the student", 422)
    except AppError as exc:
        session.rollback()
        return club_row(request, service.get_or_404(session, Club, club_id), exc.detail, exc.status_code)
    return club_row(request, club)


@router.get("/users")
def users_page(
    request: Request,
    q: str = "",
    role: str = "",
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    # "All roles" sends an empty value; an unknown name from an edited URL means no filter too
    picked = Role(role) if role in Role.__members__ else None
    rows = service.search_users(session, q, picked)
    return templates.TemplateResponse(
        request, "admin/users.html",
        {"user": admin, "rows": rows, "roles": list(Role), "grant_choices": grant_choices(admin), "q": q, "picked": picked,
         "removal_blocker": removal_blocker(session, admin)},
    )


@router.post("/users/{user_id}/roles")
def grant_role(
    request: Request,
    user_id: int,
    role: str = Form(""),
    password: str = Form(""),
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    # the browser blocks an empty choice, this catches requests sent around it
    if role not in Role.__members__:
        target = service.get_or_404(session, User, user_id)
        return user_row(request, session, admin, target, "Select a role first", 422)
    try:
        row = service.grant_role(session, admin, user_id, Role(role), password)
    except AppError as exc:
        session.rollback()
        target = service.get_or_404(session, User, user_id)
        # htmx swaps only 409 and 422 (see base.html); a wrong password (403) or too many tries (429)
        # would leave the row as it was with no message, so the row comes back as 422
        status_code = exc.status_code if exc.status_code in (409, 422) else 422
        return user_row(request, session, admin, target, exc.detail, status_code)
    return user_row(request, session, admin, row)


@router.post("/users/{user_id}/owner")
def transfer_owner(
    request: Request,
    user_id: int,
    password: str = Form(""),
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    try:
        service.transfer_owner(session, admin, user_id, password)
    except AppError as exc:
        session.rollback()
        target = service.get_or_404(session, User, user_id)
        # 422 for every error, so htmx shows it in the row (see grant_role)
        return user_row(request, session, admin, target, exc.detail, 422)
    # two rows change (the old and the new owner), so the whole page reloads
    return Response(status_code=200, headers={"HX-Refresh": "true"})


@router.post("/users/{user_id}/give-up-admin")
def give_up_admin(
    request: Request,
    user_id: int,
    password: str = Form(""),
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    # a POST, not the DELETE of the x: htmx would put the password into the URL of a DELETE
    try:
        service.revoke_role(session, admin, user_id, Role.admin, password)
    except AppError as exc:
        session.rollback()
        target = service.get_or_404(session, User, user_id)
        return user_row(request, session, admin, target, exc.detail, 422)
    # the admin pages are closed to this account now
    return Response(status_code=200, headers={"HX-Redirect": "/profile"})


@router.delete("/users/{user_id}/roles/{role}")
def revoke_role(
    request: Request,
    user_id: int,
    role: Role,
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    try:
        row = service.revoke_role(session, admin, user_id, role)
    except AppError as exc:
        session.rollback()
        target = service.get_or_404(session, User, user_id)
        return user_row(request, session, admin, target, exc.detail, exc.status_code)
    return user_row(request, session, admin, row)


@router.get("/activity")
def activity_page(
    request: Request,
    group: str = "",
    q: str = "",
    before: int | None = None,
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    # an unknown group from an edited URL means no filter, like the role filter on the users page
    picked = group if group in audit.GROUPS else ""
    entries = audit.list_entries(session, picked or None, q, before)
    # a full page means there may be older entries
    older = entries[-1].id if len(entries) == audit.PAGE_SIZE else None
    return templates.TemplateResponse(request, "admin/activity.html", {
        "user": admin, "entries": entries, "groups": list(audit.GROUPS), "picked": picked, "q": q,
        "older": older, "before": before,
    })


@router.get("/feedback")
def feedback_page(request: Request, show: str = "open", admin: User = Depends(admin_only),
                  session: Session = Depends(get_session)):
    done = show == "done"
    return templates.TemplateResponse(request, "admin/feedback.html", {
        "user": admin, "items": feedback_service.list_feedback(session, done), "done": done,
    })


@router.get("/reports")
def reports_page(request: Request, admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    return templates.TemplateResponse(request, "admin/reports.html", {
        "user": admin, "items": report_service.list_open(session), "reasons": REPORT_REASONS,
    })


@router.get("/reports/badge")
def reports_badge(request: Request, session: Session = Depends(get_session)):
    return templates.TemplateResponse(request, "admin/_feedback_badge.html", {
        "open": len(report_service.list_open(session)),
    })


def reported_row(request: Request, session: Session, object_type: str, object_id: int, done: str | None = None,
                 error: str | None = None, status_code: int = 200):
    item = next((i for i in report_service.list_open(session)
                 if (i.object_type, i.object_id) == (object_type, object_id)), None)
    return templates.TemplateResponse(request, "admin/_report_row.html", {
        "item": item, "object_type": object_type, "object_id": object_id, "done": done, "error": error,
        "reasons": REPORT_REASONS,
    }, status_code=status_code)


@router.post("/reports/{object_type}/{object_id}/hide")
def hide_reported(request: Request, object_type: ReportedType, object_id: int, reason: str = Form(""),
                  admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    try:
        service.set_hidden(session, admin, report_service.HIDE_KINDS[object_type], object_id, True, reason)
    except AppError as exc:
        session.rollback()
        # htmx swaps only 2xx and 422 here
        return reported_row(request, session, object_type, object_id, error=exc.detail, status_code=422)
    return reported_row(request, session, object_type, object_id, done="Hidden. The author was told why.")


@router.post("/reports/{object_type}/{object_id}/dismiss")
def dismiss_reported(request: Request, object_type: ReportedType, object_id: int,
                     admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    try:
        report_service.dismiss(session, admin, object_type, object_id)
    except AppError as exc:
        session.rollback()
        return reported_row(request, session, object_type, object_id, error=exc.detail, status_code=422)
    return reported_row(request, session, object_type, object_id, done="Dismissed. It stays visible.")


# loaded by htmx into the tabs, so every admin page shows the open count without counting itself
@router.get("/feedback/badge")
def feedback_badge(request: Request, session: Session = Depends(get_session)):
    return templates.TemplateResponse(request, "admin/_feedback_badge.html", {
        "open": feedback_service.count_open(session),
    })


@router.patch("/feedback/{feedback_id}")
def set_feedback_done(request: Request, feedback_id: int, done: bool = Form(), admin: User = Depends(admin_only),
                      session: Session = Depends(get_session)):
    item = feedback_service.set_done(session, admin, feedback_id, done)
    return templates.TemplateResponse(request, "admin/_feedback_row.html", {"item": item})


@router.get("/content")
def content_page(request: Request, admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    sections = {kind: service.list_content(session, kind) for kind in service.HIDEABLE}
    return templates.TemplateResponse(request, "admin/content.html", {"user": admin, "sections": sections})


@router.patch("/{kind}/{obj_id}/hidden")
def set_hidden(
    request: Request,
    kind: Kind,
    obj_id: int,
    is_hidden: bool = Form(),
    reason: str = Form(""),
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    try:
        obj = service.set_hidden(session, admin, kind, obj_id, is_hidden, reason)
    except AppError as exc:
        session.rollback()
        obj = service.get_or_404(session, service.HIDEABLE[kind], obj_id)
        return templates.TemplateResponse(request, "admin/_content_row.html",
                                          {"kind": kind, "obj": obj, "error": exc.detail}, status_code=exc.status_code)
    return templates.TemplateResponse(request, "admin/_content_row.html", {"kind": kind, "obj": obj})
