"""The live demo, step by step, through the real pages: the same clicks we make at the review."""
from sqlalchemy import select

from app.models import Club, ClubMembership, Course, Event
from app.seed import SEED_PASSWORD
from tests.conftest import auth_headers


def login(client, name: str) -> None:
    client.cookies.clear()
    r = client.post("/login", data={"email": f"{name}@auk.edu.ua", "password": SEED_PASSWORD})
    assert r.status_code == 303, name


def test_demo(client, session, demo):
    career = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    sdt230 = session.scalar(select(Course).where(Course.code == "SDT 230"))
    blockchain = session.scalar(select(Club).where(Club.name == "Blockchain & DAO Lab"))
    debate = session.scalar(select(Club).where(Club.name == "Debate Society"))

    # 1. student: feed with the pinned campus post, one unread notification
    login(client, "student")
    assert "Campus hours change" in client.get("/announcements/last").text
    assert ">1<" in client.get("/notifications/badge").text
    # the admin console is closed to a student
    assert client.get("/admin").status_code == 403

    # 2. student: the event is full, so they join the waitlist as #2
    assert "Join the waitlist" in client.get(f"/events/{career.id}").text
    client.post(f"/events/{career.id}/register")
    assert "Waitlist #2" in client.get(f"/events/{career.id}").text

    # 3. student: a course that overlaps SDT 208 is refused with a clear message
    r = client.post(f"/schedule/courses/{sdt230.id}/add")
    assert r.status_code == 409 and "Overlaps with SDT 208 on Monday 14:30–15:45" in r.text

    # 4. admin approves the student's club; the student becomes its leader and is notified
    login(client, "admin")
    assert "Blockchain &amp; DAO Lab" in client.get("/admin").text
    assert client.post(f"/admin/clubs/{blockchain.id}/approve").status_code == 200

    # 5. leader approves the student's join request to Debate
    login(client, "leader")
    request = session.scalar(select(ClubMembership).where(
        ClubMembership.club_id == debate.id, ClubMembership.user_id == demo["student"].id))
    assert client.post(f"/clubs/{debate.id}/requests/{request.id}/approve").status_code == 303

    # 6. leader gives up their place: staff (waitlist #1) gets it, the student moves to #1
    client.post(f"/events/{career.id}/cancel-registration")

    # 7. staff: promoted and notified; posts a pinned campus-wide announcement
    login(client, "staff")
    assert "Going" in client.get(f"/events/{career.id}").text
    assert "A place opened up" in client.get("/notifications").text
    r = client.post("/announcements", data={"title": "Library open late", "body": "Until 22:00 this week.",
                                             "club_id": "", "is_pinned": "true"})
    assert r.status_code == 303

    # 8. back to the student: new notifications, the new post on top, waitlist #1, can manage the club
    login(client, "student")
    page = client.get("/notifications").text
    assert "DAO Lab&#34; was approved. You are its leader now" in page
    assert "Your request to join Debate Society has been approved" in page
    assert "Library open late" in client.get("/announcements/last").text
    assert "Waitlist #1" in client.get(f"/events/{career.id}").text
    assert client.get(f"/clubs/{blockchain.id}/manage").status_code == 200

    # 9. the same rules through the API (Swagger at /docs)
    assert client.post(f"/api/admin/clubs/{blockchain.id}/approve").status_code in (401, 403)
    r = client.post(f"/api/admin/clubs/{blockchain.id}/approve", headers=auth_headers(demo["student"]))
    assert r.json() == {"detail": "Not enough permissions"}
