import json
import logging

import pytest
import sentry_sdk
from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from app import monitoring
from app.config import settings
from app.deps import COOKIE_NAME, get_optional_user
from app.errors import register_error_handlers
from app.security import create_access_token

probe = FastAPI()
probe.mount("/static", StaticFiles(directory="app/static"), name="static")
register_error_handlers(probe)


@probe.get("/leak")
def leak():
    # what could ride along with a report: an access log line, an app log line, data in the error text
    logging.getLogger("uvicorn.access").info('203.0.113.7:51000 - "GET /events HTTP/1.1" 200')
    logging.getLogger("app").warning("mail to someone@auk.edu.ua failed, link /reset?token=abc123")
    raise ValueError("Key (email)=(someone@auk.edu.ua) already exists")


@probe.get("/api/crash")
@probe.get("/crash")
def crash(user=Depends(get_optional_user)):
    raise RuntimeError("something broke")


@pytest.fixture
def sent(monkeypatch):
    """Sentry turned on with a fake DSN; the reports land in this list instead of going out."""
    events = []

    class Catch(Transport):
        def capture_envelope(self, envelope):
            events.extend(item.payload.json for item in envelope.items if item.type == "event")

    monkeypatch.setattr(settings, "sentry_dsn", "https://key@o1.ingest.de.sentry.io/1")
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: real_init(transport=Catch, **options))
    assert monitoring.init_monitoring()
    yield events
    # back to no Sentry for the other tests
    real_init(dsn=None)


def without_source(event: dict) -> dict:
    # a report shows the code lines around the crash; this test writes the private values in its own code
    for error in event["exception"]["values"]:
        for frame in error.get("stacktrace", {}).get("frames", []):
            for key in ("pre_context", "context_line", "post_context"):
                frame.pop(key, None)
    return event


def crash_client() -> TestClient:
    return TestClient(probe, raise_server_exceptions=False)


def test_without_a_dsn_nothing_is_sent():
    assert settings.sentry_dsn == ""
    assert monitoring.init_monitoring() is False
    page = crash_client().get("/crash")
    assert page.status_code == 500 and "add this code" not in page.text
    assert crash_client().get("/api/crash").json() == {"detail": "Internal server error", "error_id": None}


def test_a_crash_is_reported_once_with_its_code_on_the_page(sent):
    page = crash_client().get("/crash")
    sentry_sdk.flush()
    [event] = sent
    assert page.status_code == 500
    assert event["event_id"] in page.text and "add this code" in page.text
    assert event["exception"]["values"][-1]["type"] == "RuntimeError"
    # the route, not the URL with its ids and query
    assert event["transaction"] == "/crash"


def test_the_api_returns_the_code(sent):
    body = crash_client().get("/api/crash").json()
    sentry_sdk.flush()
    assert body["error_id"] == sent[0]["event_id"]


def test_a_report_holds_no_private_data(sent, make_user):
    user = make_user("student")
    token = create_access_token(user.id)
    client = crash_client()
    client.cookies.set(COOKIE_NAME, token)
    client.get("/crash?token=reset-secret", headers={"Authorization": f"Bearer {token}"})
    sentry_sdk.flush()
    [event] = sent
    report = json.dumps(event)
    # cookie and Authorization values show as [Filtered], the URL has no query
    for private in (token, "reset-secret", user.email, user.full_name):
        assert private not in report
    # only the account id (no IP address), to see how many people hit the same error
    assert event["user"] == {"id": str(user.id)}


def test_error_text_is_cleaned(sent):
    crash_client().get("/leak")
    sentry_sdk.flush()
    [event] = sent
    report = json.dumps(without_source(event))
    for private in ("someone@auk.edu.ua", "203.0.113.7", "abc123"):
        assert private not in report
    assert "Key (email)=([email]) already exists" in report


def test_log_lines_sent_with_a_report_are_cleaned():
    # sentry-sdk 3 sends no log lines by default; if a later version does, they are cleaned too
    event = {"breadcrumbs": {"values": [
        {"message": "mail to someone@auk.edu.ua failed, link /reset?token=abc123"},
        {"message": '203.0.113.7:51000 - "GET /events HTTP/1.1" 200'},
    ]}}
    messages = [crumb["message"] for crumb in monitoring.hide_private(event, {})["breadcrumbs"]["values"]]
    assert messages == ["mail to [email] failed, link /reset?token=***", '[ip]:51000 - "GET /events HTTP/1.1" 200']
