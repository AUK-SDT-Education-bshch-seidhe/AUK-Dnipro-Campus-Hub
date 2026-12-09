import html

from sqlalchemy import select

from app.models import (Announcement, Club, ClubMembership, ClubStatus, Event, EventRegistration, RegistrationStatus,
                        Role, TimetableEntry, User, UserRole)
from app.seed import SEED_PASSWORD
from app.services.admin import move_owner, search_users
from tests.conftest import log_in


def delete_form(user: User, **changes) -> dict:
    return {"understood": "yes", "email": user.email, "password": SEED_PASSWORD, **changes}


def text(r) -> str:
    return html.unescape(r.text)


def test_profile_has_a_danger_zone(client, demo):
    log_in(client, demo["student"])
    page = text(client.get("/profile"))
    assert "Delete account" in page
    assert 'action="/profile/delete"' in page


def test_deleting_an_account(client, session, demo):
    # student3 has a club request and a seat, so there is something to clean up
    member = demo["student3"]
    user_id, old_email = member.id, member.email
    log_in(client, member)

    r = client.post("/profile/delete", data=delete_form(member))
    assert r.status_code == 200
    assert "Your account is deleted" in r.text
    assert "access_token=" in r.headers["set-cookie"]

    session.expire_all()
    user = session.get(User, user_id)
    assert user.full_name == "Deleted user"
    assert user.email == f"deleted-{user_id}@deleted.invalid"
    assert user.deleted_at is not None
    assert (user.program, user.year_of_study) == (None, None)
    for model in (UserRole, ClubMembership, EventRegistration, TimetableEntry):
        assert session.scalar(select(model).where(model.user_id == user_id)) is None

    # the freed place at Career Fair Prep goes to the first one waiting
    career = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    waiting = session.scalar(select(EventRegistration).where(
        EventRegistration.event_id == career.id, EventRegistration.user_id == demo["staff"].id))
    assert waiting.status == RegistrationStatus.registered

    # the old session and the old password are both useless now
    assert client.get("/profile").headers["location"] == "/login"
    r = client.post("/login", data={"email": old_email, "password": SEED_PASSWORD})
    assert r.status_code == 401
    # the email is free for a new, empty account
    r = client.post("/register", data={"email": old_email, "password": "secret123", "full_name": "Back Again"})
    assert "Check your email" in r.text


def test_posts_stay_with_a_deleted_author(client, session, demo):
    staff = demo["staff"]
    # staff wrote the pinned campus announcement
    log_in(client, staff)
    client.post("/profile/delete", data=delete_form(staff))
    session.expire_all()
    post = session.scalar(select(Announcement).where(Announcement.title.startswith("Campus hours")))
    assert post.author.full_name == "Deleted user"


def test_open_club_request_is_closed(client, session, demo):
    student = demo["student"]
    log_in(client, student)
    client.post("/profile/delete", data=delete_form(student))
    session.expire_all()
    club = session.scalar(select(Club).where(Club.name == "Blockchain & DAO Lab"))
    # out of the admin queue, kept in the history
    assert club.status == ClubStatus.rejected
    assert club.withdrawn_at is not None
    assert "deleted their account" in club.rejection_reason


def test_wrong_password_or_email_keeps_the_account(client, session, demo):
    student = demo["student"]
    log_in(client, student)
    for changes, error in (({"password": "wrong-one"}, "Password: incorrect"),
                           ({"email": "someone@auk.edu.ua"}, "isn't the email of your account"),
                           ({"understood": ""}, "Tick the box")):
        r = client.post("/profile/delete", data=delete_form(student, **changes))
        assert r.status_code == 422
        assert error in text(r)
        # the dialog opens again with the error
        assert "data-open-on-load" in r.text
    session.expire_all()
    assert session.get(User, student.id).deleted_at is None


def test_club_leader_must_hand_over_first(client, session, demo):
    leader = demo["leader"]
    log_in(client, leader)
    page = text(client.get("/profile"))
    assert "You lead Debate Society" in page
    assert 'data-dialog-open="delete-account"' not in page

    r = client.post("/profile/delete", data=delete_form(leader))
    assert r.status_code == 422
    session.expire_all()
    assert session.get(User, leader.id).deleted_at is None


def test_owner_cant_delete_the_account(client, session, demo, make_user):
    admin = demo["admin"]
    log_in(client, admin)
    assert "You are the owner" in text(client.get("/profile"))
    assert client.post("/profile/delete", data=delete_form(admin)).status_code == 422

    # once another admin is the owner it works
    second = make_user("second", Role.admin)
    move_owner(session, second, admin.id)
    session.commit()
    assert client.post("/profile/delete", data=delete_form(admin)).status_code == 200


def test_admin_search_skips_deleted_accounts(client, session, demo):
    log_in(client, demo["student2"])
    client.post("/profile/delete", data=delete_form(demo["student2"]))
    session.expire_all()
    assert "Deleted user" not in [u.full_name for u in search_users(session)]
