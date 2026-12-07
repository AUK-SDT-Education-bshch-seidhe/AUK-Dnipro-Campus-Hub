from datetime import UTC, datetime

from sqlalchemy import select

from app.models import User
from tests.conftest import email, log_in


def register_in_browser(client, session, name="browser"):
    # register, confirm the email (as the link would), then log in through the form
    client.post("/register", data={"email": email(name), "password": "secret123", "full_name": "Browser User"})
    user = session.scalar(select(User).where(User.email == email(name)))
    user.email_verified_at = datetime.now(UTC)
    session.commit()
    r = client.post("/login", data={"email": email(name), "password": "secret123"})
    client.cookies.set("access_token", r.cookies["access_token"])
    return r


def test_anonymous_user_is_sent_to_login(client):
    assert client.get("/profile").headers["location"] == "/login"


SECTIONS = ["/events", "/clubs", "/schedule", "/announcements", "/profile", "/admin"]


def test_guest_sees_no_sections(client):
    # before login the public pages have no way into the app
    for page in ("/", "/login", "/register"):
        html = client.get(page).text
        for section in SECTIONS:
            assert f'href="{section}' not in html, (page, section)
    for section in SECTIONS:
        assert client.get(section).headers["location"] == "/login", section


def test_register_form_asks_to_confirm_the_email(client):
    r = client.post("/register", data={"email": email("browser"), "password": "secret123", "full_name": "Browser User"})
    assert r.status_code == 200
    assert "Check your email" in r.text
    assert "set-cookie" not in r.headers


def test_login_sets_an_httponly_cookie_and_shows_profile(client, session):
    r = register_in_browser(client, session)
    assert r.status_code == 303
    assert "httponly" in r.headers["set-cookie"].lower()

    page = client.get("/profile")
    assert page.status_code == 200
    assert "Browser User" in page.text


def test_register_form_shows_errors_and_keeps_input(client):
    r = client.post("/register", data={"email": "x@gmail.com", "password": "short", "full_name": "Kept Name"})
    assert r.status_code == 422
    assert "Password:" in r.text
    assert 'value="Kept Name"' in r.text


def test_login_form_wrong_password(client, session):
    register_in_browser(client, session)
    client.cookies.clear()
    r = client.post("/login", data={"email": email("browser"), "password": "wrong"})
    assert r.status_code == 401
    assert "Incorrect email or password" in r.text


def test_profile_save_returns_fragment_and_writes_db(client, session):
    register_in_browser(client, session)
    r = client.post(
        "/profile",
        data={"full_name": "Browser User", "program": "Software Engineering", "year_of_study": "2"},
        headers={"HX-Request": "true"},
    )
    assert r.status_code == 200
    assert 'id="profile"' in r.text
    assert "<html" not in r.text
    assert "Saved." in r.text

    user = session.scalar(select(User).where(User.email == email("browser")))
    assert (user.program, user.year_of_study) == ("Software Engineering", 2)


def test_logout_clears_cookie(client, session):
    register_in_browser(client, session)
    r = client.post("/logout")
    assert r.headers["location"] == "/login"
    assert "access_token=" in r.headers["set-cookie"]
    assert "Max-Age=0" in r.headers["set-cookie"] or "expires=" in r.headers["set-cookie"].lower()


def test_landing_for_guests(client, make_user):
    response = client.get("/")
    assert response.status_code == 200
    assert "Campus Hub" in response.text
    assert 'href="/login"' in response.text
    assert 'href="/register"' in response.text

    log_in(client, make_user())
    response = client.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/announcements"
