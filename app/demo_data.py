"""Show which rows in a database come from the demo seed, and remove them before real users come.

    python -m app.demo_data            what is there, demo and other (read only, changes nothing)
    python -m app.demo_data --delete   remove the demo accounts and everything they made

Run it against production with DATABASE_URL='postgresql+psycopg://...' in front. Back the database up first.
Other accounts stay, with their roles, sessions and timetables; so does the course list, except the
made-up course the seed adds to show a timetable clash.
"""
import sys

from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.config import settings
from app.database import SessionLocal
from app.models import (Announcement, AuditEntry, Club, Course, Event, EventRegistration, Feedback, Notification,
                        Report, User)

# the accounts python -m app.seed makes
DEMO_NAMES = ("student", "student2", "student3", "leader", "staff", "admin")
# the seed's made-up course that overlaps SDT 208, to show the clash check
DEMO_COURSE = ("SDT 230", "Guest Lecturer")
LINKS = {"club": "/clubs/{}", "event": "/events/{}", "post": "/announcements/{}"}


def demo_emails() -> set[str]:
    return {f"{name}@{settings.allowed_email_domain}" for name in DEMO_NAMES}


def owned(session: Session, model, column, demo_ids: set[int], label) -> None:
    rows = session.scalars(select(model)).all()
    demo = [r for r in rows if getattr(r, column) in demo_ids]
    other = [r for r in rows if getattr(r, column) not in demo_ids]
    print(f"\n{model.__tablename__}: {len(rows)} ({len(demo)} by demo accounts, {len(other)} by others)")
    for r in other:
        print(f"  [other] #{r.id} {label(r)}")


def report(session: Session) -> None:
    url = make_url(settings.database_url)
    print(f"Database: {url.host}/{url.database}")
    print(f"Migration: {session.scalar(text('SELECT version_num FROM alembic_version'))}")

    emails = demo_emails()
    users = session.scalars(select(User).order_by(User.id)).all()
    demo_ids = {u.id for u in users if u.email in emails}
    print(f"\nusers: {len(users)} ({len(demo_ids)} demo)")
    for u in users:
        roles = ", ".join(sorted(r.role.value for r in u.roles)) or "-"
        tag = "demo " if u.id in demo_ids else "other"
        deleted = " (deleted)" if u.deleted_at else ""
        print(f"  [{tag}] #{u.id} {u.email} | {roles} | since {u.created_at:%Y-%m-%d}{deleted}")

    owned(session, Club, "requested_by", demo_ids, lambda c: f"{c.name} ({c.status.value})")
    owned(session, Event, "created_by", demo_ids, lambda e: f"{e.title} ({e.starts_at:%Y-%m-%d})")
    owned(session, Announcement, "author_id", demo_ids, lambda a: a.title)
    owned(session, Feedback, "user_id", demo_ids, lambda f: f"{f.kind.value}: {f.message[:60]}")
    owned(session, Report, "reporter_id", demo_ids, lambda r: f"{r.object_type} #{r.object_id}: {r.reason.value}")

    print(f"\ncourses: {session.scalar(select(func.count()).select_from(Course))}")
    for c in session.scalars(select(Course).order_by(Course.code)):
        print(f"  {c.code} {c.title} ({c.instructor})")
    for model in (EventRegistration, Notification, AuditEntry):
        print(f"{model.__tablename__}: {session.scalar(select(func.count()).select_from(model))}")


def remove_demo(session: Session) -> dict[str, int]:
    """Delete the demo accounts and what they made; no commit, so the caller decides."""
    demo_ids = set(session.scalars(select(User.id).where(User.email.in_(demo_emails()))))
    clubs = set(session.scalars(select(Club.id).where(
        or_(Club.requested_by.in_(demo_ids), Club.leader_id.in_(demo_ids)))))
    # a demo club takes its events and posts with it (CASCADE), whoever wrote them
    events = set(session.scalars(select(Event.id).where(
        or_(Event.created_by.in_(demo_ids), Event.club_id.in_(clubs)))))
    posts = set(session.scalars(select(Announcement.id).where(
        or_(Announcement.author_id.in_(demo_ids), Announcement.club_id.in_(clubs)))))
    gone = {"club": clubs, "event": events, "post": posts}

    def about_gone(type_column, id_column):
        return or_(*[(type_column == kind) & id_column.in_(ids) for kind, ids in gone.items()])

    counts = {}

    def run(name, statement):
        counts[name] = session.execute(statement).rowcount

    run("reports", delete(Report).where(or_(Report.reporter_id.in_(demo_ids),
                                            about_gone(Report.object_type, Report.object_id))))
    # the seed's guest feedback leaves an example.com address, a domain no real person has
    run("feedback", delete(Feedback).where(or_(Feedback.user_id.in_(demo_ids),
                                               Feedback.contact_email.like("%@example.com"))))
    # the log is only added to; demo history is the one exception
    run("audit_log", delete(AuditEntry).where(or_(
        AuditEntry.actor_id.in_(demo_ids), AuditEntry.user_id.in_(demo_ids),
        about_gone(AuditEntry.object_type, AuditEntry.object_id))))
    # a real account's notification that links to a demo club, event or post would lead to "not found"
    links = [LINKS[kind].format(i) for kind, ids in gone.items() for i in ids]
    run("notifications", delete(Notification).where(Notification.link.in_(links)))
    run("announcements", delete(Announcement).where(Announcement.id.in_(posts)))
    run("events", delete(Event).where(Event.id.in_(events)))
    run("clubs", delete(Club).where(Club.id.in_(clubs)))
    run("courses", delete(Course).where(Course.code == DEMO_COURSE[0], Course.instructor == DEMO_COURSE[1]))
    # roles, memberships, registrations, timetables and their own notifications go with them (CASCADE)
    run("users", delete(User).where(User.id.in_(demo_ids)))
    return counts


if __name__ == "__main__":
    with SessionLocal() as session:
        if "--delete" not in sys.argv:
            session.execute(text("SET TRANSACTION READ ONLY"))
            report(session)
            session.rollback()
            sys.exit()
        report(session)
        host = make_url(settings.database_url).host
        print(f"\nThis deletes the demo accounts above and everything they made on {host}.")
        if input("Have a backup? Type the database host to go on: ").strip() != host:
            sys.exit("Cancelled, nothing changed.")
        counts = remove_demo(session)
        session.commit()
        print("Deleted: " + ", ".join(f"{n} {name}" for name, n in counts.items()))
