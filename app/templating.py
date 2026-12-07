from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.templating import Jinja2Templates

from app.config import settings

templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")

CAMPUS_TZ = ZoneInfo(settings.campus_timezone)
WEEKDAYS = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Stylesheets under static/css, in cascade order: base.html links them one by one.
# Order matters only where two rules have equal specificity: the later file wins.
# layout/responsive sits between the pages on purpose: it overrides the card padding
# of the pages above it on phones, while the pages below it keep their own padding.
# Pages wrapped in .pg use the new look; rules ending in :where(:not(.pg *)) style the
# pages without it (events, schedule, auth, forms), so the two never override each other.
CSS_MODULES = [
    "base/tokens",
    "base/base",
    "base/shape",
    "base/animations",
    "layout/header",
    "layout/page",
    "components/buttons",
    "components/forms",
    "components/messages",
    "components/tags",
    "components/rows",
    "components/water",
    "components/steps",
    "components/danger",
    "pages/auth",
    "pages/landing",
    "pages/profile",
    "pages/announcements",
    "pages/clubs",
    "pages/notifications",
    "pages/admin",
    "layout/responsive",
    "pages/errors",
    "pages/events",
    "pages/schedule",
    "layout/form-page",
]


def local(value: datetime, fmt: str = "%a %d %b, %H:%M") -> str:
    # the DB stores UTC; people read campus time
    return value.astimezone(CAMPUS_TZ).strftime(fmt)


templates.env.filters["local"] = local
templates.env.globals["WEEKDAYS"] = WEEKDAYS
templates.env.globals["CSS_MODULES"] = CSS_MODULES
templates.env.globals["CSS_BUNDLE"] = settings.css_bundle
templates.env.globals["now"] = lambda: datetime.now(CAMPUS_TZ)
