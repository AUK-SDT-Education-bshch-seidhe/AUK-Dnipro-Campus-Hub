import pytest

from app.models import Club, ClubCategory, NotificationKind, Role
from app.services import notifications
from tests.conftest import auth_headers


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
