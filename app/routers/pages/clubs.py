from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import ClubCategory, User
from app.services import clubs as service
from app.services import events as event_service
from app.templating import templates

from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user, get_optional_user
from app.models import (
    Club,
    ClubCategory,
    ClubMembership,
    ClubStatus,
    MembershipStatus,
    Role,
    User,
)
from app.templating import templates

router = APIRouter(prefix="/clubs", include_in_schema=False)


def has_role(user: User | None, role: Role) -> bool:
    if user is None:
        return False
    return any(user_role.role == role for user_role in user.roles)


def require_admin(user: User) -> None:
    if not has_role(user, Role.admin):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin access required")


def require_leader(club: Club, user: User) -> None:
    if club.leader_id != user.id and not has_role(user, Role.admin):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Club leader access required")


def get_open_club(club_id: int, session: Session) -> Club:
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    if club.status != ClubStatus.approved or club.is_hidden:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    return club


@router.get("/list")
def clubs_list_page(
    request: Request,
    category: ClubCategory | None = None,
    q: str = "",
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    clubs = service.list_clubs(session, user, category, q)
    return templates.TemplateResponse(request, "clubs/list.html", {
        "user": user, "clubs": clubs, "categories": list(ClubCategory), "category": category, "q": q,
    })

@router.get("/{club_id}/events")
def club_events_page(request: Request, club_id: int, user: User = Depends(get_current_user),
              session: Session = Depends(get_session)):
    club = service.get_club(session, user, club_id)
    events = event_service.list_events(session, user, club_id=club.id)
    return templates.TemplateResponse(request, "clubs/detail.html", {"user": user, "club": club, "events": events})



@router.get("")
def clubs_page(
    request: Request,
    category: ClubCategory | None = None,
    search: str = "",
    session: Session = Depends(get_session),
    user: User | None = Depends(get_optional_user),
):
    stmt = select(Club).where(Club.status == ClubStatus.approved, Club.is_hidden.is_(False))
    if category is not None:
        stmt = stmt.where(Club.category == category)
    if search.strip():
        stmt = stmt.where(Club.name.ilike(f"%{search.strip()}%"))
    clubs = session.scalars(stmt.order_by(Club.name)).all()
    return templates.TemplateResponse(
        request,
        "clubs.html",
        {"clubs": clubs, "category": category, "search": search.strip(), "user": user},
    )

@router.get("/create")
def create_club_page(request: Request, user: User = Depends(get_current_user)):
    return templates.TemplateResponse(
        request,
        "create_club.html",
        {"user": user, "form": {"name": "", "description": "", "category": "other"}, "errors": []},
    )

@router.get("/pending")
def pending_clubs_page(
    request: Request,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    require_admin(user)
    clubs = session.scalars(
        select(Club).where(Club.status == ClubStatus.pending).order_by(Club.created_at)
    ).all()
    return templates.TemplateResponse(request, "pending_clubs.html", {"clubs": clubs, "user": user})


@router.get("/{club_id}")
def club_page(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User | None = Depends(get_optional_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")

    can_view = club.status == ClubStatus.approved and not club.is_hidden
    can_view = can_view or (user is not None and (club.requested_by == user.id or club.leader_id == user.id or has_role(user, Role.admin)))
    if not can_view:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")

    membership = None
    if user is not None:
        membership = session.scalar(
            select(ClubMembership).where(
                ClubMembership.club_id == club_id,
                ClubMembership.user_id == user.id,
            )
        )
    members = session.scalars(
        select(ClubMembership).where(
            ClubMembership.club_id == club_id,
            ClubMembership.status == MembershipStatus.approved,
        ).order_by(ClubMembership.requested_at)
    ).all()
    pending_requests = []
    if user is not None and (club.leader_id == user.id or has_role(user, Role.admin)):
        pending_requests = session.scalars(
            select(ClubMembership).where(
                ClubMembership.club_id == club_id,
                ClubMembership.status == MembershipStatus.pending,
            ).order_by(ClubMembership.requested_at)
        ).all()

    can_manage = user is not None and (club.leader_id == user.id or has_role(user, Role.admin))
    return templates.TemplateResponse(
        request,
        "club.html",
        {
            "club": club,
            "user": user,
            "membership": membership,
            "members": members,
            "pending_requests": pending_requests,
            "can_manage": can_manage,
        },
    )


@router.post("")
def add_club(
    request: Request,
    name: str = Form(""),
    description: str = Form(""),
    category: ClubCategory = Form(ClubCategory.other),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    name = name.strip()
    description = description.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Club name is required")
    if len(name) > 120:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Club name is too long")
    if not description:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Club description is required")

    club = Club(
        name=name,
        description=description,
        category=category,
        status=ClubStatus.pending,
        requested_by=user.id,
    )
    session.add(club)
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A club with this name already exists")
    session.refresh(club)
    return templates.TemplateResponse(
        request,
        "club_created.html",
        {"club": club, "user": user, "status": club.status},
    )


@router.patch("/{club_id}")
@router.post("/{club_id}/edit")
def edit_club(
    request: Request,
    club_id: int,
    name: str = Form(""),
    description: str = Form(""),
    category: ClubCategory = Form(ClubCategory.other),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    require_leader(club, user)

    name = name.strip()
    description = description.strip()
    if not name:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Club name is required")
    if not description:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Club description is required")
    club.name = name
    club.description = description
    club.category = category
    try:
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "A club with this name already exists")
    session.refresh(club)
    return templates.TemplateResponse(request, "club.html", {"club": club, "user": user})


@router.delete("/{club_id}")
@router.post("/{club_id}/delete")
def remove_club(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    require_leader(club, user)
    session.delete(club)
    session.commit()
    return templates.TemplateResponse(request, "clubs.html", {"club_id": club_id, "removed": True, "user": user})


@router.post("/{club_id}/approve")
def approve_club(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    require_admin(user)
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    if club.status != ClubStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Club is not pending")
    club.status = ClubStatus.approved
    club.leader_id = club.requested_by
    club.rejection_reason = None
    club.reviewed_by = user.id
    club.reviewed_at = datetime.now()
    session.commit()
    session.refresh(club)
    return templates.TemplateResponse(request, "club.html", {"club": club, "user": user, "status": club.status})


@router.post("/{club_id}/reject")
def reject_club(
    request: Request,
    club_id: int,
    reason: str = Form(""),
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    require_admin(user)
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    reason = reason.strip()
    if not reason:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A rejection reason is required")
    if club.status != ClubStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Club is not pending")
    club.status = ClubStatus.rejected
    club.rejection_reason = reason
    club.reviewed_by = user.id
    club.reviewed_at = datetime.now()
    session.commit()
    session.refresh(club)
    return templates.TemplateResponse(request, "club.html", {"club": club, "user": user, "status": club.status})


@router.post("/{club_id}/join")
def join_club(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = get_open_club(club_id, session)
    membership = session.scalar(
        select(ClubMembership).where(
            ClubMembership.club_id == club_id,
            ClubMembership.user_id == user.id,
        )
    )
    if membership is not None:
        if membership.status == MembershipStatus.approved:
            raise HTTPException(status.HTTP_409_CONFLICT, "Already a member")
        membership.status = MembershipStatus.pending
        membership.requested_at = datetime.now()
        membership.decided_at = None
        membership.decided_by = None
    else:
        membership = ClubMembership(club_id=club_id, user_id=user.id, status=MembershipStatus.pending)
        session.add(membership)
    session.commit()
    session.refresh(membership)
    return templates.TemplateResponse(
        request,
        "club.html",
        {"club": club, "membership": membership, "user": user, "status": membership.status},
    )


@router.delete("/{club_id}/leave")
@router.post("/{club_id}/leave")
def leave_club(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    if club.leader_id == user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "The club leader cannot leave this club")
    membership = session.scalar(
        select(ClubMembership).where(
            ClubMembership.club_id == club_id,
            ClubMembership.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership or join request not found")
    session.delete(membership)
    session.commit()
    return templates.TemplateResponse(request, "club.html", {"club": club, "membership": None, "user": user, "left": True})


@router.post("/{club_id}/requests/{membership_id}/approve")
def approve_membership_request(
    request: Request,
    club_id: int,
    membership_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    require_leader(club, user)
    membership = session.get(ClubMembership, membership_id)
    if membership is None or membership.club_id != club_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership request not found")
    if membership.status != MembershipStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Request is not pending")
    membership.status = MembershipStatus.approved
    membership.decided_at = datetime.now()
    membership.decided_by = user.id
    session.commit()
    session.refresh(membership)
    return templates.TemplateResponse(request, "club.html", {"club": club, "membership": membership, "user": user, "status": membership.status})


@router.post("/{club_id}/requests/{membership_id}/reject")
def reject_membership_request(
    request: Request,
    club_id: int,
    membership_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    require_leader(club, user)
    membership = session.get(ClubMembership, membership_id)
    if membership is None or membership.club_id != club_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Membership request not found")
    if membership.status != MembershipStatus.pending:
        raise HTTPException(status.HTTP_409_CONFLICT, "Request is not pending")
    membership.status = MembershipStatus.rejected
    membership.decided_at = datetime.now()
    membership.decided_by = user.id
    session.commit()
    session.refresh(membership)
    return templates.TemplateResponse(request, "club.html", {"club": club, "membership": membership, "user": user, "status": membership.status})


@router.delete("/{club_id}/members/{member_id}")
@router.post("/{club_id}/members/{member_id}/remove")
def remove_member(
    request: Request,
    club_id: int,
    member_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    require_leader(club, user)
    if member_id == club.leader_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Cannot remove the club leader")
    membership = session.scalar(
        select(ClubMembership).where(
            ClubMembership.club_id == club_id,
            ClubMembership.user_id == member_id,
        )
    )
    if membership is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    session.delete(membership)
    session.commit()
    return templates.TemplateResponse(request, "club.html", {"club": club, "removed_member_id": member_id, "user": user})





@router.get("/{club_id}/manage")
def manage_club_page(
    request: Request,
    club_id: int,
    session: Session = Depends(get_session),
    user: User = Depends(get_current_user),
):
    club = session.get(Club, club_id)
    if club is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Club not found")
    require_leader(club, user)

    members = session.scalars(
        select(ClubMembership).where(
            ClubMembership.club_id == club_id,
            ClubMembership.status == MembershipStatus.approved,
        ).order_by(ClubMembership.requested_at)
    ).all()
    pending_requests = session.scalars(
        select(ClubMembership).where(
            ClubMembership.club_id == club_id,
            ClubMembership.status == MembershipStatus.pending,
        ).order_by(ClubMembership.requested_at)
    ).all()

    return templates.TemplateResponse(
        request,
        "manage_club.html",
        {
            "club": club,
            "user": user,
            "members": members,
            "pending_requests": pending_requests,
            "errors": [],
        },
    )
