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


def test_framework_errors_are_pages(client, make_user):
    log_in(client, make_user("student"))
    for url in ["/no-such-page", "/events/abc", "/clubs/abc"]:
        r = client.get(url)
        assert r.status_code == 404 and "Page not found" in r.text, url
        # still logged in on the error page
        assert "Log out" in r.text
    # the API keeps JSON
    assert client.get("/api/no-such-thing").json() == {"detail": "Not Found"}


def test_cancel_after_start_is_refused(client, session, demo):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import select

    from app.models import Event

    career = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    career.registration_deadline = career.starts_at = datetime.now(UTC) - timedelta(minutes=5)
    session.commit()
    r = client.delete(f"/api/events/{career.id}/registration", headers=auth_headers(demo["leader"]))
    assert r.status_code == 422 and r.json()["detail"] == "The event has already started"
