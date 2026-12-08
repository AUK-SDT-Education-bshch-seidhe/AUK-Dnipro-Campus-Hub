from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import ClubCategory, MembershipStatus, User
from app.schemas.admin import ClubReviewOut
from app.schemas.clubs import ClubIn, ClubOut, MembershipOut, NewLeaderIn
from app.services import clubs as service

router = APIRouter(prefix="/api/clubs", tags=["clubs"])


@router.get("", response_model=list[ClubOut])
def list_clubs(
    category: ClubCategory | None = None,
    q: str = "",
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return service.list_clubs(session, user, category, q)


@router.post("", response_model=ClubReviewOut, status_code=status.HTTP_201_CREATED)
def propose_club(body: ClubIn, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Propose a club; it waits for an admin (FR-06). 409 if the name is taken."""
    return service.create_club(session, user, body.name, body.description, body.category)


@router.get("/{club_id}", response_model=ClubOut)
def get_club(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return service.get_club(session, user, club_id)


@router.put("/{club_id}", response_model=ClubReviewOut)
def update_club(club_id: int, body: ClubIn, user: User = Depends(get_current_user),
                session: Session = Depends(get_session)):
    """Leader edits the club (FR-10)."""
    return service.update_club(session, user, club_id, body.name, body.description, body.category)


@router.delete("/{club_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_club(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    service.delete_club(session, user, club_id)


@router.post("/{club_id}/leader", response_model=ClubReviewOut)
def transfer_leadership(club_id: int, body: NewLeaderIn, user: User = Depends(get_current_user),
                        session: Session = Depends(get_session)):
    """Hand the club to one of its members; the old leader stays as a member. 404 if not a member."""
    return service.transfer_leadership(session, user, club_id, body.member_id, body.reason)


@router.post("/{club_id}/membership", response_model=MembershipOut, status_code=status.HTTP_201_CREATED)
def join_club(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Ask to join; the leader decides (FR-09)."""
    return service.join_club(session, user, club_id)


@router.delete("/{club_id}/request", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_request(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Withdraw your rejected club proposal; the name becomes free again."""
    service.withdraw_request(session, user, club_id)


@router.delete("/{club_id}/membership", status_code=status.HTTP_204_NO_CONTENT)
def leave_club(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Leave the club or withdraw a join request (FR-10)."""
    service.leave_club(session, user, club_id)


@router.get("/{club_id}/requests", response_model=list[MembershipOut])
def join_requests(club_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Pending join requests; leader only."""
    return service.list_requests(session, user, club_id)


@router.post("/{club_id}/requests/{membership_id}/approve", response_model=MembershipOut)
def approve_request(club_id: int, membership_id: int, user: User = Depends(get_current_user),
                    session: Session = Depends(get_session)):
    return service.decide_membership(session, user, club_id, membership_id, MembershipStatus.approved)


@router.post("/{club_id}/requests/{membership_id}/reject", response_model=MembershipOut)
def reject_request(club_id: int, membership_id: int, user: User = Depends(get_current_user),
                   session: Session = Depends(get_session)):
    return service.decide_membership(session, user, club_id, membership_id, MembershipStatus.rejected)


@router.delete("/{club_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(club_id: int, member_id: int, user: User = Depends(get_current_user),
                  session: Session = Depends(get_session)):
    """Leader removes a member (FR-10)."""
    service.remove_member(session, user, club_id, member_id)
