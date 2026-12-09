from fastapi import APIRouter, Depends, Request

from app.deps import get_optional_user
from app.models import User
from app.templating import templates

# pages anyone can read, logged in or not: they are linked from the footer and the sign-up form
router = APIRouter(include_in_schema=False)


@router.get("/rules")
def rules(request: Request, user: User | None = Depends(get_optional_user)):
    return templates.TemplateResponse(request, "rules.html", {"user": user})


@router.get("/privacy")
def privacy(request: Request, user: User | None = Depends(get_optional_user)):
    return templates.TemplateResponse(request, "privacy.html", {"user": user})
