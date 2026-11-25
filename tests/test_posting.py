from sqlalchemy import select

from app.models import Announcement, Club
from tests.conftest import auth_headers, log_in


def club_id(session, name: str) -> int:
    return session.scalar(select(Club.id).where(Club.name == name))


def post(client, user, **body):
    data = {"title": "Room change", "body": "Friday's meetup moves to Room 210."} | body
    return client.post("/api/announcements", json=data, headers=auth_headers(user))


def test_posting_needs_login(client):
    assert client.post("/api/announcements", json={"title": "x", "body": "y"}).status_code == 401


def test_staff_posts_campus_wide_and_pins(client, demo):
    r = post(client, demo["staff"], is_pinned=True)
    assert r.status_code == 201 and r.json()["club"] is None and r.json()["is_pinned"] is True
    feed = client.get("/api/announcements", headers=auth_headers(demo["student"])).json()
    assert feed[0]["title"] == "Room change"


def test_student_cannot_post(client, session, demo):
    assert post(client, demo["student"]).status_code == 403
    assert post(client, demo["student"], club_id=club_id(session, "Debate Society")).status_code == 403


def test_leader_posts_only_to_own_club(client, session, demo):
    debate = club_id(session, "Debate Society")
    r = post(client, demo["leader"], club_id=debate)
    assert r.status_code == 201 and r.json()["club"]["id"] == debate
    # not campus-wide, and no pinning
    assert post(client, demo["leader"]).status_code == 403
    assert post(client, demo["leader"], club_id=debate, is_pinned=True).status_code == 403


def test_post_from_the_page(client, session, demo):
    log_in(client, demo["student"])
    assert "New post" not in client.get("/announcements/last").text
    assert client.get("/announcements/new").status_code == 403

    log_in(client, demo["leader"])
    assert "New post" in client.get("/announcements/last").text
    debate = club_id(session, "Debate Society")
    r = client.post("/announcements", data={"title": "Motion", "body": "This house would...", "club_id": str(debate)})
    new = session.scalar(select(Announcement).where(Announcement.title == "Motion"))
    assert (r.status_code, r.headers["location"]) == (303, f"/announcements/{new.id}")

    r = client.post("/announcements", data={"title": " ", "body": "x", "club_id": str(debate)})
    assert r.status_code == 422 and "Title and text are required" in r.text
