import html
import logging
import re
from datetime import timedelta

from sqlalchemy import select

from app.deps import COOKIE_NAME
from app.log_filters import HideTokens
from app.models import User
from app.security import VERIFY_EMAIL, create_access_token, create_token
from tests.conftest import email

NEW_USER = {"email": email("newbie"), "password": "secret123", "full_name": "New Student"}


def catch_mail(monkeypatch) -> list:
    # keep the links the pages would email
    sent = []
    monkeypatch.setattr("app.routers.pages.auth.send_verification_link", lambda to, url: sent.append(url))
    return sent


def link_path(url: str) -> str:
    return "/verify-email?" + url.split("?", 1)[1]


def find(session, address: str) -> User:
    session.expire_all()
    return session.scalar(select(User).where(User.email == address))


def test_new_account_needs_the_email_link(monkeypatch, client, session):
    sent = catch_mail(monkeypatch)
    client.post("/register", data=NEW_USER)
    assert len(sent) == 1
    assert find(session, NEW_USER["email"]).email_verified_at is None

    r = client.post("/login", data={"email": NEW_USER["email"], "password": NEW_USER["password"]})
    assert r.status_code == 403
    assert "Confirm your email first" in r.text
    assert "set-cookie" not in r.headers
    # logging in with the right password sends a fresh link
    assert len(sent) == 2


def test_wrong_password_sends_no_link(monkeypatch, client):
    sent = catch_mail(monkeypatch)
    client.post("/register", data=NEW_USER)
    r = client.post("/login", data={"email": NEW_USER["email"], "password": "wrong-one"})
    assert r.status_code == 401
    assert len(sent) == 1


def test_link_confirms_the_email(monkeypatch, client, session):
    sent = catch_mail(monkeypatch)
    client.post("/register", data=NEW_USER)

    r = client.get(link_path(sent[0]))
    # no automatic login: the login page says the email is confirmed
    assert r.headers["location"] == "/login?done=verified"
    assert "set-cookie" not in r.headers
    assert "Your email is confirmed" in client.get(r.headers["location"]).text
    assert find(session, NEW_USER["email"]).email_verified_at is not None

    r = client.post("/login", data={"email": NEW_USER["email"], "password": NEW_USER["password"]})
    assert r.status_code == 303
    # opening the link again does no harm
    assert client.get(link_path(sent[0])).status_code == 303


def test_bad_links_are_refused(client, make_user):
    user = make_user()
    expired = create_token(user.id, VERIFY_EMAIL, timedelta(minutes=-1))
    # a login token is not an email link
    for token in ("made-up", expired, create_access_token(user.id)):
        r = client.get(f"/verify-email?token={token}")
        assert r.status_code == 422
        # the page escapes the apostrophe: isn&#39;t
        assert "expired or isn't valid" in html.unescape(r.text)


def test_email_link_is_not_a_login_token(client, make_user):
    user = make_user()
    client.cookies.set(COOKIE_NAME, create_token(user.id, VERIFY_EMAIL, timedelta(hours=1)))
    assert client.get("/profile").headers["location"] == "/login"


def test_api_login_refuses_unverified(client):
    client.post("/api/auth/register", json=NEW_USER)
    r = client.post("/api/auth/login", data={"username": NEW_USER["email"], "password": NEW_USER["password"]})
    assert r.status_code == 403


def test_reset_link_also_confirms_the_email(monkeypatch, client, session):
    catch_mail(monkeypatch)
    client.post("/register", data=NEW_USER)
    links = []
    monkeypatch.setattr("app.routers.pages.auth.send_reset_link", lambda to, url: links.append(url))
    changed = []
    monkeypatch.setattr("app.routers.pages.auth.send_password_changed", lambda to: changed.append(to))
    client.post("/forgot-password", data={"email": NEW_USER["email"]})
    token = re.search(r"token=([\w-]+)", links[0]).group(1)

    client.post("/reset-password", data={"token": token, "password": "newpass123"})
    assert find(session, NEW_USER["email"]).email_verified_at is not None
    # the owner hears about every password change
    assert changed == [NEW_USER["email"]]


def test_pages_send_no_referrer(client):
    assert client.get("/login").headers["referrer-policy"] == "no-referrer"


def test_tokens_are_hidden_in_the_access_log():
    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 0, '%s - "%s %s HTTP/%s" %d',
                               ("1.2.3.4", "GET", "/reset-password?token=secret-value&x=1", "1.1", 200), None)
    HideTokens().filter(record)
    assert "secret-value" not in record.getMessage()
    assert "/reset-password?token=***&x=1" in record.getMessage()
