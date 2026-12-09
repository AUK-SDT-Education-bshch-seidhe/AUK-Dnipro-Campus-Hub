from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_optional_user
from app.models import User
from app.rate_limit import feedback_key, feedback_limiter
from app.schemas.feedback import FeedbackIn, FeedbackOut
from app.services import feedback as service

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


@router.post("", response_model=FeedbackOut, status_code=status.HTTP_201_CREATED)
def send_feedback(data: FeedbackIn, request: Request, user: User | None = Depends(get_optional_user),
                  session: Session = Depends(get_session)):
    """Send a problem, an idea or anything else to the admins. Works without logging in;
    10 per hour per account (or per IP for a guest), then 429."""
    feedback_limiter.check(feedback_key(request, user.id if user else None))
    return service.send(session, user, data)
