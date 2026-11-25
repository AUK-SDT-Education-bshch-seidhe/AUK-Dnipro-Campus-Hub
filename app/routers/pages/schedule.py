from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import Conflict
from app.models import User
from app.services import courses as service
from app.templating import templates

router = APIRouter(include_in_schema=False)


def render(request: Request, session: Session, user: User, errors: list[str] | None = None, status_code: int = 200):
    mine = service.my_timetable(session, user)
    return templates.TemplateResponse(request, "schedule.html", {
        "user": user,
        "grid": service.week_grid(mine),
        "mine": mine,
        "courses": service.list_courses(session),
        "errors": errors or [],
    }, status_code=status_code)


@router.get("/schedule")
def schedule_page(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return render(request, session, user)


@router.post("/schedule/courses/{course_id}/add")
def add_course(request: Request, course_id: int, user: User = Depends(get_current_user),
               session: Session = Depends(get_session)):
    try:
        service.add_to_timetable(session, user, course_id)
    except Conflict as exc:
        # show the overlap on the schedule page itself, not on an error page
        return render(request, session, user, [exc.detail], exc.status_code)
    return RedirectResponse("/schedule", status.HTTP_303_SEE_OTHER)


@router.post("/schedule/courses/{course_id}/remove")
def remove_course(course_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    service.remove_from_timetable(session, user, course_id)
    return RedirectResponse("/schedule", status.HTTP_303_SEE_OTHER)
