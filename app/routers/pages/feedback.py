from fastapi import APIRouter, Depends, Form, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_optional_user
from app.errors import TooManyRequests
from app.models import FeedbackKind, User
from app.rate_limit import feedback_key, feedback_limiter
from app.routers.pages.common import error_messages
from app.schemas.feedback import FeedbackIn
from app.services import feedback as service
from app.templating import templates

router = APIRouter(prefix="/feedback", include_in_schema=False)


def form_page(request: Request, user: User | None, values: dict, errors: list[str] | None = None,
              sent: bool = False, status_code: int = 200):
    return templates.TemplateResponse(request, "feedback.html", {
        "user": user, "form": values, "errors": errors, "sent": sent, "kinds": list(FeedbackKind),
    }, status_code=status_code)


@router.get("")
def feedback_page(request: Request, page: str = "", user: User | None = Depends(get_optional_user)):
    # the footer link sends the page it was clicked on (the browser sends no Referer, see 1.5)
    return form_page(request, user, {"kind": "problem", "message": "", "contact_email": "", "page": page})


@router.post("")
def feedback_submit(
    request: Request,
    kind: str = Form("problem"),
    message: str = Form(""),
    page: str = Form(""),
    contact_email: str = Form(""),
    user: User | None = Depends(get_optional_user),
    session: Session = Depends(get_session),
):
    values = {"kind": kind, "message": message, "contact_email": contact_email, "page": page}
    try:
        data = FeedbackIn(kind=kind, message=message, page=page or None, contact_email=contact_email or None)
    except ValidationError as exc:
        return form_page(request, user, values, error_messages(exc), status_code=422)
    try:
        feedback_limiter.check(feedback_key(request, user.id if user else None))
    except TooManyRequests as exc:
        return form_page(request, user, values, [exc.detail], status_code=exc.status_code)
    service.send(session, user, data)
    return form_page(request, user, values, sent=True)
