from sqlalchemy import select

from app.models import ClubMembership, MembershipStatus, Notification, NotificationKind, Role
from app.services.moderation import is_moderating, moderation_reason
from tests.conftest import auth_headers, log_in
from tests.test_announcement_edit import make_post
from tests.test_event_edit import edit_body
from tests.test_organizer import event_body, make_club, make_event


def messages(session, user, kind):
    session.expire_all()
    return list(session.scalars(select(Notification.message).where(
        Notification.user_id == user.id, Notification.kind == kind)))


# --- the rules

def test_only_an_admin_changing_someone_elses_content_is_moderating(make_user):
    admin = make_user("admin", Role.admin)
    staff = make_user("staff", Role.staff)
    assert is_moderating(admin, staff.id)
    assert not is_moderating(admin, admin.id)
    assert not is_moderating(staff, admin.id)


def test_moderating_needs_a_reason(make_user):
    admin = make_user("admin", Role.admin)
    author = make_user("author")
    assert moderation_reason(admin, author.id, "  Wrong room  ") == "Wrong room"
    for empty in (None, "", "   "):
        try:
            moderation_reason(admin, author.id, empty)
        except Exception as exc:
            assert "author" in str(exc)
        else:
            raise AssertionError("an empty reason was accepted")


def test_own_content_needs_no_reason(make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    assert moderation_reason(admin, admin.id, None) is None
    # a reason sent anyway is ignored
    assert moderation_reason(leader, leader.id, "why not") is None


# --- edits

def test_admin_edits_an_event_with_a_reason(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    no_reason = client.put(f"/api/events/{event.id}", json=edit_body(capacity=2), headers=auth_headers(admin))
    assert no_reason.status_code == 422
    response = client.put(f"/api/events/{event.id}", json=edit_body(capacity=2, reason="Wrong room number"),
                          headers=auth_headers(admin))
    assert response.status_code == 200, response.text
    assert messages(session, leader, NotificationKind.content_edited) == [
        'An admin edited your event "Robotics open day". Reason: Wrong room number']


def test_organizer_edit_sends_no_moderation_notice(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    client.put(f"/api/events/{event.id}", json=edit_body(capacity=2), headers=auth_headers(leader))
    assert messages(session, leader, NotificationKind.content_edited) == []


def test_admin_edits_a_post_with_a_reason(client, session, make_user):
    admin = make_user("admin", Role.admin)
    staff = make_user("staff", Role.staff)
    post = make_post(session, staff)
    body = {"title": "Room change", "body": "Room 305."}
    assert client.put(f"/api/announcements/{post.id}", json=body, headers=auth_headers(admin)).status_code == 422
    response = client.put(f"/api/announcements/{post.id}", json=body | {"reason": "Phone number removed"},
                          headers=auth_headers(admin))
    assert response.status_code == 200
    assert messages(session, staff, NotificationKind.content_edited) == [
        'An admin edited your post "Room change". Reason: Phone number removed']


def test_edit_page_asks_the_admin_for_a_reason(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    post = make_post(session, leader, make_club(session, leader, name="Chess Club"))
    log_in(client, admin)
    assert 'name="reason"' in client.get(f"/events/{event.id}/edit").text
    assert 'name="reason"' in client.get(f"/announcements/{post.id}/edit").text
    log_in(client, leader)
    assert 'name="reason"' not in client.get(f"/events/{event.id}/edit").text


# --- hiding

def test_hiding_someone_elses_item_needs_a_reason_and_tells_the_author(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    url = f"/api/admin/events/{event.id}/hidden"
    assert client.patch(url, json={"is_hidden": True}, headers=auth_headers(admin)).status_code == 422
    response = client.patch(url, json={"is_hidden": True, "reason": "Duplicate event"}, headers=auth_headers(admin))
    assert response.status_code == 200 and response.json()["is_hidden"] is True
    assert messages(session, leader, NotificationKind.content_hidden) == [
        'An admin hid your event "Career Fair Prep". Reason: Duplicate event']
    # showing it again needs no reason
    assert client.patch(url, json={"is_hidden": False}, headers=auth_headers(admin)).status_code == 200


def test_hiding_a_club_tells_its_leader(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    client.patch(f"/api/admin/clubs/{club.id}/hidden", json={"is_hidden": True, "reason": "Inactive"},
                 headers=auth_headers(admin))
    assert messages(session, leader, NotificationKind.content_hidden) == [
        f'An admin hid your club "{club.name}". Reason: Inactive']


def test_admin_hides_own_item_without_a_reason(client, session, make_user):
    admin = make_user("admin", Role.admin)
    post = make_post(session, admin)
    response = client.patch(f"/api/admin/announcements/{post.id}/hidden", json={"is_hidden": True},
                            headers=auth_headers(admin))
    assert response.status_code == 200


def test_content_page_shows_the_missing_reason(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    log_in(client, admin)
    row = client.patch(f"/admin/events/{event.id}/hidden", data={"is_hidden": "true"})
    assert row.status_code == 422
    assert 'role="alert"' in row.text and "Visible" in row.text


# --- what the admin sees

def test_admin_opens_any_club_post(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    post = make_post(session, leader, make_club(session, leader))
    log_in(client, admin)
    assert client.get(f"/announcements/{post.id}").status_code == 200


def test_admin_only_watches(client, session, make_user):
    admin = make_user("admin", Role.admin)
    leader = make_user("leader", Role.club_leader)
    member, joining = make_user("member"), make_user("joining")
    club = make_club(session, leader)
    session.add(ClubMembership(club_id=club.id, user_id=member.id, status=MembershipStatus.approved))
    request = ClubMembership(club_id=club.id, user_id=joining.id, status=MembershipStatus.pending)
    session.add(request)
    event = make_event(session, leader, club)
    h = auth_headers(admin)

    # taking part needs a separate account
    for method, url, body in [
        ("post", f"/api/events/{event.id}/registration", None),
        ("post", "/api/events", event_body(club.id)),
        ("post", "/api/events", event_body()),
        ("post", "/api/announcements", {"title": "Hi", "body": "Text", "club_id": club.id}),
        ("post", "/api/announcements", {"title": "Hi", "body": "Text", "club_id": None}),
        ("post", f"/api/clubs/{club.id}/requests/{request.id}/approve", None),
        ("delete", f"/api/clubs/{club.id}/members/{member.id}", None),
    ]:
        r = client.request(method, url, json=body, headers=h)
        assert r.status_code == 403, (method, url, r.text)

    # but the admin still sees everything, with no buttons to decide
    log_in(client, admin)
    page = client.get(f"/clubs/{club.id}/manage")
    assert page.status_code == 200 and joining.email in page.text
    assert "/approve" not in page.text and "/remove" not in page.text and "Create event" not in page.text
    detail = client.get(f"/events/{event.id}").text
    assert f"/events/{event.id}/register" not in detail and "Manage event" in detail
    assert 'href="/events/new"' not in client.get("/events").text
    assert 'href="/announcements/new"' not in client.get("/announcements").text
