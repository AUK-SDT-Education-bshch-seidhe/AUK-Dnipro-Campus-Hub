from sqlalchemy import select

from app.models import AuditAction, AuditEntry, Role
from app.services import audit
from app.set_owner import set_owner
from tests.conftest import auth_headers, log_in
from tests.test_account_deletion import delete_form
from tests.test_organizer import make_club, make_event


def entries(session) -> list[AuditEntry]:
    session.expire_all()
    return list(session.scalars(select(AuditEntry).order_by(AuditEntry.id)))


def propose(client, student, name="Chess Club"):
    r = client.post("/api/clubs", json={"name": name, "description": "Weekly games.", "category": "academic"},
                    headers=auth_headers(student))
    assert r.status_code == 201, r.text
    return r.json()["id"]


# --- what gets written

def test_club_request_and_decision_are_logged(client, session, make_user):
    admin, student = make_user("admin", Role.admin), make_user("student")
    club_id = propose(client, student)
    r = client.post(f"/api/admin/clubs/{club_id}/reject", json={"reason": "Same as Board Games"},
                    headers=auth_headers(admin))
    assert r.status_code == 200, r.text
    proposed, rejected = entries(session)
    assert (proposed.actor_id, proposed.action, proposed.object_type, proposed.object_id, proposed.object_label) == (
        student.id, AuditAction.club_proposed, "club", club_id, "Chess Club")
    assert (rejected.actor_id, rejected.action, rejected.reason) == (
        admin.id, AuditAction.club_rejected, "Same as Board Games")


def test_role_changes_name_the_person_and_the_role(client, session, make_user):
    admin, student = make_user("admin", Role.admin), make_user("student")
    r = client.post(f"/api/admin/users/{student.id}/roles", json={"role": "staff"}, headers=auth_headers(admin))
    assert r.status_code == 201, r.text
    [entry] = entries(session)
    assert (entry.actor_id, entry.action, entry.user_id, entry.details) == (
        admin.id, AuditAction.role_granted, student.id, "staff")


def test_hiding_keeps_the_reason_and_a_repeat_is_not_logged(client, session, make_user):
    admin, leader = make_user("admin", Role.admin), make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    body = {"is_hidden": True, "reason": "Spam"}
    for _ in range(2):
        r = client.patch(f"/api/admin/events/{event.id}/hidden", json=body, headers=auth_headers(admin))
        assert r.status_code == 200, r.text
    [entry] = entries(session)
    assert (entry.action, entry.object_type, entry.reason) == (AuditAction.event_hidden, "event", "Spam")


def test_a_refused_action_leaves_no_entry(client, session, make_user):
    admin, student = make_user("admin", Role.admin), make_user("student")
    # only the owner gives the admin role
    r = client.post(f"/api/admin/users/{student.id}/roles", json={"role": "admin"}, headers=auth_headers(admin))
    assert r.status_code == 403
    assert entries(session) == []


def test_a_deleted_club_keeps_its_name_in_the_log(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader, name="Old Club")
    r = client.delete(f"/api/clubs/{club.id}", headers=auth_headers(leader))
    assert r.status_code == 204, r.text
    [entry] = entries(session)
    assert (entry.action, entry.object_label) == (AuditAction.club_deleted, "Old Club")


def test_a_deleted_account_leaves_no_personal_data_in_the_log(client, session, demo):
    student = demo["student2"]
    old_email, old_name = student.email, student.full_name
    log_in(client, student)
    assert client.post("/profile/delete", data=delete_form(student)).status_code in (200, 303)
    entry = entries(session)[-1]
    assert (entry.actor_id, entry.action, entry.user_id) == (student.id, AuditAction.account_deleted, student.id)
    log_in(client, demo["admin"])
    page = client.get("/admin/activity").text
    assert "Deleted user" in page
    assert old_email not in page and old_name not in page


def test_server_commands_are_logged_without_an_actor(session, make_user):
    make_user("owner", Role.owner)
    admin = make_user("admin", Role.admin)
    set_owner(session, admin)
    [entry] = entries(session)
    assert (entry.actor_id, entry.action, entry.user_id) == (None, AuditAction.owner_changed, admin.id)


# --- reading it

def test_api_filters_by_group_and_text(client, session, make_user):
    admin, student = make_user("admin", Role.admin), make_user("student")
    propose(client, student, "Chess Club")
    propose(client, student, "Film Club")
    client.post(f"/api/admin/users/{student.id}/roles", json={"role": "staff"}, headers=auth_headers(admin))

    def actions(**params):
        r = client.get("/api/admin/activity", params=params, headers=auth_headers(admin))
        assert r.status_code == 200, r.text
        return [e["action"] for e in r.json()]

    assert actions() == ["role_granted", "club_proposed", "club_proposed"]
    assert actions(group="roles") == ["role_granted"]
    assert actions(q="film") == ["club_proposed"]
    # the person's name finds what they did
    assert len(actions(q=student.full_name)) == 3
    assert client.get("/api/admin/activity", params={"group": "nope"}, headers=auth_headers(admin)).status_code == 422


def test_api_pages_with_before(client, session, make_user, monkeypatch):
    admin, student = make_user("admin", Role.admin), make_user("student")
    for name in ("A Club", "B Club", "C Club"):
        propose(client, student, name)
    monkeypatch.setattr(audit, "PAGE_SIZE", 2)
    first = client.get("/api/admin/activity", headers=auth_headers(admin)).json()
    assert [e["object_label"] for e in first] == ["C Club", "B Club"]
    rest = client.get("/api/admin/activity", params={"before": first[-1]["id"]}, headers=auth_headers(admin)).json()
    assert [e["object_label"] for e in rest] == ["A Club"]


def test_only_admins_see_the_log(client, make_user):
    staff = make_user("staff", Role.staff)
    assert client.get("/api/admin/activity", headers=auth_headers(staff)).status_code == 403
    log_in(client, staff)
    assert client.get("/admin/activity").status_code == 403


def test_page_shows_sentences_with_escaped_names(client, session, make_user):
    admin, student = make_user("admin", Role.admin), make_user("student")
    propose(client, student, "<b>Bold</b> Club")
    log_in(client, admin)
    page = client.get("/admin/activity")
    assert page.status_code == 200
    assert "proposed the club" in page.text
    assert "&lt;b&gt;Bold&lt;/b&gt; Club" in page.text and "<b>Bold</b>" not in page.text
    assert 'aria-current="page">Activity</a>' in page.text
