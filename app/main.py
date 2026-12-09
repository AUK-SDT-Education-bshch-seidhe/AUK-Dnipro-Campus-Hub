import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_session
from app.deps import COOKIE_NAME, set_login_cookie
from app.errors import register_error_handlers
from app.log_filters import HideTokens
from app.monitoring import init_monitoring
from app.routers.api import admin as api_admin
from app.routers.api import announcements as api_announcements
from app.routers.api import auth as api_auth
from app.routers.api import clubs as api_clubs
from app.routers.api import courses as api_courses
from app.routers.api import notifications as api_notifications
from app.routers.api import events as api_events
from app.routers.api import feedback as api_feedback
from app.routers.api import reports as api_reports
from app.routers.api import users as api_users
from app.routers.pages import admin as pages_admin
from app.routers.pages import auth as pages_auth
from app.routers.pages import clubs as pages_clubs
from app.routers.pages import events as pages_events
from app.routers.pages import feedback as pages_feedback
from app.routers.pages import info as pages_info
from app.routers.pages import reports as pages_reports
from app.routers.pages import notifications as pages_notifications
from app.routers.pages import profile as pages_profile
from app.routers.pages import schedule as pages_schedule
from app.routers.pages import announcements as pages_announcements

# before the app is made, so Sentry hooks into it; does nothing without SENTRY_DSN
init_monitoring()

# in production the API map isn't public: /docs, /redoc and /openapi.json answer 404
DOCS = {} if not settings.is_production else {"docs_url": None, "redoc_url": None, "openapi_url": None}
app = FastAPI(title="AUK Dnipro Campus Hub", **DOCS)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
register_error_handlers(app)
# the access log writes every URL, and reset / verify links carry a token in the URL
logging.getLogger("uvicorn.access").addFilter(HideTokens())


# where the browser may load things from. Anything else (an injected <script>, a script from
# another site, onclick="..." or href="javascript:...", a form posting to another site) is blocked.
# 'unsafe-inline' for styles only: a few templates use style="..." and htmx adds its own <style>
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
    "font-src 'self' https://fonts.gstatic.com",
    "img-src 'self' data:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])
# Swagger UI runs an inline script and loads from a CDN, so it gets no CSP (it is hidden in production anyway)
NO_CSP = ("/docs", "/docs/oauth2-redirect", "/redoc")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    # pages with a token in the URL load fonts from other sites: don't send them the URL
    response.headers["Referrer-Policy"] = "no-referrer"
    # trust the Content-Type we send, don't guess it (a text upload must not run as a script)
    response.headers["X-Content-Type-Options"] = "nosniff"
    # no other site may show our pages in a frame (clickjacking); frame-ancestors is the newer form
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path not in NO_CSP:
        response.headers["Content-Security-Policy"] = CSP
    if settings.is_production:
        # the browser uses https for this site for a year, even if someone types http://
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response

@app.middleware("http")
async def keep_session_alive(request: Request, call_next):
    # app.deps.get_login leaves a fresh token here when the cookie is more than a day old
    response = await call_next(request)
    token = getattr(request.state, "fresh_token", None)
    # skip if the route set or deleted the cookie itself (login, logout, account deletion)
    sets_cookie = any(h.startswith(f"{COOKIE_NAME}=") for h in response.headers.getlist("set-cookie"))
    if token and not sets_cookie:
        set_login_cookie(response, token)
    return response

# JSON API under /api, HTML pages everywhere else
for module in (api_auth, api_users, api_admin, api_clubs, api_events, api_courses, api_announcements, api_notifications,
               api_feedback, api_reports,
               pages_auth, pages_profile, pages_admin, pages_clubs, pages_events, pages_schedule, pages_announcements,
               pages_notifications, pages_feedback, pages_info, pages_reports):
    app.include_router(module.router)


@app.get("/health")
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
