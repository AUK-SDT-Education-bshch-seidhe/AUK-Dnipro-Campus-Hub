from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from urllib.parse import quote

from fastapi.templating import Jinja2Templates
from markupsafe import Markup, escape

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


# one line of the admin activity log; the actor's name comes before it
ACTIVITY = {
    "club_proposed": "proposed the club {object}",
    "club_approved": "approved the club {object}",
    "club_rejected": "rejected the club {object}",
    "club_withdrawn": "withdrew the rejected club request {object}",
    "club_edited": "edited the club {object}",
    "club_deleted": "deleted the club {object}",
    "club_hidden": "hid the club {object}",
    "club_shown": "showed the club {object} again",
    "leader_changed": "made {user} the leader of {object}",
    "member_approved": "accepted {user} into {object}",
    "member_rejected": "turned down the request of {user} to join {object}",
    "member_removed": "removed {user} from {object}",
    "role_granted": "gave the {details} role to {user}",
    "role_revoked": "removed the {details} role from {user}",
    "owner_changed": "made {user} the owner",
    "event_created": "created the event {object}",
    "event_edited": "edited the event {object}",
    "event_cancelled": "cancelled the event {object}",
    "event_hidden": "hid the event {object}",
    "event_shown": "showed the event {object} again",
    "post_created": "posted {object}",
    "post_edited": "edited the post {object}",
    "post_hidden": "hid the post {object}",
    "post_shown": "showed the post {object} again",
    "reports_dismissed": "dismissed the reports on {object}",
    "account_deleted": "deleted their account",
}
OBJECT_URLS = {"club": "/clubs/{}", "event": "/events/{}", "post": "/announcements/{}"}


def person_link(user) -> Markup:
    # a deleted account has nothing left to look up
    if user.deleted_at is not None:
        return escape(user.full_name)
    return Markup('<a href="/admin/users?q={}">{}</a>').format(quote(user.email), user.full_name)


def describe(entry) -> Markup:
    """What happened, with links to the person and the club / event / post. Everything is escaped."""
    sentence = ACTIVITY.get(entry.action, entry.action.replace("_", " "))
    obj = escape(entry.object_label or "")
    # a deleted club has no page to open
    if entry.object_type in OBJECT_URLS and entry.action != "club_deleted":
        obj = Markup('<a href="{}">{}</a>').format(OBJECT_URLS[entry.object_type].format(entry.object_id), obj)
    user = person_link(entry.user) if entry.user else Markup("an account that no longer exists")
    details = (entry.details or "").replace("_", " ")
    return Markup(escape(sentence).replace("{object}", obj).replace("{user}", user)
                  .replace("{details}", escape(details)))


templates.env.filters["local"] = local
templates.env.globals["describe"] = describe
templates.env.globals["person_link"] = person_link
templates.env.globals["WEEKDAYS"] = WEEKDAYS
templates.env.globals["CSS_MODULES"] = CSS_MODULES
templates.env.globals["CSS_BUNDLE"] = settings.css_bundle
templates.env.globals["now"] = lambda: datetime.now(CAMPUS_TZ)
