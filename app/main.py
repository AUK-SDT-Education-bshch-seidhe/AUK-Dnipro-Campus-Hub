import logging
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import COOKIE_NAME, set_login_cookie
from app.errors import register_error_handlers
from app.log_filters import HideTokens
from app.routers.api import admin as api_admin
from app.routers.api import announcements as api_announcements
from app.routers.api import auth as api_auth
from app.routers.api import clubs as api_clubs
from app.routers.api import courses as api_courses
from app.routers.api import notifications as api_notifications
from app.routers.api import events as api_events
from app.routers.api import users as api_users
from app.routers.pages import admin as pages_admin
from app.routers.pages import auth as pages_auth
from app.routers.pages import clubs as pages_clubs
from app.routers.pages import events as pages_events
from app.routers.pages import notifications as pages_notifications
from app.routers.pages import profile as pages_profile
from app.routers.pages import schedule as pages_schedule
from app.routers.pages import announcements as pages_announcements

app = FastAPI(title="AUK Dnipro Campus Hub")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
register_error_handlers(app)
# the access log writes every URL, and reset / verify links carry a token in the URL
logging.getLogger("uvicorn.access").addFilter(HideTokens())


@app.middleware("http")
async def no_referrer(request: Request, call_next):
    # pages with a token in the URL load fonts and scripts from other sites: don't send them the URL
    response = await call_next(request)
    response.headers["Referrer-Policy"] = "no-referrer"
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
               pages_auth, pages_profile, pages_admin, pages_clubs, pages_events, pages_schedule, pages_announcements,
               pages_notifications):
    app.include_router(module.router)


@app.get("/health")
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
