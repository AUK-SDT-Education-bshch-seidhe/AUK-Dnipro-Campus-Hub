import json
import logging

from app import mailer
from app.config import settings


class FakeResponse:
    status = 201

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return b'{"messageId": "<test@brevo>"}'


def catch_requests(monkeypatch) -> list:
    # stand-in for urlopen: keeps the request instead of sending it
    sent = []
    monkeypatch.setattr(mailer.urllib.request, "urlopen",
                        lambda request, timeout=None: sent.append((request, timeout)) or FakeResponse())
    return sent


def test_without_settings_the_email_goes_to_the_log(monkeypatch, caplog):
    monkeypatch.setattr(settings, "brevo_api_key", "")
    monkeypatch.setattr(settings, "smtp_host", "")
    sent = catch_requests(monkeypatch)
    # alembic's logging config in conftest turns off loggers that already exist
    monkeypatch.setattr(mailer.log, "disabled", False)
    with caplog.at_level(logging.INFO, logger="uvicorn.error"):
        mailer.send_reset_link("student@auk.edu.ua", "https://hub.test/reset-password?token=abc")
    assert sent == []
    assert "https://hub.test/reset-password?token=abc" in caplog.text


def test_brevo_request(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "test-key")
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")  # Brevo wins over SMTP
    monkeypatch.setattr(settings, "mail_from", "Campus Hub <hub@example.com>")
    sent = catch_requests(monkeypatch)

    mailer.send_mail("student@auk.edu.ua", "Hello", "Body text")

    [(request, timeout)] = sent
    assert request.full_url == mailer.BREVO_URL
    assert request.get_method() == "POST"
    # urllib stores header names capitalized: "api-key" -> "Api-key"
    assert request.get_header("Api-key") == "test-key"
    assert request.get_header("Content-type") == "application/json"
    assert json.loads(request.data) == {
        "sender": {"name": "Campus Hub", "email": "hub@example.com"},
        "to": [{"email": "student@auk.edu.ua"}],
        "subject": "Hello",
        "textContent": "Body text",
    }
    assert timeout  # a hung API must not hang the worker forever


def test_reset_email_has_a_clickable_link(monkeypatch):
    monkeypatch.setattr(settings, "brevo_api_key", "test-key")
    sent = catch_requests(monkeypatch)

    mailer.send_reset_link("student@auk.edu.ua", "https://hub.test/reset-password?token=a&b")

    body = json.loads(sent[0][0].data)
    # the HTML version hides the URL behind the word "link", the text version keeps it for plain mail apps
    assert '<a href="https://hub.test/reset-password?token=a&amp;b">link</a>' in body["htmlContent"]
    assert "https://hub.test/reset-password?token=a&b" in body["textContent"]
