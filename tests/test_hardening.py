import os
import re
import subprocess
import sys

from app.config import settings
from app.deps import COOKIE_NAME
from app.rate_limit import RateLimiter
from tests.conftest import email


def wrong_login(client, name="student"):
    return client.post("/login", data={"email": email(name), "password": "wrong-password"})


# --- rate limiter on its own

def test_limiter_allows_up_to_the_limit():
    limiter = RateLimiter(limit=3, window=60)
    assert [limiter.allow("a") for _ in range(4)] == [True, True, True, False]


def test_limiter_counts_each_key_apart():
    limiter = RateLimiter(limit=1, window=60)
    assert limiter.allow("a")
    assert limiter.allow("b")
    assert not limiter.allow("a")


def test_limiter_forgets_old_attempts(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr("app.rate_limit.time.monotonic", lambda: now[0])
    limiter = RateLimiter(limit=2, window=60)
    assert limiter.allow("a") and limiter.allow("a")
    assert not limiter.allow("a")
    now[0] += 61
    assert limiter.allow("a")


def test_refused_attempts_are_not_counted(monkeypatch):
    # someone who keeps trying is still let in once the window has passed
    now = [1000.0]
    monkeypatch.setattr("app.rate_limit.time.monotonic", lambda: now[0])
    limiter = RateLimiter(limit=1, window=60)
    assert limiter.allow("a")
    now[0] += 30
    assert not limiter.allow("a")
    now[0] += 31
    assert limiter.allow("a")


# --- rate limits on the routes

def test_login_page_stops_after_five_wrong_passwords(client, make_user):
    make_user()
    assert [wrong_login(client).status_code for _ in range(5)] == [401] * 5
    blocked = wrong_login(client)
    assert blocked.status_code == 429
    # the login form again with the message, not the error page
    assert "Too many attempts" in blocked.text
    assert 'action="/login"' in blocked.text


def test_login_limit_is_per_email(client, make_user):
    make_user("student")
    make_user("student2")
    for _ in range(5):
        wrong_login(client, "student")
    assert wrong_login(client, "student").status_code == 429
    # same IP, another account: still allowed (the whole campus shares one IP)
    assert wrong_login(client, "student2").status_code == 401


def test_login_limit_ignores_email_case(client, make_user):
    make_user()
    for _ in range(5):
        wrong_login(client)
    upper = client.post("/login", data={"email": email("student").upper(), "password": "x"})
    assert upper.status_code == 429


def test_api_login_shares_the_limit(client, make_user):
    make_user()
    for _ in range(5):
        wrong_login(client)
    response = client.post("/api/auth/login", data={"username": email("student"), "password": "wrong"})
    assert response.status_code == 429
    assert response.json()["detail"].startswith("Too many attempts")


def test_forgot_password_limit(client):
    for _ in range(3):
        assert client.post("/api/auth/forgot-password", json={"email": email("student")}).status_code == 202
    assert client.post("/forgot-password", data={"email": email("student")}).status_code == 429


def test_register_limit_per_ip(client):
    for i in range(20):
        data = {"email": email(f"user{i}"), "password": "secret123", "full_name": f"User {i}"}
        assert client.post("/api/auth/register", json=data).status_code == 201
    data = {"email": email("one_more"), "password": "secret123", "full_name": "One More"}
    assert client.post("/register", data=data).status_code == 429


# --- headers and cookie

def test_security_headers_on_pages(client):
    headers = client.get("/login").headers
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert headers["X-Frame-Options"] == "DENY"
    assert headers["Referrer-Policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    # plain http locally: no HSTS
    assert "Strict-Transport-Security" not in headers


def test_docs_page_works_locally_without_csp(client):
    response = client.get("/docs")
    assert response.status_code == 200
    assert "Content-Security-Policy" not in response.headers


def test_production_cookie_is_secure_and_hsts_is_on(client, make_user, monkeypatch):
    make_user()
    monkeypatch.setattr(settings, "environment", "production")
    response = client.post("/login", data={"email": email("student"), "password": "secret123"})
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    assert "Secure" in cookie and "HttpOnly" in cookie
    assert response.headers["Strict-Transport-Security"] == "max-age=31536000"


def test_local_cookie_is_not_secure(client, make_user):
    make_user()
    response = client.post("/login", data={"email": email("student"), "password": "secret123"})
    assert "Secure" not in response.headers["set-cookie"]


def test_production_hides_the_api_docs():
    # the docs routes are chosen when the app is created, so check a fresh import
    code = ("from fastapi.testclient import TestClient; from app.main import app; c = TestClient(app); "
            "print([c.get(p).status_code for p in ('/docs', '/redoc', '/openapi.json')])")
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            env={**os.environ, "ENVIRONMENT": "production"})
    assert result.stdout.strip() == "[404, 404, 404]", result.stderr


def test_pages_run_no_inline_or_outside_scripts(client):
    # the CSP blocks both, so they would silently stop working in the browser
    page = client.get("/login").text + client.get("/no-such-page").text
    assert "javascript:" not in page
    # url_for gives full URLs, so every script must point at this site
    scripts = re.findall(r'<script src="([^"]+)"', page)
    assert scripts and all(src.startswith("http://testserver/static/") for src in scripts)
    assert any(src.endswith("/js/htmx.min.js") for src in scripts)
    assert "script-src 'self';" in client.get("/login").headers["Content-Security-Policy"]


def test_pages_made_by_a_form_are_marked(client):
    # static/js/history.js turns these history entries into GETs, so "back" doesn't hit ERR_CACHE_MISS
    assert "data-form-result" in client.post("/login", data={"email": "x", "password": "y"}).text
    assert "data-form-result" not in client.get("/login").text
