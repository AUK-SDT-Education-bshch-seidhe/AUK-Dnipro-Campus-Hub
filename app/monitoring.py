"""Error reports to Sentry: an unhandled error is sent with its stack trace, so we hear about it
before anyone writes to us. Off unless SENTRY_DSN is set, so local runs and tests send nothing.

Sentry collects a lot by default (IP, cookies, request bodies, local variables). We switch that
off: a report says where the code broke and which page, not who or what they typed."""
import re

import sentry_sdk
from sentry_sdk.integrations.logging import ignore_logger_for_events

from app.config import settings
from app.log_filters import TOKEN

PRIVATE = {
    # no IP address or other details about the visitor
    "user_info": False,
    "cookies": {"mode": "off"},
    # only harmless headers, e.g. which browser; never Authorization
    "http_headers": {"request": {"mode": "allowlist", "terms": ["user-agent", "content-type", "accept"]}},
    # forms carry passwords and messages
    "http_bodies": [],
    # reset and verify links carry a token in the URL
    "url_query_params": {"mode": "off"},
    # the values of variables at the crash could be a password or a user's data
    "stack_frame_variables": False,
    "database_query_data": False,
}


EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
IP = re.compile(r"\b\d{1,3}(\.\d{1,3}){3}\b")


def scrub(text: str) -> str:
    text = TOKEN.sub(r"\1***", text)
    text = EMAIL.sub("[email]", text)
    return IP.sub("[ip]", text)


def hide_private(event, hint):
    """The last step before a report leaves: no email, IP or token in the error text or the log lines."""
    # an error text can hold data, e.g. the database says "Key (email)=(name@auk.edu.ua) already exists"
    for error in (event.get("exception") or {}).get("values", []):
        if isinstance(error.get("value"), str):
            error["value"] = scrub(error["value"])
    # log lines sent along with the report (breadcrumbs)
    for crumb in (event.get("breadcrumbs") or {}).get("values", []):
        if isinstance(crumb.get("message"), str):
            crumb["message"] = scrub(crumb["message"])
    if isinstance((event.get("logentry") or {}).get("message"), str):
        event["logentry"]["message"] = scrub(event["logentry"]["message"])
    return event


def init_monitoring() -> bool:
    if not settings.sentry_dsn:
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        # production and a test deploy show up apart
        environment=settings.environment,
        data_collection=PRIVATE,
        before_send=hide_private,
        # errors only: no performance tracing or profiling (they cost quota and slow requests)
        traces_sample_rate=None,
        profile_session_sample_rate=None,
    )
    # every line of the access log starts with the visitor's IP address
    ignore_logger_for_events("uvicorn.access")
    return True


def set_user(user_id: int) -> None:
    # only the id: enough to see that one person hit the same error several times
    if settings.sentry_dsn:
        sentry_sdk.set_user({"id": str(user_id)})


def report(exc: Exception) -> str | None:
    """Send the error now and return its id, which the error page shows; None when Sentry is off.
    Sentry's own hook sees the same exception later and doesn't send it twice."""
    if not settings.sentry_dsn:
        return None
    return sentry_sdk.capture_exception(exc)
