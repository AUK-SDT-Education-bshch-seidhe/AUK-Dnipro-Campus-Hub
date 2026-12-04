from sqlalchemy import select

from app.models import Announcement, Club, ClubMembership, ClubStatus, MembershipStatus
from app.services import admin as admin_service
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
    # the requester finds it again under "Clubs you proposed"
    page = client.get("/clubs").text
    assert "Clubs you proposed" in page and "Chess Club" in page
    assert client.post("/clubs", data=form).status_code == 409
    # nobody else sees a pending club
    log_in(client, demo["student"])
    assert "Chess Club" not in client.get("/clubs").text


def test_rejected_request_shows_reason_to_requester(client, session, demo):
    lab = club(session, "Blockchain & DAO Lab")
    admin_service.reject_club(session, demo["admin"], lab.id, "Too close to the Robotics club")
    log_in(client, demo["student"])
    page = client.get("/clubs").text
    assert "Blockchain &amp; DAO Lab" in page and "Too close to the Robotics club" in page
    # approved and already opened clubs are not listed
    log_in(client, demo["leader"])
    assert "Clubs you proposed" not in client.get("/clubs").text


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
    assert client.get(f"/announcements/{post.id}").status_code == 404
    assert "Campus hours" in client.get("/announcements?club_id=campus").text


def test_announcement_pages_need_login(client):
    for url in ("/announcements", "/clubs/create"):
        assert client.get(url).headers["location"] == "/login", url


def test_taken_name_stays_in_the_form(client, demo):
    log_in(client, demo["student2"])
    form = {"name": "Debate Society", "description": "Another one.", "category": "academic"}
    r = client.post("/clubs", data=form)
    assert r.status_code == 409
    assert "A club with this name already exists" in r.text and "Another one." in r.text


def test_approved_request_shows_once(client, session, demo):
    log_in(client, demo["student2"])
    client.post("/clubs", data={"name": "Chess Club", "description": "Weekly games.", "category": "social"})
    chess = club(session, "Chess Club")
    admin_service.approve_club(session, demo["admin"], chess.id)
    assert "Clubs you proposed" in client.get("/clubs").text
    # the first visit shows the finished steps, then the request leaves the list
    assert "Request status" in client.get(f"/clubs/{chess.id}").text
    assert "Clubs you proposed" not in client.get("/clubs").text
    assert "Request status" not in client.get(f"/clubs/{chess.id}").text


def test_withdraw_rejected_request_frees_the_name(client, session, demo):
    lab = club(session, "Blockchain & DAO Lab")
    admin_service.reject_club(session, demo["admin"], lab.id, "Too close to the Robotics club")
    # someone else can't withdraw it
    log_in(client, demo["student2"])
    assert client.post(f"/clubs/{lab.id}/withdraw").status_code == 403
    log_in(client, demo["student"])
    assert client.post(f"/clubs/{lab.id}/withdraw").status_code == 303
    session.refresh(lab)
    assert lab.withdrawn_at is not None
    assert client.post(f"/clubs/{lab.id}/withdraw").status_code == 409
    assert "Clubs you proposed" not in client.get("/clubs").text
    form = {"name": "Blockchain & DAO Lab", "description": "Second try.", "category": "technology"}
    assert client.post("/clubs", data=form).status_code == 200
    # the withdrawn request stays in the admin history
    log_in(client, demo["admin"])
    history = client.get("/admin").text.split("History", 1)[1]
    assert "Withdrawn" in history and "Too close to the Robotics club" in history


def test_pending_request_cannot_be_withdrawn(client, session, demo):
    lab = club(session, "Blockchain & DAO Lab")
    log_in(client, demo["student"])
    assert client.post(f"/clubs/{lab.id}/withdraw").status_code == 409


def test_admin_history_keeps_decisions(client, session, demo):
    log_in(client, demo["student2"])
    for name in ("Chess Club", "Film Club"):
        client.post("/clubs", data={"name": name, "description": "Weekly.", "category": "social"})
    admin_service.approve_club(session, demo["admin"], club(session, "Chess Club").id)
    admin_service.reject_club(session, demo["admin"], club(session, "Film Club").id, "Already exists as a society")
    log_in(client, demo["admin"])
    waiting, history = client.get("/admin").text.split("History", 1)
    assert "Chess Club" not in waiting and "Film Club" not in waiting
    assert "Chess Club" in history and "Approved" in history
    assert "Film Club" in history and "Already exists as a society" in history
