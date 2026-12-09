from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.rate_limit import report_limiter
from app.schemas.reports import ReportIn, ReportOut
from app.services import reports as service

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.post("", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
def send_report(data: ReportIn, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Report a club, event or post that breaks the community rules. 404 if you can't see it,
    409 for your own item or a report of yours that is still open, 403 for an admin account."""
    report_limiter.check(str(user.id))
    return service.send(session, user, data.object_type, data.object_id, data.reason, data.details)
