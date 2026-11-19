from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_session
from app.errors import register_error_handlers
from app.routers.api import auth as api_auth
from app.routers.api import users as api_users
from app.routers.pages import auth as pages_auth
from app.routers.pages import profile as pages_profile
from app.routers.pages import clubs as pages_clubs
from app.routers.pages import announcements as pages_announcements

app = FastAPI(title="AUK Dnipro Campus Hub")
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
register_error_handlers(app)

app.include_router(api_auth.router)
app.include_router(api_users.router)
app.include_router(pages_auth.router)
app.include_router(pages_profile.router)
app.include_router(pages_clubs.router)
app.include_router(pages_announcements.router)


@app.get("/health")
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
