from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import Conflict, NotFound, ValidationFailed
from app.models import ClubCategory, ClubStatus, MembershipStatus, Role, User
from app.permissions import ensure_club_leader, ensure_student, has_role
from app.services import clubs as service
from app.services import events as event_service
from app.services import reports as report_service
from app.templating import templates

router = APIRouter(prefix="/clubs", include_in_schema=False)


def back_to(url: str) -> RedirectResponse:
    # after a form post, send the browser to a page so a refresh doesn't repeat the action
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


@router.get("")
def clubs_page(
    request: Request,
    category: str = "",
    q: str = "",
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    selected = ClubCategory(category) if category in ClubCategory else None
    clubs = service.list_clubs(session, user, selected, q)
    led_clubs = service.list_led_clubs(session, user)
    my_requests = service.list_my_requests(session, user)
    return templates.TemplateResponse(request, "clubs/clubs.html", {
        "clubs": clubs,
        "led_clubs": led_clubs,
        "my_requests": my_requests,
        "category": selected,
        "q": q.strip(),
        "user": user,
        "is_student": has_role(user, Role.student),
    })


@router.get("/create")
def create_club_page(request: Request, user: User = Depends(get_current_user)):
    ensure_student(user)
    return templates.TemplateResponse(request, "clubs/create_club.html", {
        "user": user, "form": {"name": "", "description": "", "category": "other"}, "errors": [],
    })


@router.get("/{club_id}")
def club_page(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = service.get_club_or_404(session, club_id)
    is_open = club.status == ClubStatus.approved and not club.is_hidden
    # the person who proposed it can still see a pending or rejected club
    if not is_open and user.id not in (club.requested_by, club.leader_id) and not has_role(user, Role.admin):
        raise NotFound("Club not found")
    if club.withdrawn_at and not has_role(user, Role.admin):
        raise NotFound("Club not found")

    # read the flag before mark_approval_seen clears it
    show_approval = club.approval_unseen and club.requested_by == user.id
    service.mark_approval_seen(session, user, club)

    membership = service.my_membership(session, user, club_id)
    can_manage = club.leader_id == user.id or has_role(user, Role.admin)
    events = event_service.list_events(session, user, club_id=club.id) if is_open else []
    return templates.TemplateResponse(request, "clubs/club.html", {
        "club": club,
        "user": user,
        "membership": membership,
        "members": service.members_with(session, club_id, MembershipStatus.approved),
        "pending_requests": service.members_with(session, club_id, MembershipStatus.pending) if can_manage else [],
        "can_manage": can_manage,
        "events": events,
        "show_approval": show_approval,
        "is_student": has_role(user, Role.student),
        "can_report": is_open and report_service.can_report(user, club),
    })


@router.post("")
def add_club(
    request: Request,
    name: str = Form(""),
    description: str = Form(""),
    category: ClubCategory = Form(ClubCategory.other),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    try:
        club = service.create_club(session, user, name, description, category)
    except (Conflict, ValidationFailed) as exc:
        form = {"name": name, "description": description, "category": category.value}
        return templates.TemplateResponse(request, "clubs/create_club.html", {
            "user": user, "form": form, "errors": [exc.detail],
        }, status_code=exc.status_code)
    return templates.TemplateResponse(request, "clubs/club_created.html", {
        "club": club, "user": user, "status": club.status,
    })


@router.post("/{club_id}/edit")
def edit_club(
    club_id: int,
    name: str = Form(""),
    description: str = Form(""),
    category: ClubCategory = Form(ClubCategory.other),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.update_club(session, user, club_id, name, description, category)
    return back_to(f"/clubs/{club_id}")


def check_typed_name(typed: str, name: str) -> None:
    # the dialog checks this too; the server decides, in case the page was bypassed
    if typed.strip() != name.strip():
        raise ValidationFailed(f"To confirm, type the club name exactly: {name}")


@router.post("/{club_id}/delete")
def remove_club(
    club_id: int,
    confirm: str = Form(""),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = service.get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    check_typed_name(confirm, club.name)
    service.delete_club(session, user, club_id)
    return back_to("/clubs")


@router.post("/{club_id}/transfer")
def transfer_club(
    club_id: int,
    member_id: int = Form(...),
    confirm: str = Form(""),
    reason: str = Form(""),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = service.get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    check_typed_name(confirm, club.name)
    service.transfer_leadership(session, user, club_id, member_id, reason)
    # the old leader no longer manages the club
    return back_to(f"/clubs/{club_id}")


@router.post("/{club_id}/withdraw")
def withdraw_club_request(
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.withdraw_request(session, user, club_id)
    return back_to("/clubs")


@router.post("/{club_id}/join")
def join_club(
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.join_club(session, user, club_id)
    return back_to(f"/clubs/{club_id}")


@router.post("/{club_id}/leave")
def leave_club(
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.leave_club(session, user, club_id)
    return back_to(f"/clubs/{club_id}")


@router.post("/{club_id}/requests/{membership_id}/approve")
def approve_membership_request(
    club_id: int,
    membership_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.decide_membership(session, user, club_id, membership_id, MembershipStatus.approved)
    return back_to(f"/clubs/{club_id}/manage")


@router.post("/{club_id}/requests/{membership_id}/reject")
def reject_membership_request(
    club_id: int,
    membership_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.decide_membership(session, user, club_id, membership_id, MembershipStatus.rejected)
    return back_to(f"/clubs/{club_id}/manage")


@router.post("/{club_id}/members/{member_id}/remove")
def remove_member(
    club_id: int,
    member_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    service.remove_member(session, user, club_id, member_id)
    return back_to(f"/clubs/{club_id}/manage")


@router.get("/{club_id}/manage")
def manage_club_page(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = service.get_club_or_404(session, club_id)
    ensure_club_leader(user, club)
    return templates.TemplateResponse(request, "clubs/manage_club.html", {
        "club": club,
        "user": user,
        "members": service.members_with(session, club_id, MembershipStatus.approved),
        "pending_requests": service.members_with(session, club_id, MembershipStatus.pending),
        "events": event_service.list_events(session, user, club_id=club.id),
        # an admin sees the page but leaves the decisions to the leader
        "leads": club.leader_id == user.id,
        "errors": [],
    })
