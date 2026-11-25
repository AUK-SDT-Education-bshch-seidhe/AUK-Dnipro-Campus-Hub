from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import Conflict, NotFound, ValidationFailed
from app.models import Club, ClubCategory, ClubMembership, ClubStatus, MembershipStatus, Role, User
from app.permissions import ensure_club_leader, has_role
from app.services import clubs as service
from app.services import events as event_service
from app.templating import templates

router = APIRouter(prefix="/clubs", include_in_schema=False)


def back_to(url: str) -> RedirectResponse:
    # after a form post, send the browser to a page so a refresh doesn't repeat the action
    return RedirectResponse(url, status.HTTP_303_SEE_OTHER)


def get_club_or_404(club_id: int, session: Session) -> Club:
    club = session.get(Club, club_id)
    if club is None:
        raise NotFound("Club not found")
    return club


def get_open_club(club_id: int, session: Session) -> Club:
    club = get_club_or_404(club_id, session)
    if club.status != ClubStatus.approved or club.is_hidden:
        raise NotFound("Club not found")
    return club


def clean_club_form(name: str, description: str) -> tuple[str, str]:
    name, description = name.strip(), description.strip()
    if not name:
        raise ValidationFailed("Club name is required")
    if len(name) > 120:
        raise ValidationFailed("Club name is too long")
    if not description:
        raise ValidationFailed("Club description is required")
    return name, description


def members_with(session: Session, club_id: int, status: MembershipStatus) -> list[ClubMembership]:
    return list(session.scalars(
        select(ClubMembership)
        .where(ClubMembership.club_id == club_id, ClubMembership.status == status)
        .order_by(ClubMembership.requested_at)
    ))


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
    return templates.TemplateResponse(request, "clubs.html", {
        "clubs": clubs, "category": selected, "q": q.strip(), "user": user,
    })


@router.get("/create")
def create_club_page(request: Request, user: User = Depends(get_current_user)):
    return templates.TemplateResponse(request, "create_club.html", {
        "user": user, "form": {"name": "", "description": "", "category": "other"}, "errors": [],
    })


@router.get("/{club_id}")
def club_page(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_club_or_404(club_id, session)
    is_open = club.status == ClubStatus.approved and not club.is_hidden
    # the person who proposed it can still see a pending or rejected club
    if not is_open and user.id not in (club.requested_by, club.leader_id) and not has_role(user, Role.admin):
        raise NotFound("Club not found")

    membership = session.scalar(
        select(ClubMembership).where(ClubMembership.club_id == club_id, ClubMembership.user_id == user.id)
    )
    can_manage = club.leader_id == user.id or has_role(user, Role.admin)
    events = event_service.list_events(session, user, club_id=club.id) if is_open else []
    return templates.TemplateResponse(request, "club.html", {
        "club": club,
        "user": user,
        "membership": membership,
        "members": members_with(session, club_id, MembershipStatus.approved),
        "pending_requests": members_with(session, club_id, MembershipStatus.pending) if can_manage else [],
        "can_manage": can_manage,
        "events": events,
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
    # FR-06: a proposal waits for an admin in /admin
    name, description = clean_club_form(name, description)
    club = Club(name=name, description=description, category=category,
                status=ClubStatus.pending, requested_by=user.id)
    session.add(club)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise Conflict("A club with this name already exists")
    return templates.TemplateResponse(request, "club_created.html", {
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
    club = get_club_or_404(club_id, session)
    ensure_club_leader(user, club)
    club.name, club.description = clean_club_form(name, description)
    club.category = category
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise Conflict("A club with this name already exists")
    return back_to(f"/clubs/{club_id}")


@router.post("/{club_id}/delete")
def remove_club(
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_club_or_404(club_id, session)
    ensure_club_leader(user, club)
    session.delete(club)
    session.commit()
    return back_to("/clubs")


@router.post("/{club_id}/join")
def join_club(
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_open_club(club_id, session)
    if club.leader_id == user.id:
        raise Conflict("You already lead this club")
    membership = session.scalar(
        select(ClubMembership).where(ClubMembership.club_id == club_id, ClubMembership.user_id == user.id)
    )
    if membership is None:
        session.add(ClubMembership(club_id=club_id, user_id=user.id, status=MembershipStatus.pending))
    elif membership.status == MembershipStatus.approved:
        raise Conflict("Already a member")
    else:
        # a rejected student may ask again
        membership.status = MembershipStatus.pending
        membership.requested_at = datetime.now(UTC)
        membership.decided_at = None
        membership.decided_by = None
    session.commit()
    return back_to(f"/clubs/{club_id}")


@router.post("/{club_id}/leave")
def leave_club(
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_club_or_404(club_id, session)
    if club.leader_id == user.id:
        raise Conflict("The club leader cannot leave this club")
    membership = session.scalar(
        select(ClubMembership).where(ClubMembership.club_id == club_id, ClubMembership.user_id == user.id)
    )
    if membership is None:
        raise NotFound("Membership or join request not found")
    session.delete(membership)
    session.commit()
    return back_to(f"/clubs/{club_id}")


def decide_request(session: Session, user: User, club_id: int, membership_id: int,
                   decision: MembershipStatus) -> None:
    club = get_club_or_404(club_id, session)
    ensure_club_leader(user, club)
    membership = session.get(ClubMembership, membership_id, with_for_update=True)
    if membership is None or membership.club_id != club_id:
        raise NotFound("Membership request not found")
    if membership.status != MembershipStatus.pending:
        raise Conflict("Request is not pending")
    membership.status = decision
    membership.decided_at = datetime.now(UTC)
    membership.decided_by = user.id
    session.commit()


@router.post("/{club_id}/requests/{membership_id}/approve")
def approve_membership_request(
    club_id: int,
    membership_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    decide_request(session, user, club_id, membership_id, MembershipStatus.approved)
    return back_to(f"/clubs/{club_id}/manage")


@router.post("/{club_id}/requests/{membership_id}/reject")
def reject_membership_request(
    club_id: int,
    membership_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    decide_request(session, user, club_id, membership_id, MembershipStatus.rejected)
    return back_to(f"/clubs/{club_id}/manage")


@router.post("/{club_id}/members/{member_id}/remove")
def remove_member(
    club_id: int,
    member_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_club_or_404(club_id, session)
    ensure_club_leader(user, club)
    if member_id == club.leader_id:
        raise Conflict("Cannot remove the club leader")
    membership = session.scalar(
        select(ClubMembership).where(ClubMembership.club_id == club_id, ClubMembership.user_id == member_id)
    )
    if membership is None:
        raise NotFound("Member not found")
    session.delete(membership)
    session.commit()
    return back_to(f"/clubs/{club_id}/manage")


@router.get("/{club_id}/manage")
def manage_club_page(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_club_or_404(club_id, session)
    ensure_club_leader(user, club)
    return templates.TemplateResponse(request, "manage_club.html", {
        "club": club,
        "user": user,
        "members": members_with(session, club_id, MembershipStatus.approved),
        "pending_requests": members_with(session, club_id, MembershipStatus.pending),
        "errors": [],
    })
