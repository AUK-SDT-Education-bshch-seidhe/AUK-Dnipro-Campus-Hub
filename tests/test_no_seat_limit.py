from sqlalchemy import select

from app.models import Event, NotificationKind, RegistrationStatus, Role
from tests.conftest import auth_headers, log_in
from tests.test_event_edit import edit_body, join, notified, statuses
from tests.test_organizer import event_body, make_club, make_event

FORM = {
    "title": "Open lecture", "description": "Anyone can come.", "location": "Hall A",
    "starts_at": "2099-03-02T10:00", "ends_at": "2099-03-02T12:00",
    "registration_deadline": "2099-03-01T18:00", "capacity": "", "club_id": "",
}


def test_api_creates_an_event_with_no_limit(client, make_user):
    staff = make_user("staff", Role.staff)
    r = client.post("/api/events", json=event_body(capacity=None), headers=auth_headers(staff))
    assert r.status_code == 201, r.text
    assert r.json()["capacity"] is None
    # a limit, when given, must still be positive
    r = client.post("/api/events", json=event_body(capacity=0), headers=auth_headers(staff))
    assert r.status_code == 422


def test_everyone_gets_a_place(client, session, make_user):
    staff = make_user("staff", Role.staff)
    event = make_event(session, staff, capacity=None)
    students = [make_user(f"student{i}") for i in range(3)]
    for student in students:
        r = client.post(f"/api/events/{event.id}/registration", headers=auth_headers(student))
        assert r.status_code == 201, r.text
    assert set(statuses(session, event).values()) == {RegistrationStatus.registered}


def test_removing_the_limit_lets_the_whole_waitlist_in(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader), capacity=1)
    a, b, c = make_user("a"), make_user("b"), make_user("c")
    join(session, event, a)
    join(session, event, b, c, status=RegistrationStatus.waitlisted)
    r = client.put(f"/api/events/{event.id}", json=edit_body(capacity=None), headers=auth_headers(leader))
    assert r.status_code == 200, r.text
    assert set(statuses(session, event).values()) == {RegistrationStatus.registered}
    assert notified(session, NotificationKind.waitlist_promoted) == {b.id, c.id}


def test_a_new_limit_cant_be_below_the_people_going(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader), capacity=None)
    join(session, event, make_user("a"), make_user("b"))
    r = client.put(f"/api/events/{event.id}", json=edit_body(capacity=1), headers=auth_headers(leader))
    assert r.status_code == 422
    r = client.put(f"/api/events/{event.id}", json=edit_body(capacity=2), headers=auth_headers(leader))
    assert r.status_code == 200, r.text
    # now it is full: the next one waits
    late = make_user("late")
    assert client.post(f"/api/events/{event.id}/registration", headers=auth_headers(late)).status_code == 201
    assert statuses(session, event)[late.id] == RegistrationStatus.waitlisted


def test_empty_capacity_in_the_form_means_no_limit(client, session, make_user):
    staff = make_user("staff", Role.staff)
    log_in(client, staff)
    assert client.post("/events/new", data=FORM).status_code == 303
    event = session.scalar(select(Event).where(Event.title == "Open lecture"))
    assert event.capacity is None
    # the edit form keeps the field empty
    assert 'name="capacity" type="number" min="1" value=""' in client.get(f"/events/{event.id}/edit").text


def test_pages_say_how_many_are_going(client, session, make_user):
    staff, student = make_user("staff", Role.staff), make_user("student")
    event = make_event(session, staff, capacity=None)
    join(session, event, student)
    log_in(client, make_user("viewer"))
    detail = client.get(f"/events/{event.id}").text
    assert "1 going, no limit" in detail and "Open, no limit" in detail
    assert "Join the waitlist" not in detail
    assert "1</b> going, no limit" in client.get("/events").text
