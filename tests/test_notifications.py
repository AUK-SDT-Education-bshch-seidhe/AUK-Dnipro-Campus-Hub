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
