from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.errors import NotFound
from app.models import Course, TimetableEntry, User


def list_courses(session: Session) -> list[Course]:
    stmt = select(Course).options(selectinload(Course.meetings)).order_by(Course.code)
    return list(session.scalars(stmt))


def get_course(session: Session, course_id: int) -> Course:
    course = session.get(Course, course_id, options=[selectinload(Course.meetings)])
    if course is None:
        raise NotFound("Course not found")
    return course


def my_timetable(session: Session, user: User) -> list[Course]:
    stmt = (
        select(Course)
        .join(TimetableEntry, TimetableEntry.course_id == Course.id)
        .where(TimetableEntry.user_id == user.id)
        .options(selectinload(Course.meetings))
        .order_by(Course.code)
    )
    return list(session.scalars(stmt))


def week_grid(courses: list[Course]) -> dict[int, list[tuple]]:
    # weekday (1 = Monday) -> [(meeting, course)] sorted by start time, for the schedule page
    grid = {day: [] for day in range(1, 6)}
    for course in courses:
        for m in course.meetings:
            grid.setdefault(m.weekday, []).append((m, course))
    for day in grid.values():
        day.sort(key=lambda pair: pair[0].start_time)
    return grid
