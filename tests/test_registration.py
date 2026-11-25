from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models import Event, EventStatus, NotificationKind
from app.services import notifications
from tests.conftest import auth_headers, log_in


def event(session, title: str) -> Event:
    return session.scalar(select(Event).where(Event.title == title))


def promotions(session, user):
    # the seed has older notifications too
    return [n for n in notifications.list_for(session, user) if n.kind == NotificationKind.waitlist_promoted]


def my_status(client, user, event_id):
    body = client.get(f"/api/events/{event_id}", headers=auth_headers(user)).json()
    return body["my_status"], body["my_waitlist_position"]


def test_registration_needs_login(client, demo, session):
    career = event(session, "Career Fair Prep")
    assert client.post(f"/api/events/{career.id}/registration").status_code == 401
    assert client.delete(f"/api/events/{career.id}/registration").status_code == 401


def test_free_place_then_twice_is_409(client, session, demo):
    robotics = event(session, "Robotics night: line follower")
    h = auth_headers(demo["student"])
    r = client.post(f"/api/events/{robotics.id}/registration", headers=h)
    assert r.status_code == 201 and r.json()["my_status"] == "registered"
    assert client.post(f"/api/events/{robotics.id}/registration", headers=h).status_code == 409


def test_full_event_goes_to_waitlist(client, session, demo):
    # seed: Career Fair Prep has 2 places, both taken, staff is waitlist #1
    career = event(session, "Career Fair Prep")
    r = client.post(f"/api/events/{career.id}/registration", headers=auth_headers(demo["student"]))
    assert r.status_code == 201
    assert my_status(client, demo["student"], career.id) == ("waitlisted", 2)


def test_cancel_promotes_first_waitlisted_and_notifies(client, session, demo):
    career = event(session, "Career Fair Prep")
    client.post(f"/api/events/{career.id}/registration", headers=auth_headers(demo["student"]))

    r = client.delete(f"/api/events/{career.id}/registration", headers=auth_headers(demo["leader"]))
    assert r.status_code == 204
    # staff was first in the queue and gets the place; the student moves up to #1
    assert my_status(client, demo["staff"], career.id) == ("registered", None)
    assert my_status(client, demo["student"], career.id) == ("waitlisted", 1)
    [n] = promotions(session, demo["staff"])
    assert "Career Fair Prep" in n.message
    assert promotions(session, demo["student"]) == []


def test_leaving_waitlist_promotes_nobody(client, session, demo):
    career = event(session, "Career Fair Prep")
    client.delete(f"/api/events/{career.id}/registration", headers=auth_headers(demo["staff"]))
    assert my_status(client, demo["leader"], career.id) == ("registered", None)
    assert my_status(client, demo["staff"], career.id) == ("cancelled", None)
    assert promotions(session, demo["staff"]) == []


def test_register_again_goes_to_end_of_queue(client, session, demo):
    career = event(session, "Career Fair Prep")
    client.post(f"/api/events/{career.id}/registration", headers=auth_headers(demo["student"]))
    h = auth_headers(demo["staff"])
    client.delete(f"/api/events/{career.id}/registration", headers=h)
    client.post(f"/api/events/{career.id}/registration", headers=h)
    assert my_status(client, demo["student"], career.id) == ("waitlisted", 1)
    assert my_status(client, demo["staff"], career.id) == ("waitlisted", 2)


def test_closed_or_cancelled_event_refuses(client, session, demo):
    robotics = event(session, "Robotics night: line follower")
    h = auth_headers(demo["student"])
    robotics.registration_deadline = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    assert client.post(f"/api/events/{robotics.id}/registration", headers=h).status_code == 422

    robotics.registration_deadline = robotics.starts_at
    robotics.status = EventStatus.cancelled
    session.commit()
    assert client.post(f"/api/events/{robotics.id}/registration", headers=h).status_code == 409


def test_cancel_without_registration_is_404(client, session, demo):
    robotics = event(session, "Robotics night: line follower")
    r = client.delete(f"/api/events/{robotics.id}/registration", headers=auth_headers(demo["student"]))
    assert r.status_code == 404


def test_register_from_the_page(client, session, demo):
    robotics = event(session, "Robotics night: line follower")
    log_in(client, demo["student"])
    assert "Register" in client.get(f"/events/{robotics.id}").text
    r = client.post(f"/events/{robotics.id}/register")
    assert (r.status_code, r.headers["location"]) == (303, f"/events/{robotics.id}")
    assert "Cancel my place" in client.get(f"/events/{robotics.id}").text
