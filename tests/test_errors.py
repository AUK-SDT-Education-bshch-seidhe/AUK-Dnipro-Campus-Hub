from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient

from app.errors import Conflict, Forbidden, NotFound, ValidationFailed, register_error_handlers
from app.models import Role
from tests.conftest import auth_headers, log_in

ERRORS = {"404": NotFound, "403": Forbidden, "409": Conflict, "422": ValidationFailed}

probe = FastAPI()
# error.html extends base.html, which links /static
probe.mount("/static", StaticFiles(directory="app/static"), name="static")
register_error_handlers(probe)


@probe.get("/api/fail/{code}")
@probe.get("/fail/{code}")
def fail(code: str):
    raise ERRORS[code]("Something specific")


def test_api_errors_are_json():
    c = TestClient(probe)
    for code in ERRORS:
        r = c.get(f"/api/fail/{code}")
        assert r.status_code == int(code)
        assert r.json() == {"detail": "Something specific"}


def test_page_errors_are_html():
    r = TestClient(probe).get("/fail/403")
    assert r.status_code == 403
    assert "text/html" in r.headers["content-type"]
    assert "Something specific" in r.text


def test_fixtures_give_roles_and_login(client, make_user):
    admin = make_user("admin", Role.admin)
    r = client.get("/api/users/me", headers=auth_headers(admin))
    assert sorted(r.json()["roles"]) == ["admin", "student"]

    log_in(client, admin)
    assert client.get("/profile").status_code == 200
