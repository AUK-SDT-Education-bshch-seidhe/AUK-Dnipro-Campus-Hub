import pytest
from sqlalchemy import select

from app.models import Club, ClubCategory, ClubMembership, NotificationKind, Role
from app.services import notifications
from tests.conftest import auth_headers, log_in


@pytest.fixture
def admin(make_user):
    return make_user("admin", Role.admin)


@pytest.fixture
def student(make_user):
    return make_user("student")


@pytest.fixture
def pending_club(session, student):
    club = Club(name="Chess Club", description="Blitz on Mondays", category=ClubCategory.social,
                requested_by=student.id)
    session.add(club)
    session.commit()
    return club


def kinds(session, user):
    session.expire_all()
    return [n.kind for n in notifications.list_for(session, user)]


def test_approved_club_notifies_requester(client, session, admin, student, pending_club):
    client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=auth_headers(admin))
    [n] = notifications.list_for(session, student)
    assert n.kind == NotificationKind.club_approved
    assert "Chess Club" in n.message and n.link == f"/clubs/{pending_club.id}"
    assert notifications.unread_count(session, student) == 1
    assert notifications.unread_count(session, admin) == 0


def test_rejected_club_notification_has_reason(client, session, admin, student, pending_club):
    client.post(f"/api/admin/clubs/{pending_club.id}/reject", json={"reason": "Already exists as a society"},
                headers=auth_headers(admin))
    [n] = notifications.list_for(session, student)
    assert n.kind == NotificationKind.club_rejected
    assert "Already exists as a society" in n.message


def test_role_changes_notify_user(client, session, admin, student):
    h = auth_headers(admin)
    client.post(f"/api/admin/users/{student.id}/roles", json={"role": "staff"}, headers=h)
    client.delete(f"/api/admin/users/{student.id}/roles/staff", headers=h)
    # newest first
    assert kinds(session, student) == [NotificationKind.role_revoked, NotificationKind.role_granted]


def test_failed_decision_sends_nothing(client, session, admin, student):
    # 409: the student role can't be removed, so there is nothing to tell the user
    r = client.delete(f"/api/admin/users/{student.id}/roles/student", headers=auth_headers(admin))
    assert r.status_code == 409
    assert kinds(session, student) == []


def test_mark_all_read(client, session, admin, student, pending_club):
    client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=auth_headers(admin))
    notifications.mark_all_read(session, student)
    assert notifications.unread_count(session, student) == 0
    assert len(notifications.list_for(session, student)) == 1


def join_request(client, session, demo, name="Debate Society"):
    club = session.scalar(select(Club).where(Club.name == name))
    log_in(client, demo["student2"])
    client.post(f"/clubs/{club.id}/join")
    membership = session.scalar(select(ClubMembership).where(
        ClubMembership.club_id == club.id, ClubMembership.user_id == demo["student2"].id))
    log_in(client, demo["leader"])
    return club, membership


def test_join_decision_notifies_student(client, session, demo):
    club, membership = join_request(client, session, demo)
    client.post(f"/clubs/{club.id}/requests/{membership.id}/reject")
    [n] = notifications.list_for(session, demo["student2"])
    assert n.kind == NotificationKind.membership_rejected
    assert "Debate Society" in n.message and n.link == f"/clubs/{club.id}"


def test_removed_member_is_notified(client, session, demo):
    club, membership = join_request(client, session, demo)
    client.post(f"/clubs/{club.id}/requests/{membership.id}/approve")
    client.post(f"/clubs/{club.id}/members/{demo['student2'].id}/remove")
    assert kinds(session, demo["student2"]) == [NotificationKind.removed_from_club,
                                                NotificationKind.membership_approved]


def test_notification_endpoints_need_login(client):
    assert client.get("/api/notifications").status_code == 401
    assert client.post("/api/notifications/read").status_code == 401
    assert client.get("/notifications").headers["location"] == "/login"


def test_api_list_count_and_read(client, admin, student, pending_club):
    client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=auth_headers(admin))
    h = auth_headers(student)
    [n] = client.get("/api/notifications", headers=h).json()
    assert n["kind"] == "club_approved" and n["is_read"] is False
    assert client.get("/api/notifications/unread", headers=h).json() == {"unread": 1}
    assert client.post("/api/notifications/read", headers=h).status_code == 204
    assert client.get("/api/notifications/unread", headers=h).json() == {"unread": 0}


def test_page_and_badge(client, admin, student, pending_club):
    client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=auth_headers(admin))
    log_in(client, student)
    assert ">1<" in client.get("/notifications/badge").text
    page = client.get("/notifications").text
    assert "Chess Club" in page and "Mark all as read" in page
    r = client.post("/notifications/read")
    assert (r.status_code, r.headers["location"]) == (303, "/notifications")
    assert client.get("/notifications/badge").text.strip() == ""


def test_open_marks_only_that_one_read(client, session, admin, student, pending_club):
    h = auth_headers(admin)
    client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=h)
    client.post(f"/api/admin/users/{student.id}/roles", json={"role": "staff"}, headers=h)
    role_note, club_note = notifications.list_for(session, student)
    log_in(client, student)
    r = client.post(f"/notifications/{club_note.id}/open")
    assert (r.status_code, r.headers["location"]) == (303, f"/clubs/{pending_club.id}")
    session.expire_all()
    assert club_note.is_read and not role_note.is_read


def test_cannot_open_someone_elses_notification(client, session, admin, student, pending_club):
    client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=auth_headers(admin))
    [n] = notifications.list_for(session, student)
    log_in(client, admin)
    assert client.post(f"/notifications/{n.id}/open").status_code == 404
    assert client.post("/notifications/999999/open").status_code == 404
    session.expire_all()
    assert not n.is_read


def test_proposing_club_notifies_requester(client, session, student):
    log_in(client, student)
    response = client.post("/clubs", data={
        "name": "Astronomy Club",
        "description": "Observe the night sky",
        "category": "academic",
    })

    assert response.status_code == 200
    club = session.scalar(select(Club).where(Club.name == "Astronomy Club"))
    [notification] = notifications.list_for(session, student)
    assert notification.kind == NotificationKind.club_requested
    assert club is not None
    assert notification.link == f"/clubs/{club.id}"


def test_proposing_club_by_api_notifies_requester(client, session, student):
    # the API path must notify too, not only the page form
    body = {"name": "Chess Club", "description": "Weekly games.", "category": "social"}
    assert client.post("/api/clubs", json=body, headers=auth_headers(student)).status_code == 201
    [notification] = notifications.list_for(session, student)
    assert notification.kind == NotificationKind.club_requested


def test_taken_club_name_sends_no_notification(client, session, student):
    body = {"name": "Chess Club", "description": "Weekly games.", "category": "social"}
    client.post("/api/clubs", json=body, headers=auth_headers(student))
    assert client.post("/api/clubs", json=body, headers=auth_headers(student)).status_code == 409
    assert len(notifications.list_for(session, student)) == 1
