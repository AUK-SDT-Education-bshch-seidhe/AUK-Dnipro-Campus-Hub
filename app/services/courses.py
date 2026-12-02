from calendar import day_name
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.errors import Conflict, NotFound, ValidationFailed
from app.models import Course, CourseMeeting, RegistrationStatus, TimetableEntry, User
from app.schemas.courses import CourseIn, MeetingIn
from app.services import events as event_service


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


def _item(kind: str, start, end, title: str, subtitle: str, place: str | None, href: str | None) -> dict:
    return {
        "kind": kind, "start": start, "end": end, "title": title,
        "subtitle": subtitle, "place": place, "href": href, "clash": False,
    }


def week_view(session: Session, user: User) -> tuple[dict[int, list[dict]], int]:
    # FR-19: weekday -> my classes and the events of the next 7 days I'm going to;
    # an event that overlaps something on the same day is flagged as a clash
    campus = ZoneInfo(settings.campus_timezone)
    week: dict[int, list[dict]] = {day: [] for day in range(1, 8)}

    for course in my_timetable(session, user):
        for meeting in course.meetings:
            week[meeting.weekday].append(_item(
                "class", meeting.start_time, meeting.end_time,
                f"{course.code}, {course.title}", course.instructor, course.room, None,
            ))

    now = datetime.now(UTC)
    for event in event_service.list_events(session, user, start=now, end=now + timedelta(days=7)):
        if event.my_status != RegistrationStatus.registered and event.created_by != user.id:
            continue
        local_start = event.starts_at.astimezone(campus)
        local_end = event.ends_at.astimezone(campus)
        # an event that runs past midnight is drawn to the end of its first day
        end = local_end.time() if local_end.date() == local_start.date() else time(23, 59)
        week[local_start.isoweekday()].append(_item(
            "event", local_start.time(), end, event.title,
            event.club.name if event.club else "AUK official", event.location, f"/events/{event.id}",
        ))

    clash_count = 0
    for items in week.values():
        items.sort(key=lambda i: i["start"])
        for event_item in [i for i in items if i["kind"] == "event"]:
            for other in items:
                if other is not event_item and overlaps(event_item["start"], event_item["end"],
                                                        other["start"], other["end"]):
                    event_item["clash"] = True
                    other["clash"] = True
        clash_count += sum(1 for i in items if i["kind"] == "event" and i["clash"])
    return week, clash_count


def _meetings(meetings: list[MeetingIn]) -> list[CourseMeeting]:
    days = [m.weekday for m in meetings]
    if len(days) != len(set(days)):
        raise ValidationFailed("A course can have only one meeting per weekday")
    result = []
    for m in meetings:
        if m.end_time <= m.start_time:
            raise ValidationFailed("Each class must end after it starts")
        result.append(CourseMeeting(weekday=m.weekday, start_time=m.start_time, end_time=m.end_time))
    return result


def _ensure_free_code(session: Session, code: str, except_id: int | None = None) -> None:
    stmt = select(Course.id).where(Course.code == code)
    if except_id is not None:
        stmt = stmt.where(Course.id != except_id)
    if session.scalar(stmt) is not None:
        raise Conflict(f"A course with code {code} already exists")


def create_course(session: Session, data: CourseIn) -> Course:
    # FR-17: staff manage courses (the role is checked on the route)
    _ensure_free_code(session, data.code)
    course = Course(
        code=data.code,
        title=data.title,
        description=data.description or None,
        instructor=data.instructor,
        room=data.room or None,
        meetings=_meetings(data.meetings),
    )
    session.add(course)
    session.commit()
    return get_course(session, course.id)


def update_course(session: Session, course_id: int, data: CourseIn) -> Course:
    course = get_course(session, course_id)
    _ensure_free_code(session, data.code, except_id=course_id)
    meetings = _meetings(data.meetings)
    course.code = data.code
    course.title = data.title
    course.description = data.description or None
    course.instructor = data.instructor
    course.room = data.room or None
    # meetings are replaced as a whole; flush first so the old (course, weekday) keys are gone
    course.meetings.clear()
    session.flush()
    course.meetings.extend(meetings)
    session.commit()
    return get_course(session, course_id)


def delete_course(session: Session, course_id: int) -> None:
    course = get_course(session, course_id)
    session.delete(course)
    session.commit()
