from sqlalchemy import select

from app.models import AuditEntry, Report, ReportReason, Role
from tests.conftest import auth_headers, log_in
from tests.test_announcement_edit import make_post
from tests.test_organizer import make_club, make_event


def saved(session) -> list[Report]:
    session.expire_all()
    return list(session.scalars(select(Report).order_by(Report.id)))


def body(object_type="event", object_id=1, **changes) -> dict:
    return {"object_type": object_type, "object_id": object_id, "reason": "spam", **changes}


# --- sending

def test_a_student_reports_an_event_from_its_page(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    student = make_user("student")
    log_in(client, student)
    assert f"/report?object_type=event&object_id={event.id}" in client.get(f"/events/{event.id}").text
    page = client.get(f"/report?object_type=event&object_id={event.id}")
    assert page.status_code == 200 and event.title in page.text
    r = client.post("/report", data={"object_type": "event", "object_id": event.id, "reason": "wrong_info",
                                     "details": "  The room is wrong  "})
    assert r.status_code == 200 and "Thank you" in r.text
    [report] = saved(session)
    assert (report.reporter_id, report.object_type, report.object_id, report.reason, report.details) == (
        student.id, "event", event.id, ReportReason.wrong_info, "The room is wrong")


def test_reporting_through_the_api(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    post = make_post(session, leader)
    student = make_user("student")
    for object_type, object_id in (("club", club.id), ("post", post.id)):
        r = client.post("/api/reports", json=body(object_type, object_id), headers=auth_headers(student))
        assert r.status_code == 201, r.text
    assert [(r.object_type, r.object_id) for r in saved(session)] == [("club", club.id), ("post", post.id)]


def test_a_second_open_report_from_the_same_person_is_refused(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    student = make_user("student")
    assert client.post("/api/reports", json=body(object_id=event.id), headers=auth_headers(student)).status_code == 201
    again = client.post("/api/reports", json=body(object_id=event.id, reason="offensive"), headers=auth_headers(student))
    assert again.status_code == 409
    # someone else still can
    other = make_user("other")
    assert client.post("/api/reports", json=body(object_id=event.id), headers=auth_headers(other)).status_code == 201
    assert len(saved(session)) == 2


def test_no_reporting_your_own_or_as_an_admin(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    own = client.post("/api/reports", json=body(object_id=event.id), headers=auth_headers(leader))
    assert own.status_code == 409
    admin = make_user("admin", Role.admin)
    assert client.post("/api/reports", json=body(object_id=event.id), headers=auth_headers(admin)).status_code == 403
    # and the pages don't offer the link to them
    for user in (leader, admin):
        log_in(client, user)
        assert "/report?" not in client.get(f"/events/{event.id}").text
    assert saved(session) == []


def test_what_you_cant_see_you_cant_report(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    club = make_club(session, leader)
    # a club-only post is for members
    post = make_post(session, leader, club=club)
    student = make_user("student")
    for object_type, object_id in (("post", post.id), ("event", 999), ("thing", 1)):
        r = client.post("/api/reports", json=body(object_type, object_id), headers=auth_headers(student))
        assert r.status_code in (404, 422), (object_type, r.status_code)
    log_in(client, student)
    assert client.get(f"/report?object_type=post&object_id={post.id}").status_code == 404
    assert saved(session) == []


def test_bad_input_shows_the_form_again(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    log_in(client, make_user("student"))
    r = client.post("/report", data={"object_type": "event", "object_id": event.id, "reason": "nonsense"})
    assert r.status_code == 422 and "Send report" in r.text
    assert saved(session) == []


def test_reports_need_an_account(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    assert client.post("/api/reports", json=body(object_id=event.id)).status_code == 401
    # the form sends a guest to log in
    assert client.get(f"/report?object_type=event&object_id={event.id}", follow_redirects=False).status_code in (303, 401)


# --- handling

def reported_event(client, session, make_user):
    leader = make_user("leader", Role.club_leader)
    event = make_event(session, leader, make_club(session, leader))
    for name in ("one", "two"):
        client.post("/api/reports", json=body(object_id=event.id, details=f"from {name}"),
                    headers=auth_headers(make_user(name)))
    return event


def test_admin_sees_one_entry_per_item_without_who_reported(client, session, make_user):
    event = reported_event(client, session, make_user)
    admin = make_user("admin", Role.admin)
    [item] = client.get("/api/admin/reports", headers=auth_headers(admin)).json()
    assert (item["object_type"], item["object_id"], item["label"]) == ("event", event.id, event.title)
    assert [r["details"] for r in item["reports"]] == ["from one", "from two"]
    assert "reporter_id" not in item["reports"][0]
    log_in(client, admin)
    page = client.get("/admin/reports")
    assert page.status_code == 200 and event.title in page.text and "from two" in page.text
    assert client.get("/admin/reports/badge").text.strip().endswith("</span>")


def test_hiding_closes_the_reports(client, session, make_user):
    event = reported_event(client, session, make_user)
    admin = make_user("admin", Role.admin)
    log_in(client, admin)
    no_reason = client.post(f"/admin/reports/event/{event.id}/hide", data={"reason": ""})
    assert no_reason.status_code == 422 and all(r.resolved_at is None for r in saved(session))
    r = client.post(f"/admin/reports/event/{event.id}/hide", data={"reason": "Spam"})
    assert r.status_code == 200 and "Hidden" in r.text
    assert [(x.outcome, x.resolved_by) for x in saved(session)] == [("hidden", admin.id)] * 2
    assert client.get("/api/admin/reports", headers=auth_headers(admin)).json() == []


def test_hiding_from_the_content_tab_closes_them_too(client, session, make_user):
    event = reported_event(client, session, make_user)
    admin = make_user("admin", Role.admin)
    r = client.patch(f"/api/admin/events/{event.id}/hidden", json={"is_hidden": True, "reason": "Spam"},
                     headers=auth_headers(admin))
    assert r.status_code == 200, r.text
    assert {x.outcome for x in saved(session)} == {"hidden"}


def test_dismissing_keeps_the_item_and_is_logged(client, session, make_user):
    event = reported_event(client, session, make_user)
    admin = make_user("admin", Role.admin)
    r = client.post(f"/api/admin/reports/event/{event.id}/dismiss", headers=auth_headers(admin))
    assert r.status_code == 204
    assert {x.outcome for x in saved(session)} == {"dismissed"}
    session.refresh(event)
    assert not event.is_hidden
    actions = list(session.scalars(select(AuditEntry.action)))
    assert "reports_dismissed" in actions
    # nothing open left to dismiss
    again = client.post(f"/api/admin/reports/event/{event.id}/dismiss", headers=auth_headers(admin))
    assert again.status_code == 409
    # after a dismissal the same person may report again
    student = make_user("three")
    assert client.post("/api/reports", json=body(object_id=event.id), headers=auth_headers(student)).status_code == 201


def test_only_admins_handle_reports(client, session, make_user):
    event = reported_event(client, session, make_user)
    staff = make_user("staff", Role.staff)
    assert client.get("/api/admin/reports", headers=auth_headers(staff)).status_code == 403
    assert client.post(f"/api/admin/reports/event/{event.id}/dismiss", headers=auth_headers(staff)).status_code == 403
