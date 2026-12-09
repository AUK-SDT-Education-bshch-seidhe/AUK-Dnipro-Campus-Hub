from sqlalchemy import select

from app.models import Feedback, FeedbackKind, Role
from tests.conftest import auth_headers, log_in


def saved(session) -> list[Feedback]:
    session.expire_all()
    return list(session.scalars(select(Feedback).order_by(Feedback.id)))


def form(**changes) -> dict:
    return {"kind": "problem", "message": "The map does not load.", "page": "/events/3", "contact_email": "",
            **changes}


# --- sending

def test_every_page_links_to_feedback_with_its_path(client, make_user):
    log_in(client, make_user("student"))
    assert 'href="/feedback?page=/events"' in client.get("/events").text
    # a guest sees it too, e.g. someone who can't log in
    client.cookies.clear()
    assert 'href="/feedback?page=/login"' in client.get("/login").text


def test_a_logged_in_user_sends_feedback(client, session, make_user):
    student = make_user("student")
    log_in(client, student)
    page = client.get("/feedback?page=/events/3")
    assert page.status_code == 200 and 'value="/events/3"' in page.text
    # a logged-in user is answered at the account email, so the form doesn't ask for one
    assert 'name="contact_email"' not in page.text
    r = client.post("/feedback", data=form(contact_email="other@example.com"))
    assert r.status_code == 200 and "Thank you" in r.text
    [item] = saved(session)
    assert (item.user_id, item.kind, item.page, item.contact_email) == (
        student.id, FeedbackKind.problem, "/events/3", None)


def test_a_guest_can_leave_an_email(client, session):
    assert 'name="contact_email"' in client.get("/feedback").text
    r = client.post("/feedback", data=form(kind="idea", contact_email="Guest@Example.com"))
    assert r.status_code == 200, r.text
    [item] = saved(session)
    assert (item.user_id, item.kind, item.contact_email) == (None, FeedbackKind.idea, "guest@example.com")


def test_bad_input_shows_the_form_again(client, session):
    r = client.post("/feedback", data=form(message="   "))
    assert r.status_code == 422 and "Message" in r.text
    r = client.post("/feedback", data=form(contact_email="not an email"))
    assert r.status_code == 422 and "valid email" in r.text
    assert saved(session) == []


def test_only_a_path_on_this_site_is_kept(client, session):
    client.post("/feedback", data=form(page="https://evil.example/x"))
    client.post("/feedback", data=form(page="//evil.example/x"))
    assert [item.page for item in saved(session)] == [None, None]


def test_sending_is_limited(client, session):
    for _ in range(10):
        assert client.post("/feedback", data=form()).status_code == 200
    r = client.post("/feedback", data=form())
    assert r.status_code == 429 and "Too many" in r.text
    assert len(saved(session)) == 10


def test_api_send_works_with_and_without_a_login(client, session, make_user):
    student = make_user("student")
    body = {"kind": "other", "message": "Nice work"}
    assert client.post("/api/feedback", json=body).status_code == 201
    r = client.post("/api/feedback", json=body, headers=auth_headers(student))
    assert r.status_code == 201, r.text
    assert r.json()["user"]["id"] == student.id
    assert client.post("/api/feedback", json={"kind": "nope", "message": "x"}).status_code == 422


# --- reading it in admin

def test_admin_sees_open_feedback_and_marks_it_done(client, session, make_user):
    admin = make_user("admin", Role.admin)
    client.post("/feedback", data=form(message="Line one\nline <b>two</b>"))
    log_in(client, admin)
    assert client.get("/admin/feedback/badge").text.strip().endswith(">1</span>")
    page = client.get("/admin/feedback").text
    assert "Line one\nline &lt;b&gt;two&lt;/b&gt;" in page and "Mark done" in page
    item = saved(session)[0]
    row = client.patch(f"/admin/feedback/{item.id}", data={"done": "true"})
    assert row.status_code == 200 and "Reopen" in row.text
    assert saved(session)[0].resolved_by == admin.id
    assert client.get("/admin/feedback/badge").text.strip() == ""
    assert "No open feedback" in client.get("/admin/feedback").text
    assert "Line one" in client.get("/admin/feedback?show=done").text


def test_api_lists_and_reopens(client, session, make_user):
    admin = make_user("admin", Role.admin)
    client.post("/api/feedback", json={"kind": "idea", "message": "Dark mode"})
    [item] = client.get("/api/admin/feedback", headers=auth_headers(admin)).json()
    assert item["resolved_at"] is None and item["user"] is None
    r = client.patch(f"/api/admin/feedback/{item['id']}", json={"done": True}, headers=auth_headers(admin))
    assert r.json()["resolved_at"] is not None
    assert client.get("/api/admin/feedback", headers=auth_headers(admin)).json() == []
    r = client.patch(f"/api/admin/feedback/{item['id']}", json={"done": False}, headers=auth_headers(admin))
    assert r.json()["resolved_at"] is None
    assert client.patch("/api/admin/feedback/999", json={"done": True}, headers=auth_headers(admin)).status_code == 404


def test_only_admins_read_feedback(client, make_user):
    staff = make_user("staff", Role.staff)
    assert client.get("/api/admin/feedback", headers=auth_headers(staff)).status_code == 403
    log_in(client, staff)
    assert client.get("/admin/feedback").status_code == 403
