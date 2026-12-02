from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models import (Club, ClubCategory, ClubStatus, Course, CourseMeeting, Event, EventRegistration,
                        EventStatus, RegistrationStatus, Role, TimetableEntry)
from app.services import courses as course_service
from tests.conftest import auth_headers, log_in

CAMPUS = ZoneInfo("Europe/Kyiv")
FUTURE = datetime(2099, 3, 2, 10, 0, tzinfo=CAMPUS)


def event_body(club_id=None, starts=FUTURE, **overrides):
    body = {
        "title": "Robotics open day",
        "description": "Bring a laptop.",
        "location": "Room 204",
        "starts_at": starts.isoformat(),
        "ends_at": (starts + timedelta(hours=2)).isoformat(),
        "registration_deadline": (starts - timedelta(days=1)).isoformat(),
        "capacity": 20,
        "club_id": club_id,
    }
    body.update(overrides)
    return body


def make_club(session, leader, name="Robotics & Code Club"):
    club = Club(
        name=name, description="Build things.", category=list(ClubCategory)[0], status=ClubStatus.approved,
        requested_by=leader.id, leader_id=leader.id,
    )
    session.add(club)
    session.commit()
    return club


def make_event(session, creator, club=None, starts=FUTURE, capacity=2):
    event = Event(
        club_id=club.id if club else None, created_by=creator.id, title="Career Fair Prep",
        description="Practice.", location="Hall A", starts_at=starts, ends_at=starts + timedelta(hours=1),
        registration_deadline=starts - timedelta(days=1), capacity=capacity, status=EventStatus.published,
    )
    session.add(event)
    session.commit()
    return event


def test_leader_creates_club_event_published(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    response = client.post("/api/events", json=event_body(club.id), headers=auth_headers(leader))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "published"
    assert body["club"]["id"] == club.id
    assert body["places_taken"] == 0


def test_student_and_foreign_leader_cannot_create(client, session, make_user):
    student = make_user("student")
    leader = make_user("leader", Role.club_leader)
    other = make_user("other", Role.club_leader)
    club = make_club(session, leader)
    assert client.post("/api/events", json=event_body(club.id), headers=auth_headers(student)).status_code == 403
    assert client.post("/api/events", json=event_body(club.id), headers=auth_headers(other)).status_code == 403


def test_staff_creates_official_event_and_only_staff_can(client, session, make_user):
    staff = make_user("staff", Role.staff)
    leader = make_user("leader", Role.club_leader)
    assert client.post("/api/events", json=event_body(), headers=auth_headers(leader)).status_code == 403
    response = client.post("/api/events", json=event_body(), headers=auth_headers(staff))
    assert response.status_code == 201
    assert response.json()["club"] is None


def test_invalid_times_are_rejected(client, session, make_user):
    staff = make_user("staff", Role.staff)
    body = event_body(starts=FUTURE, ends_at=None)
    body["ends_at"] = (FUTURE - timedelta(hours=1)).isoformat()
    response = client.post("/api/events", json=body, headers=auth_headers(staff))
    assert response.status_code == 422
    assert "end after it starts" in response.json()["detail"]


def test_create_form_page(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    log_in(client, leader)
    assert client.get("/events/new").status_code == 200
    data = {
        "title": "Hackathon", "description": "Overnight.", "location": "Lab 3",
        "starts_at": "2099-03-02T10:00", "ends_at": "2099-03-02T12:00",
        "registration_deadline": "2099-03-01T18:00", "capacity": "30", "club_id": str(club.id),
    }
    response = client.post("/events/new", data=data)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/events/")
    event = session.scalar(select(Event).where(Event.title == "Hackathon"))
    assert event is not None and event.status == EventStatus.published


def test_create_form_shows_errors(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    make_club(session, leader)
    log_in(client, leader)
    response = client.post("/events/new", data={
        "title": "", "description": "x", "location": "Lab", "starts_at": "2099-03-02T10:00",
        "ends_at": "2099-03-02T12:00", "registration_deadline": "2099-03-01T18:00", "capacity": "0",
        "club_id": "",
    })
    assert response.status_code == 422
    assert "Title" in response.text


def test_organizer_cancels_once(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    student = make_user("student")
    club = make_club(session, leader)
    event = make_event(session, leader, club)
    assert client.post(f"/api/events/{event.id}/cancel", headers=auth_headers(student)).status_code == 403
    response = client.post(f"/api/events/{event.id}/cancel", headers=auth_headers(leader))
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert client.post(f"/api/events/{event.id}/cancel", headers=auth_headers(leader)).status_code == 409


def test_attendees_are_for_organizers_and_ordered_waitlist(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    event = make_event(session, leader, club)
    first = make_user("first")
    second = make_user("second")
    session.add_all([
        EventRegistration(event_id=event.id, user_id=first.id, status=RegistrationStatus.registered),
        EventRegistration(event_id=event.id, user_id=second.id, status=RegistrationStatus.waitlisted),
    ])
    session.commit()
    assert client.get(f"/api/events/{event.id}/registrations", headers=auth_headers(first)).status_code == 403
    rows = client.get(f"/api/events/{event.id}/registrations", headers=auth_headers(leader)).json()
    assert [r["user"]["full_name"] for r in rows] == ["First", "Second"]
    assert rows[0]["waitlist_position"] is None
    assert rows[1]["waitlist_position"] == 1


def test_manage_page_access(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    student = make_user("student")
    club = make_club(session, leader)
    event = make_event(session, leader, club)
    log_in(client, student)
    assert client.get(f"/events/{event.id}/manage").status_code == 403
    log_in(client, leader)
    page = client.get(f"/events/{event.id}/manage")
    assert page.status_code == 200
    assert "Cancel event" in page.text


def test_list_shows_create_only_to_organizers(client, session, make_user):
    student = make_user("student")
    leader = make_user("leader", Role.club_leader)
    log_in(client, student)
    assert "/events/new" not in client.get("/events").text
    log_in(client, leader)
    assert "/events/new" in client.get("/events").text


def test_course_management_is_staff_only(client, session, make_user):
    staff = make_user("staff", Role.staff)
    student = make_user("student")
    body = {
        "code": "SDT 208", "title": "Software design", "description": None, "instructor": "Dr. Shevchenko",
        "room": "B-12", "meetings": [{"weekday": 1, "start_time": "09:00:00", "end_time": "10:30:00"}],
    }
    assert client.post("/api/courses", json=body, headers=auth_headers(student)).status_code == 403
    created = client.post("/api/courses", json=body, headers=auth_headers(staff))
    assert created.status_code == 201
    course_id = created.json()["id"]
    assert client.post("/api/courses", json=body, headers=auth_headers(staff)).status_code == 409
    body["room"] = "C-01"
    body["meetings"] = [{"weekday": 3, "start_time": "11:00:00", "end_time": "12:00:00"}]
    updated = client.put(f"/api/courses/{course_id}", json=body, headers=auth_headers(staff))
    assert updated.status_code == 200
    assert updated.json()["room"] == "C-01"
    assert [m["weekday"] for m in updated.json()["meetings"]] == [3]
    assert client.delete(f"/api/courses/{course_id}", headers=auth_headers(staff)).status_code == 204
    assert client.get(f"/api/courses/{course_id}", headers=auth_headers(student)).status_code == 404


def test_course_form_pages(client, session, make_user):
    staff = make_user("staff", Role.staff)
    student = make_user("student")
    log_in(client, student)
    assert client.get("/courses/new").status_code == 403
    log_in(client, staff)
    assert client.get("/courses/new").status_code == 200
    response = client.post("/courses/new", data={
        "code": "SDT 300", "title": "Ethics", "description": "", "instructor": "Dr. Koval", "room": "A-2",
        "meeting_weekday": ["2", "4"], "meeting_start": ["13:00", ""], "meeting_end": ["14:30", ""],
    })
    assert response.status_code == 303
    course = session.scalar(select(Course).where(Course.code == "SDT 300"))
    assert [m.weekday for m in course.meetings] == [2]
    bad = client.post("/courses/new", data={
        "code": "SDT 301", "title": "Bad", "description": "", "instructor": "Dr. Koval", "room": "",
        "meeting_weekday": ["2"], "meeting_start": ["15:00"], "meeting_end": ["14:00"],
    })
    assert bad.status_code == 422
    assert "end after it starts" in bad.text
    delete = client.post(f"/courses/{course.id}/delete")
    assert delete.status_code == 303
    assert session.scalar(select(Course).where(Course.code == "SDT 300")) is None


def test_schedule_flags_event_clashing_with_class(client, session, make_user):
    staff = make_user("staff", Role.staff)
    student = make_user("student")
    # the week view shows events of the next 7 days, so use a day two days from now
    day = datetime.now(CAMPUS).date() + timedelta(days=2)
    course = Course(code="SDT 208", title="Software design", instructor="Dr. Shevchenko", room="B-12")
    course.meetings.append(CourseMeeting(weekday=day.isoweekday(), start_time=datetime.strptime("09:00", "%H:%M").time(),
                                         end_time=datetime.strptime("10:30", "%H:%M").time()))
    session.add(course)
    session.commit()
    session.add(TimetableEntry(user_id=student.id, course_id=course.id))
    event = make_event(session, staff, None, starts=datetime(day.year, day.month, day.day, 10, 0, tzinfo=CAMPUS))
    event.capacity = 5
    session.add(EventRegistration(event_id=event.id, user_id=student.id, status=RegistrationStatus.registered))
    session.commit()

    week, clash_count = course_service.week_view(session, student)
    assert clash_count == 1
    assert {item["kind"] for item in week[day.isoweekday()]} == {"class", "event"}
    assert all(item["clash"] for item in week[day.isoweekday()])

    log_in(client, student)
    assert client.get("/schedule").status_code == 200


def test_event_in_the_past_is_refused(client, make_user):
    staff = make_user("staff", Role.staff)
    past = datetime.now(CAMPUS) - timedelta(days=1)
    r = client.post("/api/events", json=event_body(starts=past), headers=auth_headers(staff))
    assert r.status_code == 422 and r.json()["detail"] == "The event must start in the future"


def test_cancelled_event_notifies_registered_and_waiting(client, session, make_user):
    from app.models import NotificationKind
    from app.services import notifications

    staff = make_user("staff", Role.staff)
    going, waiting, gone = make_user("going"), make_user("waiting"), make_user("gone")
    event = make_event(session, staff)
    for user, status in ((going, RegistrationStatus.registered), (waiting, RegistrationStatus.waitlisted),
                         (gone, RegistrationStatus.cancelled)):
        session.add(EventRegistration(event_id=event.id, user_id=user.id, status=status))
    session.commit()

    assert client.post(f"/api/events/{event.id}/cancel", headers=auth_headers(staff)).status_code == 200
    for user, expected in ((going, 1), (waiting, 1), (gone, 0)):
        kinds = [n.kind for n in notifications.list_for(session, user)]
        assert kinds == [NotificationKind.event_cancelled] * expected, user.full_name


def test_organizer_sees_attendees_on_the_event_page(client, session, demo):
    career = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    log_in(client, demo["staff"])  # the organizer
    page = client.get(f"/events/{career.id}").text
    assert "Second Student" in page and "Waitlist" in page
    assert "You organize" in client.get("/events").text

    log_in(client, demo["student"])  # not the organizer: only the number of places
    page = client.get(f"/events/{career.id}").text
    assert "Second Student" not in page and "You organize" not in client.get("/events").text


def test_leader_sees_club_events_on_the_manage_page(client, session, demo):
    robotics = session.scalar(select(Club).where(Club.name == "Robotics & Code Club"))
    log_in(client, demo["leader"])
    page = client.get(f"/clubs/{robotics.id}/manage").text
    assert "Robotics night" in page and f"/events/new?club_id={robotics.id}" in page
    form = client.get(f"/events/new?club_id={robotics.id}").text
    assert f'<option value="{robotics.id}" selected' in form
