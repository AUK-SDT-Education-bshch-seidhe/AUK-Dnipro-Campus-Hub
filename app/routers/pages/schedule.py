from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.services import courses as service
from app.templating import templates

router = APIRouter(include_in_schema=False)


@router.get("/schedule")
def schedule_page(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    mine = service.my_timetable(session, user)
    return templates.TemplateResponse(request, "schedule.html", {
        "user": user,
        "grid": service.week_grid(mine),
        "mine": mine,
        "courses": service.list_courses(session),
    })
