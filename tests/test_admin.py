from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models import (Club, ClubCategory, ClubMembership, ClubStatus, EventRegistration, MembershipStatus,
                        RegistrationStatus, Role, UserRole)
from tests.conftest import auth_headers, log_in
from tests.test_organizer import make_club, make_event


@pytest.fixture
def admin(make_user):
    # the owner: an admin who also gives and takes the admin role
    return make_user("admin", Role.owner)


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


def admin_calls(user_id, club_id):
    return [
        ("get", "/api/admin/users", None),
        ("post", f"/api/admin/users/{user_id}/roles", {"role": "staff"}),
        ("delete", f"/api/admin/users/{user_id}/roles/staff", None),
        ("get", "/api/admin/clubs/requests", None),
        ("post", f"/api/admin/clubs/{club_id}/approve", None),
        ("post", f"/api/admin/clubs/{club_id}/reject", {"reason": "No"}),
        ("patch", f"/api/admin/clubs/{club_id}/hidden", {"is_hidden": True}),
    ]


def test_every_admin_endpoint_refuses_others(client, student, pending_club):
    for method, url, body in admin_calls(student.id, pending_club.id):
        kwargs = {"json": body} if body else {}
        assert client.request(method, url, **kwargs).status_code == 401, url
        assert client.request(method, url, headers=auth_headers(student), **kwargs).status_code == 403, url


def test_admin_pages_refuse_others(client, student):
    r = client.get("/admin")
    assert r.status_code == 303 and r.headers["location"] == "/login"
    log_in(client, student)
    assert client.get("/admin").status_code == 403
    assert client.get("/admin/users").status_code == 403


def test_search_users(client, admin, student):
    r = client.get("/api/admin/users", params={"q": "STUD"}, headers=auth_headers(admin))
    assert [u["email"] for u in r.json()] == [student.email]


def test_filter_users_by_role(client, admin, student, make_user):
    staff = make_user("staff", Role.staff)
    h = auth_headers(admin)
    r = client.get("/api/admin/users", params={"role": "staff"}, headers=h)
    assert [u["email"] for u in r.json()] == [staff.email]
    # every account but the admin is a student
    r = client.get("/api/admin/users", params={"role": "student"}, headers=h)
    assert {u["email"] for u in r.json()} == {student.email, staff.email}
    # search and role together
    r = client.get("/api/admin/users", params={"q": "stud", "role": "staff"}, headers=h)
    assert r.json() == []
    assert client.get("/api/admin/users", params={"role": "boss"}, headers=h).status_code == 422

    log_in(client, admin)
    page = client.get("/admin/users", params={"role": "staff"}).text
    assert staff.email in page and student.email not in page
    # an unknown role on the page means no filter, not an error
    assert student.email in client.get("/admin/users", params={"role": "boss"}).text


def test_grant_and_revoke_role(client, session, admin, student):
    h = auth_headers(admin)
    url = f"/api/admin/users/{student.id}/roles"

    r = client.post(url, json={"role": "staff"}, headers=h)
    assert r.status_code == 201
    assert sorted(r.json()["roles"]) == ["staff", "student"]
    assert client.post(url, json={"role": "staff"}, headers=h).status_code == 409
    row = session.get(UserRole, (student.id, Role.staff))
    assert row.granted_by == admin.id

    assert client.delete(f"{url}/staff", headers=h).status_code == 204
    assert client.delete(f"{url}/staff", headers=h).status_code == 404
    assert client.post(url, json={"role": "wizard"}, headers=h).status_code == 422


def test_revoke_rules(client, admin, student):
    h = auth_headers(admin)
    assert client.delete(f"/api/admin/users/{student.id}/roles/student", headers=h).status_code == 409
    assert client.delete(f"/api/admin/users/{admin.id}/roles/admin", headers=h).status_code == 409


def test_student_role_rules(client, admin, student, make_user):
    h = auth_headers(admin)
    staff = make_user("staff", Role.staff)
    leader = make_user("leader", Role.club_leader)
    staff_leader = make_user("coach", Role.staff, Role.club_leader)

    # a student-only account, and any leader, keep the student role
    for user in (student, leader, staff_leader):
        r = client.delete(f"/api/admin/users/{user.id}/roles/student", headers=h)
        assert r.status_code == 409, user.full_name
    # staff may drop it, and then it can be given back
    assert client.delete(f"/api/admin/users/{staff.id}/roles/student", headers=h).status_code == 204
    r = client.post(f"/api/admin/users/{staff.id}/roles", json={"role": "student"}, headers=h)
    assert sorted(r.json()["roles"]) == ["staff", "student"]


def test_last_role_becomes_student(client, session, admin, make_user):
    h = auth_headers(admin)
    staff = make_user("staff", Role.staff)
    client.delete(f"/api/admin/users/{staff.id}/roles/student", headers=h)
    assert client.delete(f"/api/admin/users/{staff.id}/roles/staff", headers=h).status_code == 204
    session.refresh(staff)
    assert [r.role for r in staff.roles] == [Role.student]


def test_admin_role_rules(client, admin, make_user):
    # admin is the owner here
    one, two = make_user("one", Role.admin), make_user("two", Role.admin)
    # an admin who isn't the owner neither takes the role from others nor gives it
    assert client.delete(f"/api/admin/users/{two.id}/roles/admin", headers=auth_headers(one)).status_code == 409
    r = client.post(f"/api/admin/users/{make_user('new').id}/roles", json={"role": "admin", "password": "secret123"},
                    headers=auth_headers(one))
    assert r.status_code == 403
    log_in(client, one)
    page = client.get("/admin/users").text
    assert f"/admin/users/{two.id}/roles/admin" not in page and f"/admin/users/{one.id}/give-up-admin" in page
    assert '<option value="admin">' not in page
    # ...but gives up their own, with the password
    url = f"/api/admin/users/{one.id}/roles/admin"
    assert client.delete(url, headers=auth_headers(one)).status_code == 403
    assert client.request("DELETE", url, json={"password": "wrong-one"}, headers=auth_headers(one)).status_code == 403
    assert client.request("DELETE", url, json={"password": "secret123"}, headers=auth_headers(one)).status_code == 204
    # the owner takes it from any admin, and keeps their own
    h = auth_headers(admin)
    assert client.delete(f"/api/admin/users/{two.id}/roles/admin", headers=h).status_code == 204
    r = client.delete(f"/api/admin/users/{admin.id}/roles/admin", headers=h)
    assert r.status_code == 409 and "owner" in r.json()["detail"]
    assert client.delete(f"/api/admin/users/{admin.id}/roles/owner", headers=h).status_code == 409
    r = client.post(f"/api/admin/users/{two.id}/roles", json={"role": "owner"}, headers=h)
    assert r.status_code == 409 and "passed on" in r.json()["detail"]


def test_owner_passes_the_role_on(client, session, admin, make_user):
    other = make_user("other", Role.admin)
    student = make_user("student")
    h = auth_headers(admin)
    assert client.post("/api/admin/owner", json={"user_id": other.id, "password": "wrong-one"}, headers=h).status_code == 403
    assert client.post("/api/admin/owner", json={"user_id": student.id, "password": "secret123"}, headers=h).status_code == 409
    assert client.post("/api/admin/owner", json={"user_id": admin.id, "password": "secret123"}, headers=h).status_code == 409
    r = client.post("/api/admin/owner", json={"user_id": other.id, "password": "secret123"}, headers=h)
    assert r.status_code == 200 and sorted(r.json()["roles"]) == ["admin", "owner"]
    session.refresh(admin)
    assert [r.role for r in admin.roles] == [Role.admin]
    # the old owner is a plain admin now
    assert client.post("/api/admin/owner", json={"user_id": admin.id, "password": "secret123"}, headers=h).status_code == 403


def test_owner_passes_the_role_on_the_page(client, session, admin, make_user):
    other = make_user("other", Role.admin)
    log_in(client, admin)
    assert f'hx-post="/admin/users/{other.id}/owner"' in client.get("/admin/users").text
    r = client.post(f"/admin/users/{other.id}/owner", data={"password": "wrong-one"})
    assert r.status_code == 422 and "Enter your password" in r.text
    r = client.post(f"/admin/users/{other.id}/owner", data={"password": "secret123"})
    assert r.status_code == 200 and r.headers["HX-Refresh"] == "true"
    session.refresh(other)
    assert {r.role for r in other.roles} == {Role.admin, Role.owner}
    assert "/owner" not in client.get("/admin/users").text


def test_leader_role_not_by_hand(client, admin, student):
    r = client.post(f"/api/admin/users/{student.id}/roles", json={"role": "club_leader"}, headers=auth_headers(admin))
    assert r.status_code == 409
    log_in(client, admin)
    # the role select in each row offers it no more (the filter at the top still lists it)
    assert '<option value="club_leader">' not in client.get("/admin/users").text


def test_give_admin_needs_own_password(client, admin, student):
    h = auth_headers(admin)
    url = f"/api/admin/users/{student.id}/roles"
    assert client.post(url, json={"role": "admin"}, headers=h).status_code == 403
    assert client.post(url, json={"role": "admin", "password": "wrong-one"}, headers=h).status_code == 403
    assert client.post(url, json={"role": "admin", "password": "secret123"}, headers=h).status_code == 201


def test_admin_password_attempts_are_limited(client, admin, student):
    h = auth_headers(admin)
    url = f"/api/admin/users/{student.id}/roles"
    for _ in range(5):
        assert client.post(url, json={"role": "admin", "password": "wrong-one"}, headers=h).status_code == 403
    # even the right password waits now
    assert client.post(url, json={"role": "admin", "password": "secret123"}, headers=h).status_code == 429
    # other roles don't ask for the password, so they still work
    assert client.post(url, json={"role": "staff"}, headers=h).status_code == 201


def test_give_admin_on_the_page_with_password(client, admin, student):
    log_in(client, admin)
    r = client.post(f"/admin/users/{student.id}/roles", data={"role": "admin", "password": "secret123"})
    # the owner may take it back, so the x is there; the student role is gone
    assert r.status_code == 200 and f"/admin/users/{student.id}/roles/admin" in r.text
    assert f"/admin/users/{student.id}/roles/student" not in r.text


def test_give_admin_on_the_page(client, admin, student):
    log_in(client, admin)
    assert 'name="password"' in client.get("/admin/users").text
    url = f"/admin/users/{student.id}/roles"
    # 422, not 403: htmx shows only 409 and 422 errors in the row
    r = client.post(url, data={"role": "admin", "password": "wrong-one"})
    assert r.status_code == 422 and "Enter your password" in r.text
    # 5 tries in all, the 6th is refused
    for _ in range(4):
        client.post(url, data={"role": "admin", "password": "wrong-one"})
    r = client.post(url, data={"role": "admin", "password": "wrong-one"})
    assert r.status_code == 422 and "Too many attempts" in r.text


def test_admin_is_a_separate_account(client, session, admin, make_user):
    h = auth_headers(admin)
    staff = make_user("staff", Role.staff)
    r = client.post(f"/api/admin/users/{staff.id}/roles", json={"role": "admin", "password": "secret123"}, headers=h)
    # student and staff are gone: an admin only moderates
    assert r.status_code == 201 and r.json()["roles"] == ["admin"]
    # and gets no other role later
    r = client.post(f"/api/admin/users/{staff.id}/roles", json={"role": "staff"}, headers=h)
    assert r.status_code == 409 and "separate account" in r.json()["detail"]
    log_in(client, admin)
    row = client.get(f"/admin/users?q={staff.email}").text
    assert f'hx-post="/admin/users/{staff.id}/roles"' not in row


def test_leader_cant_become_admin(client, admin, make_user):
    leader = make_user("leader", Role.club_leader)
    r = client.post(f"/api/admin/users/{leader.id}/roles", json={"role": "admin", "password": "secret123"},
                    headers=auth_headers(admin))
    assert r.status_code == 409 and "no leader" in r.json()["detail"]
    log_in(client, admin)
    assert '<option value="admin">' not in client.get(f"/admin/users?q={leader.email}").text


def test_admin_needs_an_account_out_of_clubs_and_events(client, session, admin, make_user, pending_club):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    member, requester, going, went = (make_user(name) for name in ("member", "requester", "going", "went"))
    pending_club.requested_by = requester.id
    session.add(ClubMembership(club_id=club.id, user_id=member.id, status=MembershipStatus.approved))
    upcoming = make_event(session, leader, club)
    past = make_event(session, leader, club, starts=datetime.now(UTC) - timedelta(days=2))
    session.add(EventRegistration(event_id=upcoming.id, user_id=going.id, status=RegistrationStatus.waitlisted))
    session.add(EventRegistration(event_id=past.id, user_id=went.id, status=RegistrationStatus.registered))
    session.commit()

    def give_admin(user):
        return client.post(f"/api/admin/users/{user.id}/roles", json={"role": "admin", "password": "secret123"},
                           headers=auth_headers(admin))

    for user in (member, requester, going):
        r = give_admin(user)
        assert r.status_code == 409 and "separate account" in r.json()["detail"], user.full_name
    # a past event doesn't count
    assert give_admin(went).status_code == 201


def test_approved_requester_is_a_student(client, session, admin, make_user):
    staff = make_user("staff", Role.staff)
    client.delete(f"/api/admin/users/{staff.id}/roles/student", headers=auth_headers(admin))
    club = Club(name="Choir", description="Sing", category=ClubCategory.social, requested_by=staff.id)
    session.add(club)
    session.commit()
    assert client.post(f"/api/admin/clubs/{club.id}/approve", headers=auth_headers(admin)).status_code == 200
    session.refresh(staff)
    assert {r.role for r in staff.roles} == {Role.staff, Role.club_leader, Role.student}


def test_remove_student_button(client, admin, student, make_user):
    staff = make_user("staff", Role.staff)
    log_in(client, admin)
    page = client.get("/admin/users").text
    assert f"/admin/users/{staff.id}/roles/student" in page
    assert f"/admin/users/{student.id}/roles/student" not in page


def test_approve_club_makes_requester_leader(client, session, admin, student, pending_club):
    h = auth_headers(admin)
    assert [c["name"] for c in client.get("/api/admin/clubs/requests", headers=h).json()] == ["Chess Club"]

    r = client.post(f"/api/admin/clubs/{pending_club.id}/approve", headers=h)
    assert r.status_code == 200
    assert r.json()["status"] == "approved"
    assert r.json()["leader_id"] == student.id

    session.expire_all()
    roles = session.scalars(select(UserRole.role).where(UserRole.user_id == student.id)).all()
    assert Role.club_leader in roles
    # a decided club can't be decided again
    assert client.post(f"/api/admin/clubs/{pending_club.id}/reject", json={"reason": "x"}, headers=h).status_code == 409
    assert client.get("/api/admin/clubs/requests", headers=h).json() == []

    # the leader role can't be taken while the club still has this leader
    assert client.delete(f"/api/admin/users/{student.id}/roles/club_leader", headers=h).status_code == 409


def test_reject_club_needs_reason(client, session, admin, pending_club):
    h = auth_headers(admin)
    url = f"/api/admin/clubs/{pending_club.id}/reject"
    assert client.post(url, json={"reason": "   "}, headers=h).status_code == 422

    r = client.post(url, json={"reason": "Same as Board Games Night"}, headers=h)
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"
    session.refresh(pending_club)
    assert pending_club.rejection_reason == "Same as Board Games Night"
    assert pending_club.leader_id is None


def test_missing_club_is_404(client, admin):
    assert client.post("/api/admin/clubs/999/approve", headers=auth_headers(admin)).status_code == 404


def test_hide_and_show(client, session, admin, pending_club):
    h = auth_headers(admin)
    url = f"/api/admin/clubs/{pending_club.id}/hidden"
    hide = {"is_hidden": True, "reason": "Test"}
    assert client.patch(url, json=hide, headers=h).json() == {"id": pending_club.id, "is_hidden": True}
    session.refresh(pending_club)
    assert pending_club.is_hidden
    assert client.patch(url, json={"is_hidden": False}, headers=h).json()["is_hidden"] is False
    assert client.patch(f"/api/admin/users/{pending_club.id}/hidden", json={"is_hidden": True}, headers=h).status_code == 422


def test_admin_pages_work(client, admin, student, pending_club):
    log_in(client, admin)
    page = client.get("/admin")
    assert page.status_code == 200 and "Chess Club" in page.text

    # the htmx row: empty reason gives the error inside the row, with 422
    r = client.post(f"/admin/clubs/{pending_club.id}/reject", data={"reason": ""})
    assert r.status_code == 422 and "Write a reason" in r.text

    r = client.post(f"/admin/clubs/{pending_club.id}/approve")
    assert r.status_code == 200 and "now leads the club" in r.text

    r = client.post(f"/admin/users/{student.id}/roles", data={"role": ""})
    assert r.status_code == 422 and "Select a role first" in r.text
    r = client.post(f"/admin/users/{student.id}/roles", data={"role": "staff"})
    assert r.status_code == 200 and "staff" in r.text
    r = client.delete(f"/admin/users/{admin.id}/roles/admin")
    assert r.status_code == 409 and "owner keeps" in r.text

    assert "Chess Club" in client.get("/admin/content").text
    r = client.patch(f"/admin/clubs/{pending_club.id}/hidden", data={"is_hidden": "true", "reason": "Test"})
    assert r.status_code == 200 and ">Hidden<" in r.text and ">Show<" in r.text


def test_admin_link_only_for_admins(client, admin, student):
    log_in(client, student)
    assert 'href="/admin"' not in client.get("/profile").text
    log_in(client, admin)
    assert 'href="/admin"' in client.get("/profile").text


def test_content_lists_only_what_the_site_shows(session, demo):
    from datetime import UTC, datetime, timedelta

    from app.models import Event
    from app.services.admin import list_content

    past = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    past.starts_at = datetime.now(UTC) - timedelta(days=2)
    past.registration_deadline = past.starts_at
    past.ends_at = past.starts_at + timedelta(hours=1)
    session.commit()
    assert "Career Fair Prep" not in [e.title for e in list_content(session, "events")]
    # the pending Blockchain club isn't on the site yet, so there is nothing to hide
    assert "Blockchain & DAO Lab" not in [c.name for c in list_content(session, "clubs")]


def test_last_admin_keeps_the_role_without_an_owner(client, make_user):
    # a database where nobody is the owner yet: the only admin still can't leave it without admins
    lone = make_user("lone", Role.admin)
    r = client.delete(f"/api/admin/users/{lone.id}/roles/admin", headers=auth_headers(lone))
    assert r.status_code == 409 and "last admin" in r.json()["detail"]


def test_give_up_admin_on_the_page(client, session, admin, make_user):
    helper = make_user("helper", Role.admin)
    log_in(client, helper)
    page = client.get("/admin/users").text
    # no x on your own admin role: the password form instead
    assert f"/admin/users/{helper.id}/roles/admin" not in page and f"/admin/users/{helper.id}/give-up-admin" in page
    r = client.post(f"/admin/users/{helper.id}/give-up-admin", data={"password": "wrong-one"})
    assert r.status_code == 422 and "Enter your password" in r.text
    r = client.post(f"/admin/users/{helper.id}/give-up-admin", data={"password": "secret123"})
    assert r.status_code == 200 and r.headers["HX-Redirect"] == "/profile"
    session.refresh(helper)
    assert [r.role for r in helper.roles] == [Role.student]
    # the owner can't give it up: there is no form for them
    log_in(client, admin)
    assert f"/admin/users/{admin.id}/give-up-admin" not in client.get("/admin/users").text
