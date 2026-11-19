from sqlalchemy import select

from app.models import Announcement, Club, ClubMembership, ClubStatus, MembershipStatus
from tests.conftest import log_in


def club(session, name: str) -> Club:
    return session.scalar(select(Club).where(Club.name == name))


def test_search_with_all_categories(client, demo):
    # the form sends category="" for "All categories"
    log_in(client, demo["student"])
    r = client.get("/clubs?q=robo&category=")
    assert r.status_code == 200
    assert "Robotics &amp; Code Club" in r.text and "Debate Society" not in r.text
    assert "Debate Society" in client.get("/clubs?category=academic").text


def test_propose_club_waits_for_admin(client, session, demo):
    log_in(client, demo["student2"])
    form = {"name": "Chess Club", "description": "Weekly games.", "category": "social"}
    assert client.post("/clubs", data=form).status_code == 200
    assert club(session, "Chess Club").status == ClubStatus.pending
    assert "Chess Club" not in client.get("/clubs").text
    assert client.post("/clubs", data=form).status_code == 409


def test_join_then_leader_approves(client, session, demo):
    debate = club(session, "Debate Society")
    log_in(client, demo["student2"])
    r = client.post(f"/clubs/{debate.id}/join")
    assert (r.status_code, r.headers["location"]) == (303, f"/clubs/{debate.id}")
    request = session.scalar(select(ClubMembership).where(
        ClubMembership.club_id == debate.id, ClubMembership.user_id == demo["student2"].id))

    # another student can't decide it
    assert client.post(f"/clubs/{debate.id}/requests/{request.id}/approve").status_code == 403

    log_in(client, demo["leader"])
    assert client.post(f"/clubs/{debate.id}/requests/{request.id}/approve").status_code == 303
    session.refresh(request)
    assert request.status == MembershipStatus.approved
    assert client.post(f"/clubs/{debate.id}/requests/{request.id}/approve").status_code == 409


def test_only_leader_manages_club(client, session, demo):
    robotics = club(session, "Robotics & Code Club")
    log_in(client, demo["student"])
    assert client.get(f"/clubs/{robotics.id}/manage").status_code == 403
    assert client.post(f"/clubs/{robotics.id}/delete").status_code == 403
    log_in(client, demo["leader"])
    assert client.get(f"/clubs/{robotics.id}/manage").status_code == 200


def test_club_approval_only_in_admin(client, session, demo):
    # approving here skipped the club_leader role, so the route is gone (FR-07 lives in /admin)
    dao = club(session, "Blockchain & DAO Lab")
    log_in(client, demo["admin"])
    assert client.post(f"/clubs/{dao.id}/approve").status_code in (404, 405)


def test_club_posts_only_for_members(client, session, demo):
    post = session.scalar(select(Announcement).where(Announcement.title == "Bring a laptop on Friday"))
    log_in(client, demo["student"])  # Robotics member
    assert post.title in client.get("/announcements").text
    assert client.get(f"/announcements/{post.id}").status_code == 200

    log_in(client, demo["staff"])  # not a member
    assert post.title not in client.get("/announcements").text
    assert post.title not in client.get("/announcements/last").text
    assert client.get(f"/announcements/{post.id}").status_code == 404
    assert "Campus hours" in client.get("/announcements?club_id=campus").text


def test_announcement_pages_need_login(client):
    for url in ("/announcements", "/announcements/last", "/clubs/create"):
        assert client.get(url).headers["location"] == "/login", url
