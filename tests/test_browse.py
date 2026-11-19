import pytest
from sqlalchemy import select

from app.models import Announcement, Club, Event, User
from app.seed import seed
from tests.conftest import auth_headers, log_in

READ_URLS = ["/api/clubs", "/api/events", "/api/courses", "/api/timetable/me", "/api/announcements"]
PAGES = ["/events", "/clubs", "/schedule", "/news"]


@pytest.fixture
def demo(session):
    seed(session)
    by_name = lambda name: session.scalar(select(User).where(User.email.startswith(f"{name}@")))  # noqa: E731
    return {name: by_name(name) for name in ("student", "student2", "leader", "staff", "admin")}


def test_reads_need_login(client):
    for url in READ_URLS:
        assert client.get(url).status_code == 401, url
    for url in PAGES:
        assert client.get(url).headers["location"] == "/login", url


def test_clubs_list_only_approved(client, demo):
    clubs = client.get("/api/clubs", headers=auth_headers(demo["student"])).json()
    assert [c["name"] for c in clubs] == ["Debate Society", "Robotics & Code Club"]
    robotics = clubs[1]
    assert robotics["member_count"] == 1
    assert robotics["my_membership"] == "approved"
    assert robotics["leader"]["full_name"] == "Demo Leader"
    # a join request still waiting for the leader
    assert clubs[0]["my_membership"] == "pending"


def test_clubs_filter_by_category(client, demo):
    h = auth_headers(demo["student"])
    assert [c["name"] for c in client.get("/api/clubs?category=academic", headers=h).json()] == ["Debate Society"]
    assert client.get("/api/clubs?category=cooking", headers=h).status_code == 422


def test_pending_or_missing_club_is_404(client, session, demo):
    pending = session.scalar(select(Club).where(Club.name == "Blockchain & DAO Lab"))
    h = auth_headers(demo["student"])
    assert client.get(f"/api/clubs/{pending.id}", headers=h).status_code == 404
    assert client.get("/api/clubs/9999", headers=h).status_code == 404


def test_events_counts_and_my_status(client, session, demo):
    events = client.get("/api/events", headers=auth_headers(demo["staff"])).json()
    titles = [e["title"] for e in events]
    assert titles[0] == "Career Fair Prep"  # soonest first
    career = events[0]
    assert (career["places_taken"], career["waitlist_count"], career["my_status"]) == (2, 1, "waitlisted")
    assert career["club"] is None

    detail = client.get(f"/api/events/{career['id']}", headers=auth_headers(demo["staff"])).json()
    assert detail["my_waitlist_position"] == 1


def test_events_filter_by_club(client, session, demo):
    robotics = session.scalar(select(Club).where(Club.name == "Robotics & Code Club"))
    events = client.get(f"/api/events?club_id={robotics.id}", headers=auth_headers(demo["student"])).json()
    assert [e["title"] for e in events] == ["Robotics night: line follower"]


def test_hidden_content_disappears(client, session, demo):
    h = auth_headers(demo["student"])
    robotics = session.scalar(select(Club).where(Club.name == "Robotics & Code Club"))
    career = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    robotics.is_hidden = True
    career.is_hidden = True
    session.commit()

    assert "Robotics & Code Club" not in [c["name"] for c in client.get("/api/clubs", headers=h).json()]
    assert client.get(f"/api/clubs/{robotics.id}", headers=h).status_code == 404
    titles = [e["title"] for e in client.get("/api/events", headers=h).json()]
    # the event itself, and the events of the hidden club
    assert "Career Fair Prep" not in titles and "Robotics night: line follower" not in titles
    assert client.get(f"/api/events/{career.id}", headers=h).status_code == 404
    assert "Bring a laptop on Friday" not in [a["title"] for a in client.get("/api/announcements", headers=h).json()]


def test_courses_and_timetable(client, demo):
    h = auth_headers(demo["student"])
    courses = client.get("/api/courses", headers=h).json()
    assert len(courses) == 5
    sdt208 = next(c for c in courses if c["code"] == "SDT 208")
    assert [m["weekday"] for m in sdt208["meetings"]] == [1, 3]
    assert client.get(f"/api/courses/{sdt208['id']}", headers=h).json()["code"] == "SDT 208"
    assert [c["code"] for c in client.get("/api/timetable/me", headers=h).json()] == ["SDT 202", "SDT 208"]
    assert client.get("/api/timetable/me", headers=auth_headers(demo["admin"])).json() == []


def test_news_feed(client, session, demo):
    titles = lambda who: [a["title"] for a in client.get("/api/announcements", headers=auth_headers(demo[who])).json()]  # noqa: E731
    # member of Robotics: campus-wide (pinned first) + the club post
    assert titles("student") == ["Campus hours change from 15 December", "Bring a laptop on Friday"]
    # leads Robotics: sees it too
    assert "Bring a laptop on Friday" in titles("leader")
    # only a pending request for Robotics: campus-wide only
    assert titles("student2") == ["Campus hours change from 15 December"]

    post = session.scalar(select(Announcement).where(Announcement.title.startswith("Campus hours")))
    post.is_hidden = True
    session.commit()
    assert titles("student2") == []


def test_pages_render(client, session, demo):
    log_in(client, demo["student"])
    expected = {
        "/events": "Career Fair Prep",
        "/clubs": "Robotics &amp; Code Club",
        "/schedule": "SDT 208",
        "/news": "Campus hours change",
    }
    for url, text in expected.items():
        r = client.get(url)
        assert r.status_code == 200 and text in r.text, url

    robotics = session.scalar(select(Club).where(Club.name == "Robotics & Code Club"))
    assert "Robotics night" in client.get(f"/clubs/{robotics.id}").text
    career = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    assert "Full, 1 waiting" in client.get(f"/events/{career.id}").text
    assert client.get("/events/9999").status_code == 404
    assert client.get("/").headers["location"] == "/events"


def test_club_search_by_name(client, demo):
    h = auth_headers(demo["student"])
    assert [c["name"] for c in client.get("/api/clubs?q=robo", headers=h).json()] == ["Robotics & Code Club"]
    log_in(client, demo["student"])
    assert "Debate Society" not in client.get("/clubs?q=robo").text


def test_events_date_range(client, demo):
    h = auth_headers(demo["student"])
    everything = client.get("/api/events", headers=h).json()
    first_day = everything[0]["starts_at"]
    only_first = client.get("/api/events", params={"to": first_day}, headers=h).json()
    assert [e["title"] for e in only_first] == ["Career Fair Prep"]
    r = client.get("/api/events", params={"from": "2030-01-02T00:00:00Z", "to": "2030-01-01T00:00:00Z"}, headers=h)
    assert r.status_code == 422
