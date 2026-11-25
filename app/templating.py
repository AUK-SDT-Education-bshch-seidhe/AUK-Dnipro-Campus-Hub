from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.templating import Jinja2Templates

from app.config import settings

templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")

CAMPUS_TZ = ZoneInfo(settings.campus_timezone)
WEEKDAYS = ["", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def local(value: datetime, fmt: str = "%a %d %b, %H:%M") -> str:
    # the DB stores UTC; people read campus time
    return value.astimezone(CAMPUS_TZ).strftime(fmt)


templates.env.filters["local"] = local
templates.env.globals["WEEKDAYS"] = WEEKDAYS
templates.env.globals["now"] = lambda: datetime.now(CAMPUS_TZ)
