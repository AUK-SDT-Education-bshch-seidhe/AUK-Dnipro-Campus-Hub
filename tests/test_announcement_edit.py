from app.models import Announcement, Role
from tests.conftest import auth_headers, log_in
from tests.test_organizer import make_club


def make_post(session, author, club=None, pinned=False):
    post = Announcement(author_id=author.id, club_id=club.id if club else None, title="Room change",
                        body="Friday's meetup moves to Room 210.", is_pinned=pinned)
    session.add(post)
    session.commit()
    return post


def put(client, user, post, **body):
    data = {"title": "Room change (updated)", "body": "Now Room 305."} | body
    return client.put(f"/api/announcements/{post.id}", json=data, headers=auth_headers(user))


# --- who may edit

def test_author_edits(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    response = put(client, leader, post)
    assert response.status_code == 200, response.text
    assert response.json()["title"] == "Room change (updated)"
    assert response.json()["edited_at"] is not None


def test_new_club_leader_edits_old_posts(client, session, make_user):
    old_leader = make_user("old", Role.club_leader)
    new_leader = make_user("new", Role.club_leader)
    club = make_club(session, old_leader)
    post = make_post(session, old_leader, club)
    club.leader_id = new_leader.id
    session.commit()
    assert put(client, new_leader, post).status_code == 200


def test_staff_edit_campus_posts_but_not_club_posts(client, session, make_user):
    staff, other_staff = make_user("staff", Role.staff), make_user("staff2", Role.staff)
    leader = make_user("leader", Role.club_leader)
    campus_post = make_post(session, staff)
    club_post = make_post(session, leader, make_club(session, leader))
    assert put(client, other_staff, campus_post).status_code == 200
    assert put(client, other_staff, club_post).status_code == 403


def test_admin_edits_any_post(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    # someone else's post: the admin writes a reason (tests/test_moderation.py)
    assert put(client, admin, post, reason="Phone number removed").status_code == 200


def test_others_cant_edit(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    other_leader = make_user("other", Role.club_leader)
    student = make_user("student")
    post = make_post(session, leader, make_club(session, leader))
    make_club(session, other_leader, name="Chess Club")
    assert put(client, student, post).status_code == 403
    assert put(client, other_leader, post).status_code == 403


# --- what may change

def test_only_staff_change_the_pin(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    staff = make_user("staff", Role.staff)
    club_post = make_post(session, leader, make_club(session, leader))
    campus_post = make_post(session, staff)
    assert put(client, leader, club_post, is_pinned=True).status_code == 403
    assert put(client, staff, campus_post, is_pinned=True).json()["is_pinned"] is True
    # no is_pinned in the body: the pin stays
    assert put(client, staff, campus_post).json()["is_pinned"] is True


def test_hidden_post_cant_be_edited(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    post.is_hidden = True
    session.commit()
    assert put(client, leader, post).status_code == 404


def test_empty_text_is_refused(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    assert put(client, leader, post, body="   ").status_code == 422


# --- pages

def test_edit_page_saves_and_shows_edited(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    log_in(client, leader)
    detail = client.get(f"/announcements/{post.id}").text
    assert f'href="/announcements/{post.id}/edit"' in detail and "edited" not in detail
    page = client.get(f"/announcements/{post.id}/edit")
    assert page.status_code == 200 and "Room 210" in page.text
    response = client.post(f"/announcements/{post.id}/edit", data={"title": "Room change", "body": "Room 305."})
    assert response.status_code == 303
    detail = client.get(f"/announcements/{post.id}").text
    assert "Room 305." in detail and "· edited" in detail


def test_edit_page_shows_errors(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    log_in(client, leader)
    response = client.post(f"/announcements/{post.id}/edit", data={"title": "Room change", "body": " "})
    assert response.status_code == 422
    assert "Title and text are required" in response.text


def test_leader_form_keeps_the_staff_pin(client, session, make_user):
    # the leader's form has no pin checkbox, so a post pinned by staff stays pinned
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader), pinned=True)
    log_in(client, leader)
    client.post(f"/announcements/{post.id}/edit", data={"title": "Room change", "body": "Room 305."})
    session.refresh(post)
    assert post.is_pinned is True


def test_members_see_no_edit_link(client, session, make_user):
    staff = make_user("staff", Role.staff)
    student = make_user("student")
    post = make_post(session, staff)
    log_in(client, student)
    assert "/edit" not in client.get(f"/announcements/{post.id}").text
