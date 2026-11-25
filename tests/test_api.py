from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.deps import require_role
from app.errors import register_error_handlers
from app.models import Role, User, UserRole
from tests.conftest import email


def test_register_creates_student(client, session):
    messy_email = "  " + email("New.User").upper() + " "
    r = client.post(
        "/api/auth/register",
        json={"email": messy_email, "password": "secret123", "full_name": "New User"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == email("new.user")
    assert body["roles"] == ["student"]
    assert "password_hash" not in body

    user = session.scalar(select(User).where(User.email == email("new.user")))
    assert user.password_hash.startswith("$2b$")
    assert [r.role for r in user.roles] == [Role.student]


def test_register_duplicate_email_is_409(client, registered):
    r = client.post(
        "/api/auth/register",
        json={"email": registered["email"], "password": "other1234", "full_name": "Copy"},
    )
    assert r.status_code == 409


def test_register_rejects_other_domain(client):
    r = client.post(
        "/api/auth/register",
        json={"email": "someone@gmail.com", "password": "secret123", "full_name": "X"},
    )
    assert r.status_code == 422


def test_register_rejects_password_over_72_bytes(client):
    # 40 Cyrillic letters = 80 bytes
    r = client.post(
        "/api/auth/register",
        json={"email": email("long"), "password": "ї" * 40, "full_name": "X"},
    )
    assert r.status_code == 422


def test_login_returns_token(client, registered):
    r = client.post(
        "/api/auth/login",
        data={"username": registered["email"], "password": registered["password"]},
    )
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"


def test_login_wrong_password_and_unknown_email_look_the_same(client, registered):
    wrong = client.post("/api/auth/login", data={"username": registered["email"], "password": "nope"})
    unknown = client.post("/api/auth/login", data={"username": email("ghost"), "password": "nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_me_requires_token(client):
    assert client.get("/api/users/me").status_code == 401
    assert client.get("/api/users/me", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_me_returns_current_user(client, registered):
    r = client.get("/api/users/me", headers=registered["headers"])
    assert r.status_code == 200
    assert r.json()["email"] == registered["email"]


def test_patch_me_updates_only_sent_fields(client, registered, session):
    h = registered["headers"]
    client.patch("/api/users/me", headers=h, json={"program": "Software Engineering", "year_of_study": 2})
    r = client.patch("/api/users/me", headers=h, json={"program": None})
    assert r.status_code == 200
    assert r.json()["program"] is None
    assert r.json()["year_of_study"] == 2

    user = session.scalar(select(User).where(User.email == registered["email"]))
    assert (user.program, user.year_of_study) == (None, 2)


def test_patch_me_validates_input(client, registered):
    h = registered["headers"]
    assert client.patch("/api/users/me", headers=h, json={"year_of_study": 9}).status_code == 422
    assert client.patch("/api/users/me", headers=h, json={"full_name": None}).status_code == 422


def test_require_role(registered, session):
    guarded = FastAPI()
    register_error_handlers(guarded)

    @guarded.get("/api/admin")
    def admin_only(user=Depends(require_role(Role.admin))):
        return {"ok": True}

    c = TestClient(guarded)
    assert c.get("/api/admin").status_code == 401
    assert c.get("/api/admin", headers=registered["headers"]).status_code == 403

    user = session.scalar(select(User).where(User.email == registered["email"]))
    session.add(UserRole(user_id=user.id, role=Role.admin))
    session.commit()
    assert c.get("/api/admin", headers=registered["headers"]).status_code == 200
