import re
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.models import PasswordResetToken
from app.services.password_reset import hash_token
from tests.conftest import email


def ask_for_link(client, name="student"):
    return client.post("/forgot-password", data={"email": email(name)})


def raw_token(monkeypatch, client, name="student"):
    # catch the link the mailer would send
    sent = {}
    monkeypatch.setattr("app.routers.pages.auth.send_reset_link", lambda to, url: sent.update(to=to, url=url))
    ask_for_link(client, name)
    return re.search(r"token=([\w-]+)", sent["url"]).group(1)


def tokens(session):
    session.expire_all()
    return session.scalars(select(PasswordResetToken)).all()


def test_login_page_links_to_reset(client):
    assert 'href="/forgot-password"' in client.get("/login").text


def test_unknown_email_gets_the_same_answer(client, session, make_user):
    make_user()
    known = ask_for_link(client, "student")
    unknown = ask_for_link(client, "nobody")
    assert known.status_code == unknown.status_code == 200
    assert "If an account with this email exists" in unknown.text
    assert session.scalar(select(func.count()).select_from(PasswordResetToken)) == 1


def test_only_the_hash_is_stored(monkeypatch, client, session, make_user):
    make_user()
    token = raw_token(monkeypatch, client)
    [row] = tokens(session)
    assert row.token_hash == hash_token(token)
    assert token not in row.token_hash


def test_new_link_replaces_the_old_one(monkeypatch, client, session, make_user):
    make_user()
    first = raw_token(monkeypatch, client)
    raw_token(monkeypatch, client)
    assert len(tokens(session)) == 1
    r = client.post("/reset-password", data={"token": first, "password": "newpass123"})
    assert r.status_code == 422


def test_reset_changes_the_password(monkeypatch, client, make_user):
    user = make_user()
    token = raw_token(monkeypatch, client)
    r = client.post("/reset-password", data={"token": token, "password": "newpass123"})
    # no automatic login: back to the login page with a message
    assert r.headers["location"] == "/login?done=reset"
    assert "set-cookie" not in r.headers
    assert "Your password is changed" in client.get(r.headers["location"]).text
    assert client.post("/login", data={"email": user.email, "password": "secret123"}).status_code == 401
    assert client.post("/login", data={"email": user.email, "password": "newpass123"}).status_code == 303


def test_link_works_only_once(monkeypatch, client, make_user):
    make_user()
    token = raw_token(monkeypatch, client)
    client.post("/reset-password", data={"token": token, "password": "newpass123"})
    r = client.post("/reset-password", data={"token": token, "password": "another123"})
    assert r.status_code == 422
    assert "expired or was already used" in r.text


def test_expired_link_is_refused(monkeypatch, client, session, make_user):
    make_user()
    token = raw_token(monkeypatch, client)
    [row] = tokens(session)
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    session.commit()
    r = client.post("/reset-password", data={"token": token, "password": "newpass123"})
    assert r.status_code == 422


def test_made_up_token_is_refused(client):
    r = client.post("/reset-password", data={"token": "not-a-real-token", "password": "newpass123"})
    assert r.status_code == 422


def test_short_password_keeps_the_form(monkeypatch, client, make_user):
    make_user()
    token = raw_token(monkeypatch, client)
    r = client.post("/reset-password", data={"token": token, "password": "short"})
    assert r.status_code == 422
    assert f'value="{token}"' in r.text


def test_used_link_shows_the_error_when_opened(monkeypatch, client, make_user):
    make_user()
    token = raw_token(monkeypatch, client)
    assert 'name="password"' in client.get(f"/reset-password?token={token}").text
    client.post("/reset-password", data={"token": token, "password": "newpass123"})
    html = client.get(f"/reset-password?token={token}").text
    assert "expired or was already used" in html
    assert 'name="password"' not in html
