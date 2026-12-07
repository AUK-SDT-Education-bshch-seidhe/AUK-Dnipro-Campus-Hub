from datetime import UTC, datetime, timedelta

import jwt

from app.config import settings
from app.deps import COOKIE_NAME
from app.security import ACCESS, ALGORITHM, create_access_token, decode_access_token
from app.services.password_reset import request_reset, reset_password
from tests.conftest import auth_headers


def old_token(user_id: int, issued: timedelta, logged_in: timedelta, sid: str = "a" * 32) -> str:
    # a token as the server would have made it some time ago
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "purpose": ACCESS, "sid": sid,
               "iat": int((now - issued).timestamp()), "auth_time": int((now - logged_in).timestamp()),
               "exp": int((now + timedelta(days=1)).timestamp())}
    return jwt.encode(payload, settings.jwt_secret, algorithm=ALGORITHM)


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_logout_page_ends_the_session(client, make_user):
    user = make_user()
    token = create_access_token(user.id)
    client.cookies.set(COOKIE_NAME, token)
    client.post("/logout")
    # a copy of the token, e.g. from another tab or device, stops working too
    assert client.get("/api/users/me", headers=bearer(token)).status_code == 401


def test_api_logout_ends_refreshed_tokens_too(client, make_user):
    user = make_user()
    token = create_access_token(user.id)
    fresh = client.post("/api/auth/refresh", headers=bearer(token)).json()["access_token"]
    assert decode_access_token(fresh).session_id == decode_access_token(token).session_id

    assert client.post("/api/auth/logout", headers=bearer(fresh)).status_code == 204
    assert client.get("/api/users/me", headers=bearer(token)).status_code == 401
    assert client.get("/api/users/me", headers=bearer(fresh)).status_code == 401
    assert client.post("/api/auth/refresh", headers=bearer(fresh)).status_code == 401
    # logging in again starts a new session that works
    assert client.get("/api/users/me", headers=auth_headers(user)).status_code == 200


def test_active_user_gets_a_fresh_cookie(client, make_user):
    user = make_user()
    client.cookies.set(COOKIE_NAME, old_token(user.id, issued=timedelta(hours=25), logged_in=timedelta(days=3)))
    r = client.get("/profile")
    assert r.status_code == 200
    fresh = decode_access_token(r.cookies[COOKIE_NAME])
    assert fresh.session_id == "a" * 32
    assert datetime.now(UTC) - fresh.issued_at < timedelta(minutes=1)
    # the login time stays, so the 30-day limit still counts from the real login
    assert datetime.now(UTC) - fresh.auth_time > timedelta(days=2)


def test_new_cookie_is_not_renewed(client, make_user):
    user = make_user()
    client.cookies.set(COOKIE_NAME, create_access_token(user.id))
    r = client.get("/profile")
    assert r.status_code == 200
    assert COOKIE_NAME not in r.cookies


def test_refresh_stops_at_the_hard_limit(client, make_user):
    user = make_user()
    token = old_token(user.id, issued=timedelta(hours=1), logged_in=timedelta(days=settings.session_max_days, hours=1))
    assert client.get("/api/users/me", headers=bearer(token)).status_code == 401

    # a refresh near the limit can't give a token that outlives it
    near = old_token(user.id, issued=timedelta(hours=25), logged_in=timedelta(days=settings.session_max_days - 1))
    fresh = client.post("/api/auth/refresh", headers=bearer(near)).json()["access_token"]
    exp = datetime.fromtimestamp(jwt.decode(fresh, options={"verify_signature": False})["exp"], UTC)
    assert exp - datetime.now(UTC) < timedelta(days=1, minutes=1)


def test_password_reset_logs_out_everywhere(client, session, make_user):
    user = make_user()
    before = old_token(user.id, issued=timedelta(minutes=5), logged_in=timedelta(minutes=5), sid="b" * 32)
    # an old session, refreshed after the reset, must not pass either
    refreshed_later = old_token(user.id, issued=timedelta(0), logged_in=timedelta(hours=2))

    reset_password(session, request_reset(session, user.email), "newpass123")

    assert client.get("/api/users/me", headers=bearer(before)).status_code == 401
    assert client.get("/api/users/me", headers=bearer(refreshed_later)).status_code == 401
    r = client.post("/api/auth/login", data={"username": user.email, "password": "newpass123"})
    assert client.get("/api/users/me", headers=bearer(r.json()["access_token"])).status_code == 200


def test_old_style_token_is_refused(client, make_user):
    # tokens made before sessions existed have no sid: their owners log in once more
    user = make_user()
    token = jwt.encode({"sub": str(user.id), "purpose": ACCESS, "exp": datetime.now(UTC) + timedelta(hours=1)},
                       settings.jwt_secret, algorithm=ALGORITHM)
    assert client.get("/api/users/me", headers=bearer(token)).status_code == 401


def test_logout_without_a_session_still_works(client):
    r = client.post("/logout", follow_redirects=False)
    assert r.status_code == 303
    assert client.post("/api/auth/logout").status_code == 401


def test_log_out_everywhere_from_the_profile(client, make_user):
    user = make_user()
    phone = old_token(user.id, issued=timedelta(hours=1), logged_in=timedelta(hours=1), sid="c" * 32)
    client.cookies.set(COOKIE_NAME, old_token(user.id, issued=timedelta(hours=1), logged_in=timedelta(hours=1)))
    r = client.post("/profile/logout-everywhere", follow_redirects=False)
    assert r.headers["location"] == "/login?done=logged_out"
    assert client.get("/api/users/me", headers=bearer(phone)).status_code == 401
    assert "logged out on all devices" in client.get("/login?done=logged_out").text
    # a new login after that works
    assert client.get("/api/users/me", headers=auth_headers(user)).status_code == 200


def test_log_out_everywhere_through_the_api(client, make_user):
    user = make_user()
    laptop = old_token(user.id, issued=timedelta(hours=1), logged_in=timedelta(days=2))
    phone = old_token(user.id, issued=timedelta(hours=1), logged_in=timedelta(hours=1), sid="c" * 32)
    assert client.post("/api/auth/logout-all", headers=bearer(phone)).status_code == 204
    assert client.get("/api/users/me", headers=bearer(laptop)).status_code == 401
    assert client.get("/api/users/me", headers=bearer(phone)).status_code == 401
