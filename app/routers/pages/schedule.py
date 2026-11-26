from datetime import time

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user, require_role
from app.errors import Conflict, ValidationFailed
from app.models import Role, User
from app.permissions import has_role
from app.schemas.courses import CourseIn, MeetingIn
from app.services import courses as service
from app.templating import templates

router = APIRouter(include_in_schema=False)
# FR-17: course management is for staff and admins
staff_only = require_role(Role.staff, Role.admin)
# empty meeting rows on the course form
MIN_ROWS = 4


def _messages(exc: ValidationError) -> list[str]:
    return [f"{str(error['loc'][-1]).replace('_', ' ').capitalize()}: {error['msg'].removeprefix('Value error, ')}"
            for error in exc.errors()]


def _pad(rows: list[dict]) -> list[dict]:
    rows = list(rows)
    while len(rows) < MIN_ROWS:
        rows.append({"weekday": "1", "start": "", "end": ""})
    return rows


def _course_values(course=None) -> dict:
    if course is None:
        return {"code": "", "title": "", "description": "", "instructor": "", "room": ""}
    return {
        "code": course.code,
        "title": course.title,
        "description": course.description or "",
        "instructor": course.instructor,
        "room": course.room or "",
    }


def _course_rows(course) -> list[dict]:
    return _pad([
        {"weekday": str(m.weekday), "start": m.start_time.strftime("%H:%M"), "end": m.end_time.strftime("%H:%M")}
        for m in course.meetings
    ])


def _course_page(request: Request, user: User, course, values: dict, rows: list[dict], errors: list[str],
                 action: str, status_code: int = 200):
    return templates.TemplateResponse(request, "courses/form.html", {
        "user": user,
        "course": course,
        "form": values,
        "meetings": _pad(rows),
        "errors": errors,
        "action": action,
    }, status_code=status_code)


def _meeting_rows(weekdays: list[str], starts: list[str], ends: list[str]) -> list[dict]:
    return [{"weekday": d, "start": s, "end": e} for d, s, e in zip(weekdays, starts, ends)]


def _parse_meetings(rows: list[dict]) -> list[MeetingIn]:
    meetings = []
    for row in rows:
        if not row["start"].strip() and not row["end"].strip():
            continue
        try:
            meetings.append(MeetingIn(
                weekday=int(row["weekday"]),
                start_time=time.fromisoformat(row["start"]),
                end_time=time.fromisoformat(row["end"]),
            ))
        except ValueError:
            raise ValueError("Each class needs a valid start and end time")
        except ValidationError as exc:
            raise ValueError(_messages(exc)[0])
    return meetings


def render(request: Request, session: Session, user: User, errors: list[str] | None = None, status_code: int = 200):
    week, clash_count = service.week_view(session, user)
    return templates.TemplateResponse(request, "schedule.html", {
        "user": user,
        "week": week,
        "mine": service.my_timetable(session, user),
        "courses": service.list_courses(session),
        "can_manage_courses": has_role(user, Role.staff, Role.admin),
        "clash_count": clash_count,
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


@router.get("/courses/new")
def new_course_page(request: Request, user: User = Depends(staff_only)):
    return _course_page(request, user, None, _course_values(), [], [], "/courses/new")


@router.post("/courses/new")
def create_course_submit(
    request: Request,
    code: str = Form(""),
    title: str = Form(""),
    description: str = Form(""),
    instructor: str = Form(""),
    room: str = Form(""),
    meeting_weekday: list[str] = Form(default=[]),
    meeting_start: list[str] = Form(default=[]),
    meeting_end: list[str] = Form(default=[]),
    user: User = Depends(staff_only),
    session: Session = Depends(get_session),
):
    values = {"code": code, "title": title, "description": description, "instructor": instructor, "room": room}
    rows = _meeting_rows(meeting_weekday, meeting_start, meeting_end)
    try:
        data = CourseIn(
            code=code.strip(), title=title.strip(), description=description.strip(),
            instructor=instructor.strip(), room=room.strip(), meetings=_parse_meetings(rows),
        )
    except ValidationError as exc:
        return _course_page(request, user, None, values, rows, _messages(exc), "/courses/new", 422)
    except ValueError as exc:
        return _course_page(request, user, None, values, rows, [str(exc)], "/courses/new", 422)
    try:
        service.create_course(session, data)
    except (Conflict, ValidationFailed) as exc:
        return _course_page(request, user, None, values, rows, [exc.detail], "/courses/new", 422)
    return RedirectResponse("/schedule", status_code=303)


@router.get("/courses/{course_id}/edit")
def edit_course_page(request: Request, course_id: int, user: User = Depends(staff_only),
                     session: Session = Depends(get_session)):
    course = service.get_course(session, course_id)
    return _course_page(request, user, course, _course_values(course), _course_rows(course), [],
                        f"/courses/{course_id}/edit")


@router.post("/courses/{course_id}/edit")
def edit_course_submit(
    request: Request,
    course_id: int,
    code: str = Form(""),
    title: str = Form(""),
    description: str = Form(""),
    instructor: str = Form(""),
    room: str = Form(""),
    meeting_weekday: list[str] = Form(default=[]),
    meeting_start: list[str] = Form(default=[]),
    meeting_end: list[str] = Form(default=[]),
    user: User = Depends(staff_only),
    session: Session = Depends(get_session),
):
    course = service.get_course(session, course_id)
    values = {"code": code, "title": title, "description": description, "instructor": instructor, "room": room}
    rows = _meeting_rows(meeting_weekday, meeting_start, meeting_end)
    action = f"/courses/{course_id}/edit"
    try:
        data = CourseIn(
            code=code.strip(), title=title.strip(), description=description.strip(),
            instructor=instructor.strip(), room=room.strip(), meetings=_parse_meetings(rows),
        )
    except ValidationError as exc:
        return _course_page(request, user, course, values, rows, _messages(exc), action, 422)
    except ValueError as exc:
        return _course_page(request, user, course, values, rows, [str(exc)], action, 422)
    try:
        service.update_course(session, course_id, data)
    except (Conflict, ValidationFailed) as exc:
        return _course_page(request, user, course, values, rows, [exc.detail], action, 422)
    return RedirectResponse("/schedule", status_code=303)


@router.post("/courses/{course_id}/delete")
def delete_course_submit(course_id: int, user: User = Depends(staff_only), session: Session = Depends(get_session)):
    service.delete_course(session, course_id)
    return RedirectResponse("/schedule", status_code=303)
