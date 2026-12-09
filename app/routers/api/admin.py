from typing import Literal

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import admin_only
from app.models import Role, User
from app.schemas.admin import AuditEntryOut, ClubReviewOut, HiddenIn, HiddenOut, OwnerIn, PasswordIn, RejectIn, RoleIn
from app.schemas.feedback import FeedbackDoneIn, FeedbackOut
from app.schemas.reports import ObjectType, ReportedItemOut
from app.schemas.users import UserOut
from app.services import admin as service
from app.services import audit
from app.services import feedback as feedback_service
from app.services import reports as report_service

# the router-level dependency guards every route, even one that forgets to ask for the admin
router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_only)])

Kind = Literal["clubs", "events", "announcements"]
# the keys of audit.GROUPS
Group = Literal["clubs", "members", "roles", "events", "posts", "moderation", "accounts"]


@router.get("/users", response_model=list[UserOut])
def list_users(q: str = "", role: Role | None = None, session: Session = Depends(get_session)):
    return service.search_users(session, q, role)


@router.post("/users/{user_id}/roles", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def grant_role(
    user_id: int,
    data: RoleIn,
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    return service.grant_role(session, admin, user_id, data.role, data.password)


@router.delete("/users/{user_id}/roles/{role}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_role(
    user_id: int,
    role: Role,
    # a body only when an admin gives up their own admin role: {"password": "..."}
    data: PasswordIn | None = None,
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    service.revoke_role(session, admin, user_id, role, data.password if data else None)


@router.post("/owner", response_model=UserOut)
def transfer_owner(data: OwnerIn, admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    # the owner makes another admin the owner and stays an admin; returns the new owner
    return service.transfer_owner(session, admin, data.user_id, data.password)


@router.get("/clubs/requests", response_model=list[ClubReviewOut])
def club_requests(session: Session = Depends(get_session)):
    return service.list_club_requests(session)


@router.post("/clubs/{club_id}/approve", response_model=ClubReviewOut)
def approve_club(club_id: int, admin: User = Depends(admin_only), session: Session = Depends(get_session)):
    return service.approve_club(session, admin, club_id)


@router.post("/clubs/{club_id}/reject", response_model=ClubReviewOut)
def reject_club(
    club_id: int,
    data: RejectIn,
    admin: User = Depends(admin_only),
    session: Session = Depends(get_session),
):
    return service.reject_club(session, admin, club_id, data.reason)


@router.patch("/{kind}/{obj_id}/hidden", response_model=HiddenOut)
def set_hidden(kind: Kind, obj_id: int, data: HiddenIn, admin: User = Depends(admin_only),
               session: Session = Depends(get_session)):
    """Hide (reason required for someone else's item; the author is told) or show again."""
    return service.set_hidden(session, admin, kind, obj_id, data.is_hidden, data.reason)


@router.get("/activity", response_model=list[AuditEntryOut])
def activity(group: Group | None = None, q: str = "", before: int | None = None,
             session: Session = Depends(get_session)):
    """The activity log, latest first, 100 at a time: pass the last id as `before` for the next page."""
    return audit.list_entries(session, group, q, before)


@router.get("/feedback", response_model=list[FeedbackOut])
def feedback(done: bool = False, session: Session = Depends(get_session)):
    """Open feedback, oldest first; done=true: the handled ones, latest first."""
    return feedback_service.list_feedback(session, done)


@router.patch("/feedback/{feedback_id}", response_model=FeedbackOut)
def set_feedback_done(feedback_id: int, data: FeedbackDoneIn, admin: User = Depends(admin_only),
                      session: Session = Depends(get_session)):
    """Mark as done, or open it again."""
    return feedback_service.set_done(session, admin, feedback_id, data.done)


@router.get("/reports", response_model=list[ReportedItemOut])
def reports(session: Session = Depends(get_session)):
    """Items with open reports, the one reported first at the top. Hide one with PATCH /{kind}/{id}/hidden:
    that closes its reports too."""
    return report_service.list_open(session)


@router.post("/reports/{object_type}/{object_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss_reports(object_type: ObjectType, object_id: int, admin: User = Depends(admin_only),
                    session: Session = Depends(get_session)):
    """The item is fine: close its open reports and leave it visible."""
    report_service.dismiss(session, admin, object_type, object_id)
