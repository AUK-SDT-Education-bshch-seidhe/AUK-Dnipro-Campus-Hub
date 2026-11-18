from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.services import announcements as service
from app.templating import templates

router = APIRouter(include_in_schema=False)


@router.get("/news")
def news_page(request: Request, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return templates.TemplateResponse(request, "news.html", {"user": user, "posts": service.feed(session, user)})
