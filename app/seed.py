"""Demo data for local testing and the review: python -m app.seed

Safe to run again: rows that already exist are left alone.
All demo accounts use the password in SEED_PASSWORD (pass your own when seeding a public server).
"""
import sys
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import DEFAULT_SEED_PASSWORD, settings
from app.database import SessionLocal
from app.models import (Announcement, AuditAction, AuditEntry, Club, ClubCategory, ClubMembership, ClubStatus, Course,
                        CourseMeeting, Event, EventRegistration, Feedback, FeedbackKind, MembershipStatus, Notification,
                        NotificationKind, RegistrationStatus, Report, ReportReason, Role, TimetableEntry, User,
                        UserRole)
from app.security import hash_password

SEED_PASSWORD = settings.seed_password
# event times are written as campus wall-clock time
CAMPUS_TZ = ZoneInfo(settings.campus_timezone)


def get_or_create(session: Session, model, defaults: dict | None = None, **keys):
    row = session.scalar(select(model).filter_by(**keys))
    if row is None:
        row = model(**keys, **(defaults or {}))
        session.add(row)
        session.flush()
    return row


def user(session: Session, name: str, full_name: str, *roles: Role) -> User:
    u = get_or_create(
        session, User,
        email=f"{name}@{settings.allowed_email_domain}",
        # demo accounts are ready to log in, no email link needed
        defaults={"full_name": full_name, "password_hash": hash_password(SEED_PASSWORD),
                  "email_verified_at": datetime.now(UTC)},
    )
    # no roles given: a plain student; staff and admin accounts get only their own role
    for role in roles or (Role.student,):
        get_or_create(session, UserRole, user_id=u.id, role=role)
    return u


def course(session: Session, code: str, title: str, instructor: str, room: str,
           weekdays: list[int], start: time, end: time) -> Course:
    c = get_or_create(session, Course, code=code,
                      defaults={"title": title, "instructor": instructor, "room": room})
    for day in weekdays:
        get_or_create(session, CourseMeeting, course_id=c.id, weekday=day,
                      defaults={"start_time": start, "end_time": end})
    return c


def at(days: int, hour: int, minute: int = 0) -> datetime:
    day = datetime.now(CAMPUS_TZ).date() + timedelta(days=days)
    return datetime.combine(day, time(hour, minute), tzinfo=CAMPUS_TZ)


def days_until_saturday() -> int:
    # 1..7: never today, so the party can't come before "Career Fair Prep" (tomorrow) in the tests
    return (4 - datetime.now(CAMPUS_TZ).weekday()) % 7 + 1


def event(session: Session, title: str, creator: User, club: Club | None, location: str,
          days: int, hour: int, hours_long: int, capacity: int | None) -> Event:
    starts = at(days, hour)
    times = {
        "starts_at": starts,
        "ends_at": starts + timedelta(hours=hours_long),
        "registration_deadline": starts - timedelta(hours=1),
    }
    e = get_or_create(session, Event, title=title, defaults={
        "club_id": club.id if club else None,
        "created_by": creator.id,
        "description": f"{title}. Demo event created by the seed script.",
        "location": location,
        "capacity": capacity,
        **times,
    })
    # dates are counted from today, so running the seed again keeps the demo events upcoming
    for name, value in times.items():
        setattr(e, name, value)
    return e


def seed(session: Session) -> None:
    student = user(session, "student", "Demo Student")
    # a clean account: in no club and at no event, to try every step from the start
    student2 = user(session, "student2", "Second Student")
    # fills the busy places instead: a join request and a seat at the full event
    student3 = user(session, "student3", "Third Student")
    leader = user(session, "leader", "Demo Leader", Role.student, Role.club_leader)
    staff = user(session, "staff", "Demo Staff", Role.staff)
    admin = user(session, "admin", "Demo Admin", Role.admin, Role.owner)

    sdt202 = course(session, "SDT 202", "Algorithms", "Bohdan Molodets", "704", [1, 3], time(10), time(11, 15))
    sdt208 = course(session, "SDT 208", "Backend Development", "Sergiy Tytenko", "301", [1, 3], time(14, 30), time(15, 45))
    course(session, "AI 212", "AI in Software Development", "Alisen Ozel", "801", [2, 4], time(16), time(17, 15))
    course(session, "SDT 251", "Calculus for Engineers", "Oleksandra Antoniouk", "302", [2, 4], time(11, 30), time(12, 45))
    course(session, "SDT 250", "Discrete Mathematical Structures", "Andrii Selivanov", "802", [5], time(9), time(10, 15))
    for c in (sdt202, sdt208):
        get_or_create(session, TimetableEntry, user_id=student.id, course_id=c.id)
    # overlaps SDT 208 on Monday, to show the timetable check in the demo (FR-18)
    course(session, "SDT 230", "Databases", "Guest Lecturer", "305", [1], time(15), time(16, 15))

    approved = {"status": ClubStatus.approved, "leader_id": leader.id, "reviewed_at": datetime.now(UTC)}
    robotics = get_or_create(session, Club, name="Robotics & Code Club", defaults={
        "description": "Weekly build sessions and hack nights.",
        "category": ClubCategory.technology, "requested_by": leader.id, **approved,
    })
    debate = get_or_create(session, Club, name="Debate Society", defaults={
        "description": "British Parliamentary debate, weekly motions.",
        "category": ClubCategory.academic, "requested_by": leader.id, **approved,
    })
    # waits in the admin's queue
    get_or_create(session, Club, name="Blockchain & DAO Lab", defaults={
        "description": "Write Solidity together and run a student DAO.",
        "category": ClubCategory.technology, "requested_by": student.id,
    })
    get_or_create(session, ClubMembership, club_id=robotics.id, user_id=student.id,
                  defaults={"status": MembershipStatus.approved, "decided_by": leader.id})
    get_or_create(session, ClubMembership, club_id=debate.id, user_id=student.id)
    get_or_create(session, ClubMembership, club_id=robotics.id, user_id=student3.id)

    # capacity 2 and already full, so the next sign-up goes to the waitlist
    career = event(session, "Career Fair Prep", staff, None, "Room 310", 1, 16, 2, capacity=2)
    for u, status in ((leader, RegistrationStatus.registered),
                      (student3, RegistrationStatus.registered),
                      (staff, RegistrationStatus.waitlisted)):
        get_or_create(session, EventRegistration, event_id=career.id, user_id=u.id, defaults={"status": status})
    event(session, "Robotics night: line follower", leader, robotics, "Lab 2", 2, 18, 2, capacity=24)
    event(session, "Debate open meetup", leader, debate, "Room 105", 6, 15, 2, capacity=30)
    # no seat limit: everyone who registers gets a place
    event(session, "Campus volunteering day", staff, None, "Main entrance", 3, 10, 4, capacity=None)
    # a weekend event the demo student goes to, so Saturday shows up in the week view
    party = event(session, "End of semester party", staff, None, "Student lounge",
                  days_until_saturday(), 19, 3, capacity=80)
    get_or_create(session, EventRegistration, event_id=party.id, user_id=student.id,
                  defaults={"status": RegistrationStatus.registered})

    hours = get_or_create(session, Announcement, title="Campus hours change from 15 December", defaults={
        "author_id": staff.id, "is_pinned": True,
        "body": "The library and study rooms move to shorter hours.",
    })
    get_or_create(session, Announcement, title="Bring a laptop on Friday", defaults={
        "author_id": leader.id, "club_id": robotics.id,
        "body": "Install Arduino IDE before the session. Kits are provided.",
    })

    # a short history, so the notifications page isn't empty in the demo (FR-26)
    for u, kind, message, link, read in (
        (leader, NotificationKind.club_approved,
         'Your club "Robotics & Code Club" was approved. You are its leader now.', f"/clubs/{robotics.id}", True),
        (leader, NotificationKind.role_granted, "You have been granted the club leader role", "/profile", True),
        (staff, NotificationKind.role_granted, "You have been granted the staff role", "/profile", True),
        (student, NotificationKind.membership_approved,
         "Your request to join Robotics & Code Club has been approved.", f"/clubs/{robotics.id}", False),
    ):
        get_or_create(session, Notification, user_id=u.id, kind=kind,
                      defaults={"message": message, "link": link, "is_read": read})

    # the same story in the admin's activity log
    for actor, action, club, person, details in (
        (leader, AuditAction.club_proposed, robotics, None, None),
        (admin, AuditAction.club_approved, robotics, None, None),
        (leader, AuditAction.club_proposed, debate, None, None),
        (admin, AuditAction.club_approved, debate, None, None),
        (admin, AuditAction.role_granted, None, staff, Role.staff),
        (leader, AuditAction.member_approved, robotics, student, None),
    ):
        get_or_create(session, AuditEntry, actor_id=actor.id, action=action,
                      object_id=club.id if club else None, user_id=person.id if person else None, defaults={
                          "object_type": "club" if club else None, "object_label": club.name if club else None,
                          "details": details,
                      })
    # open reports for the admin's Reports tab: two on one event, one on a post
    for reporter, object_type, obj, reason, details in (
        (student, "event", career, ReportReason.wrong_info, "The poster in the hall says Room 210, not 310."),
        (student3, "event", career, ReportReason.other, None),
        (student2, "post", hours, ReportReason.wrong_info, "The library closes at 20:00, not 18:00."),
    ):
        get_or_create(session, Report, reporter_id=reporter.id, object_type=object_type, object_id=obj.id,
                      defaults={"reason": reason, "details": details})

    # the Feedback tab: open items from a student and a guest, one already done
    for author, kind, message, page, contact, done in (
        (student, FeedbackKind.problem, "The week view jumps back to Monday when I open an event and go back.",
         "/schedule", None, False),
        (None, FeedbackKind.idea, "It would help to see club events in my phone calendar.",
         "/events", "guest@example.com", False),
        (student3, FeedbackKind.other, "Nice site! The join button was easy to find.", "/clubs", None, True),
    ):
        get_or_create(session, Feedback, message=message, defaults={
            "user_id": author.id if author else None, "kind": kind, "page": page, "contact_email": contact,
            "resolved_at": datetime.now(UTC) if done else None, "resolved_by": admin.id if done else None,
        })
    session.commit()


def refuse_public_default_password() -> None:
    url = settings.database_url.lower()
    is_local = "localhost" in url or "127.0.0.1" in url
    if not is_local and SEED_PASSWORD == DEFAULT_SEED_PASSWORD:
        sys.exit("This database isn't local and SEED_PASSWORD is the public default. "
                 "Run: env SEED_PASSWORD=<password> python -m app.seed")


if __name__ == "__main__":
    refuse_public_default_password()
    with SessionLocal() as session:
        seed(session)
    print(f"Seeded. Log in as student@, leader@, staff@ or admin@{settings.allowed_email_domain}, "
          f"password {SEED_PASSWORD}")
