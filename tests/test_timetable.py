from datetime import time

from sqlalchemy import select

from app.models import Course, CourseMeeting
from app.services.courses import overlaps
from tests.conftest import auth_headers, log_in


def course(session, code: str) -> Course:
    return session.scalar(select(Course).where(Course.code == code))


def new_course(session, code: str, weekday: int, start: time, end: time) -> Course:
    c = Course(code=code, title="Test course", instructor="Test Teacher",
               meetings=[CourseMeeting(weekday=weekday, start_time=start, end_time=end)])
    session.add(c)
    session.commit()
    return c


def test_overlaps():
    assert overlaps(time(10), time(11), time(10, 30), time(12))
    assert overlaps(time(10), time(12), time(10, 30), time(11))
    # touching ends is not an overlap
    assert not overlaps(time(10), time(11), time(11), time(12))
    assert not overlaps(time(9), time(10), time(14), time(15))


def test_timetable_writes_need_login(client, session, demo):
    c = course(session, "SDT 250")
    assert client.post(f"/api/timetable/me/{c.id}").status_code == 401
    assert client.delete(f"/api/timetable/me/{c.id}").status_code == 401


def test_add_overlapping_course_is_409(client, session, demo):
    # seed: the student has SDT 208 on Monday 14:30-15:45
    clash = new_course(session, "SDT 299", 1, time(15), time(16))
    r = client.post(f"/api/timetable/me/{clash.id}", headers=auth_headers(demo["student"]))
    assert r.status_code == 409
    assert r.json()["detail"] == "Overlaps with SDT 208 on Monday 14:30–15:45"


def test_add_remove_and_add_again(client, session, demo):
    free = new_course(session, "SDT 298", 1, time(15, 45), time(17))
    h = auth_headers(demo["student"])
    url = f"/api/timetable/me/{free.id}"
    assert client.post(url, headers=h).status_code == 201
    assert client.post(url, headers=h).status_code == 409
    assert client.delete(url, headers=h).status_code == 204
    assert client.delete(url, headers=h).status_code == 404
    assert client.post(url, headers=h).status_code == 201


def test_overlap_shown_on_schedule_page(client, session, demo):
    clash = new_course(session, "SDT 299", 1, time(15), time(16))
    log_in(client, demo["student"])
    r = client.post(f"/schedule/courses/{clash.id}/add")
    assert r.status_code == 409
    assert "Overlaps with SDT 208 on Monday 14:30–15:45" in r.text
