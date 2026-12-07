import re

from sqlalchemy import select

from app.models import Club, User
from app.seed import SEED_PASSWORD
from tests.conftest import auth_headers, email

NEW_USER = {"email": email("newbie"), "password": "secret123", "full_name": "New Student"}


def catch(monkeypatch, name: str) -> list:
    sent = []
    monkeypatch.setattr(f"app.routers.api.auth.{name}", lambda *args: sent.append(args))
    return sent


def test_verify_email_through_the_api(monkeypatch, client, session):
    links = catch(monkeypatch, "send_verification_link")
    client.post("/api/auth/register", json=NEW_USER)
    login = {"username": NEW_USER["email"], "password": NEW_USER["password"]}
    r = client.post("/api/auth/login", data=login)
    assert r.status_code == 403
    # the right password sends a fresh link, like the login page
    assert len(links) == 2

    token = links[-1][1].split("token=")[1]
    assert client.post("/api/auth/verify-email", json={"token": "made-up"}).status_code == 422
    assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 204
    assert client.post("/api/auth/login", data=login).status_code == 200


def test_reset_password_through_the_api(monkeypatch, client, make_user):
    user = make_user()
    links = catch(monkeypatch, "send_reset_link")
    changed = catch(monkeypatch, "send_password_changed")

    known = client.post("/api/auth/forgot-password", json={"email": user.email})
    unknown = client.post("/api/auth/forgot-password", json={"email": email("nobody")})
    # the same answer, so the API doesn't tell which emails have an account
    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert len(links) == 1

    token = re.search(r"token=([\w-]+)", links[0][1]).group(1)
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "newpass123"}).status_code == 204
    assert changed == [(user.email,)]
    # one use only
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "other1234"}).status_code == 422
    r = client.post("/api/auth/login", data={"username": user.email, "password": "newpass123"})
    assert r.status_code == 200


def test_delete_account_through_the_api(client, session, demo):
    student2 = demo["student2"]
    headers = auth_headers(student2)
    r = client.request("DELETE", "/api/users/me", json={"password": "wrong-one"}, headers=headers)
    assert r.status_code == 403

    r = client.request("DELETE", "/api/users/me", json={"password": SEED_PASSWORD}, headers=headers)
    assert r.status_code == 204
    session.expire_all()
    assert session.get(User, student2.id).deleted_at is not None
    # the token stops working
    assert client.get("/api/users/me", headers=headers).status_code == 401


def test_club_leader_cant_delete_through_the_api(client, session, demo):
    r = client.request("DELETE", "/api/users/me", json={"password": SEED_PASSWORD}, headers=auth_headers(demo["leader"]))
    assert r.status_code == 409
    assert "Hand the club" in r.json()["detail"]


def test_transfer_leadership_through_the_api(client, session, demo):
    club = session.scalar(select(Club).where(Club.name == "Robotics & Code Club"))
    url = f"/api/clubs/{club.id}/leader"
    assert client.post(url, json={"member_id": demo["student"].id}, headers=auth_headers(demo["student"])).status_code == 403
    r = client.post(url, json={"member_id": demo["student"].id}, headers=auth_headers(demo["leader"]))
    assert r.status_code == 200
    session.expire_all()
    assert session.get(Club, club.id).leader_id == demo["student"].id
