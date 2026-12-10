from sqlalchemy import func, select

from app.demo_data import remove_demo
from app.models import (Announcement, AuditEntry, Club, Course, Event, EventRegistration, Feedback, FeedbackKind,
                        Notification, NotificationKind, RegistrationStatus, Report, Role, TimetableEntry, User)
from app.seed import seed
from tests.test_announcement_edit import make_post
from tests.test_organizer import make_club, make_event


def count(session, model) -> int:
    return session.scalar(select(func.count()).select_from(model))


def test_only_the_demo_rows_go(session, make_user):
    seed(session)
    owner = make_user("owner", Role.admin)
    real = make_user("real", Role.club_leader)
    club = make_club(session, real, name="Chess Club")
    event = make_event(session, real, club)
    post = make_post(session, real)
    demo_event = session.scalar(select(Event).where(Event.title == "Career Fair Prep"))
    sdt202 = session.scalar(select(Course).where(Course.code == "SDT 202"))
    session.add_all([
        TimetableEntry(user_id=real.id, course_id=sdt202.id),
        Feedback(user_id=real.id, kind=FeedbackKind.idea, message="More events please"),
        # a real person at a demo event, and told about it
        EventRegistration(event_id=demo_event.id, user_id=real.id, status=RegistrationStatus.registered),
        Notification(user_id=real.id, kind=NotificationKind.role_granted, message="Demo event moved",
                     link=f"/events/{demo_event.id}"),
        Notification(user_id=real.id, kind=NotificationKind.role_granted, message="Your role", link="/profile"),
    ])
    session.commit()

    remove_demo(session)
    session.commit()
    session.expire_all()

    assert set(session.scalars(select(User.email))) == {owner.email, real.email}
    assert list(session.scalars(select(Club.id))) == [club.id]
    assert list(session.scalars(select(Event.id))) == [event.id]
    assert list(session.scalars(select(Announcement.id))) == [post.id]
    assert list(session.scalars(select(Feedback.user_id))) == [real.id]
    assert count(session, Report) == 0 and count(session, AuditEntry) == 0
    assert list(session.scalars(select(Notification.link))) == ["/profile"]
    assert count(session, EventRegistration) == 0
    # the real courses and the timetable built on them stay; the made-up clash course goes
    codes = set(session.scalars(select(Course.code)))
    assert "SDT 202" in codes and "SDT 230" not in codes and len(codes) == 5
    assert count(session, TimetableEntry) == 1
    assert {r.role for r in session.get(User, owner.id).roles} == {Role.admin}


def test_nothing_to_remove_on_a_clean_database(session, make_user):
    make_user("real")
    counts = remove_demo(session)
    session.commit()
    assert set(counts.values()) == {0} and count(session, User) == 1
