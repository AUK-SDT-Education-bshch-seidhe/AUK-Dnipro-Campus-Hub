from calendar import day_name

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.errors import Conflict, NotFound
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


def overlaps(a_start, a_end, b_start, b_end) -> bool:
    # works for times and datetimes; touching ends (10:00-11:00 and 11:00-12:00) is not an overlap
    return a_start < b_end and b_start < a_end


def add_to_timetable(session: Session, user: User, course_id: int) -> Course:
    # FR-18: a course that overlaps one already in my timetable is refused
    course = get_course(session, course_id)
    mine = my_timetable(session, user)

    if course in mine:
        raise Conflict("This course is already in your schedule")

    for meeting in course.meetings:
        for my_course in mine:
            for my_meeting in my_course.meetings:
                if meeting.weekday == my_meeting.weekday and overlaps(
                    meeting.start_time, meeting.end_time, my_meeting.start_time, my_meeting.end_time
                ):
                    raise Conflict(
                        f"Overlaps with {my_course.code} on {day_name[meeting.weekday - 1]} "
                        f"{my_meeting.start_time.strftime('%H:%M')}–{my_meeting.end_time.strftime('%H:%M')}"
                    )

    session.add(TimetableEntry(user_id=user.id, course_id=course.id))
    session.commit()
    return course


def remove_from_timetable(session: Session, user: User, course_id: int) -> None:
    entry = session.get(TimetableEntry, (user.id, course_id))
    if entry is None:
        raise NotFound("This course is not in your schedule")
    session.delete(entry)
    session.commit()
