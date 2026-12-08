from datetime import timedelta

from sqlalchemy import select

from app.models import EventRegistration, Notification, NotificationKind, RegistrationStatus, Role
from tests.conftest import auth_headers, log_in
from tests.test_organizer import FUTURE, event_body, make_club, make_event


def edit_body(**overrides):
    body = event_body(**overrides)
    body.pop("club_id")
    return body


def join(session, event, *users, status=RegistrationStatus.registered):
    for user in users:
        session.add(EventRegistration(event_id=event.id, user_id=user.id, status=status))
    session.commit()


def statuses(session, event):
    session.expire_all()
    rows = session.scalars(select(EventRegistration).where(EventRegistration.event_id == event.id))
    return {row.user_id: row.status for row in rows}


def notified(session, kind=NotificationKind.event_changed):
    session.expire_all()
    return set(session.scalars(select(Notification.user_id).where(Notification.kind == kind)))


def test_organizer_edits_the_event(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    response = client.put(f"/api/events/{event.id}", json=edit_body(title="New title"), headers=auth_headers(leader))
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "New title"
    assert response.json()["edited_at"] is not None


def test_other_people_cant_edit(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    student = make_user("student")
    event = make_event(session, leader, make_club(session, leader))
    response = client.put(f"/api/events/{event.id}", json=edit_body(), headers=auth_headers(student))
    assert response.status_code == 403


def test_cancelled_event_cant_be_edited(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    client.post(f"/api/events/{event.id}/cancel", headers=auth_headers(leader))
    response = client.put(f"/api/events/{event.id}", json=edit_body(), headers=auth_headers(leader))
    assert response.status_code == 409


def test_capacity_cant_go_below_the_registered(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader), capacity=3)
    join(session, event, make_user("a"), make_user("b"))
    response = client.put(f"/api/events/{event.id}", json=edit_body(capacity=1), headers=auth_headers(leader))
    assert response.status_code == 422
    assert "2" in response.json()["detail"]


def test_more_places_move_the_waitlist_up(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    a, b, c, d = (make_user(name) for name in "abcd")
    event = make_event(session, leader, make_club(session, leader), capacity=1)
    join(session, event, a)
    join(session, event, b, c, d, status=RegistrationStatus.waitlisted)
    response = client.put(f"/api/events/{event.id}", json=edit_body(capacity=3), headers=auth_headers(leader))
    assert response.status_code == 200, response.text
    # b and c waited longest; d still waits
    assert statuses(session, event) == {
        a.id: RegistrationStatus.registered, b.id: RegistrationStatus.registered,
        c.id: RegistrationStatus.registered, d.id: RegistrationStatus.waitlisted,
    }
    assert notified(session, NotificationKind.waitlist_promoted) == {b.id, c.id}


def test_new_time_notifies_everyone_going(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    going, waiting, left = make_user("going"), make_user("waiting"), make_user("left")
    event = make_event(session, leader, make_club(session, leader), capacity=1)
    join(session, event, going)
    join(session, event, waiting, status=RegistrationStatus.waitlisted)
    join(session, event, left, status=RegistrationStatus.cancelled)
    later = FUTURE + timedelta(days=1)
    response = client.put(f"/api/events/{event.id}", json=edit_body(starts=later, capacity=1),
                          headers=auth_headers(leader))
    assert response.status_code == 200, response.text
    assert notified(session) == {going.id, waiting.id}


def test_new_place_notifies(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    going = make_user("going")
    event = make_event(session, leader, make_club(session, leader))
    join(session, event, going)
    body = edit_body(location="Room 101", capacity=2)
    body.update(starts_at=event.starts_at.isoformat(), ends_at=event.ends_at.isoformat(),
                registration_deadline=event.registration_deadline.isoformat())
    client.put(f"/api/events/{event.id}", json=body, headers=auth_headers(leader))
    assert notified(session) == {going.id}


def test_text_fix_notifies_no_one(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    going = make_user("going")
    event = make_event(session, leader, make_club(session, leader))
    join(session, event, going)
    body = edit_body(title="Career Fair Prep (fixed typo)", description="Practice more.", location=event.location,
                     capacity=5)
    body.update(starts_at=event.starts_at.isoformat(), ends_at=event.ends_at.isoformat(),
                registration_deadline=event.registration_deadline.isoformat())
    response = client.put(f"/api/events/{event.id}", json=body, headers=auth_headers(leader))
    assert response.status_code == 200, response.text
    assert notified(session) == set()


def test_edit_page_saves_and_shows_edited(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    log_in(client, leader)
    page = client.get(f"/events/{event.id}/edit")
    assert page.status_code == 200
    # the form is filled with the event in campus time
    assert 'value="2099-03-02T10:00"' in page.text
    form = {"title": "Career Fair Prep", "description": "Practice.", "location": "Hall B",
            "starts_at": "2099-03-02T10:00", "ends_at": "2099-03-02T11:00",
            "registration_deadline": "2099-03-01T10:00", "capacity": "2"}
    response = client.post(f"/events/{event.id}/edit", data=form)
    assert response.status_code == 303
    detail = client.get(f"/events/{event.id}").text
    assert "Hall B" in detail and "Edited" in detail


def test_edit_page_shows_errors(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    log_in(client, leader)
    form = {"title": "x", "description": "y", "location": "z", "starts_at": "2099-03-02T10:00",
            "ends_at": "2099-03-02T09:00", "registration_deadline": "2099-03-01T10:00", "capacity": "2"}
    response = client.post(f"/events/{event.id}/edit", data=form)
    assert response.status_code == 422
    assert "must end after it starts" in response.text


def test_manage_page_links_to_edit(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    log_in(client, leader)
    assert f'href="/events/{event.id}/edit"' in client.get(f"/events/{event.id}/manage").text
