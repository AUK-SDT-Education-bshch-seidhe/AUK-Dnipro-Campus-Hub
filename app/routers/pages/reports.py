from fastapi import APIRouter, Depends, Form, Request
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import AppError
from app.models import ReportReason, User
from app.rate_limit import report_limiter
from app.routers.pages.common import error_messages
from app.schemas.reports import ReportIn
from app.services import reports as service
from app.templating import templates

router = APIRouter(prefix="/report", include_in_schema=False)

REASONS = {
    ReportReason.spam: "Spam or advertising",
    ReportReason.offensive: "Offensive or harassing",
    ReportReason.wrong_info: "Wrong or misleading information",
    ReportReason.privacy: "Shares someone's personal details",
    ReportReason.other: "Something else",
}


def form_page(request: Request, user: User, target, values: dict, errors: list[str] | None = None,
              sent: bool = False, status_code: int = 200):
    return templates.TemplateResponse(request, "report.html", {
        "user": user, "target": target, "label": service.label(target), "form": values, "errors": errors,
        "sent": sent, "reasons": REASONS, "back": service.LINKS[values["object_type"]].format(target.id),
    }, status_code=status_code)


@router.get("")
def report_page(request: Request, object_type: str, object_id: int, user: User = Depends(get_current_user),
                session: Session = Depends(get_session)):
    target = service.find_target(session, user, object_type, object_id)
    values = {"object_type": object_type, "object_id": object_id, "reason": "", "details": ""}
    return form_page(request, user, target, values)


@router.post("")
def report_submit(
    request: Request,
    object_type: str = Form(""),
    object_id: int = Form(0),
    reason: str = Form(""),
    details: str = Form(""),
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    target = service.find_target(session, user, object_type, object_id)
    values = {"object_type": object_type, "object_id": object_id, "reason": reason, "details": details}
    try:
        data = ReportIn(object_type=object_type, object_id=object_id, reason=reason, details=details or None)
        report_limiter.check(str(user.id))
        service.send(session, user, data.object_type, data.object_id, data.reason, data.details)
    except ValidationError as exc:
        return form_page(request, user, target, values, error_messages(exc), status_code=422)
    except AppError as exc:
        return form_page(request, user, target, values, [exc.detail], status_code=exc.status_code)
    return form_page(request, user, target, values, sent=True)
