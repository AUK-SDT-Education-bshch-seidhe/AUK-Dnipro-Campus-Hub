from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.database import get_session
from app.routers import auth, users

app = FastAPI(title="AUK Dnipro Campus Hub")
app.include_router(auth.router)
app.include_router(users.router)


@app.get("/health")
def health(session: Session = Depends(get_session)):
    session.execute(text("SELECT 1"))
    return {"status": "ok", "database": "ok"}
