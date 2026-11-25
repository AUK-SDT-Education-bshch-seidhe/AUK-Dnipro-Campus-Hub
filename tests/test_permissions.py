import pytest

from app.errors import Forbidden
from app.models import Club, Event, Role
from app.permissions import ensure_can_manage_event, ensure_can_post, ensure_club_leader, has_role


@pytest.fixture
def people(make_user):
    return {
        "student": make_user("student"),
        "leader": make_user("leader", Role.club_leader),
        "other_leader": make_user("other_leader", Role.club_leader),
        "staff": make_user("staff", Role.staff),
        "other_staff": make_user("other_staff", Role.staff),
        "admin": make_user("admin", Role.admin),
    }


def test_has_role(people):
    assert has_role(people["leader"], Role.club_leader)
    assert has_role(people["leader"], Role.student)
    assert has_role(people["staff"], Role.admin, Role.staff)
    assert not has_role(people["student"], Role.staff, Role.admin)


def test_only_leader_or_admin_manages_club(people):
    club = Club(leader_id=people["leader"].id)
    ensure_club_leader(people["leader"], club)
    ensure_club_leader(people["admin"], club)
    # has the club_leader role, but not of this club
    with pytest.raises(Forbidden):
        ensure_club_leader(people["other_leader"], club)


def test_club_event_is_managed_by_its_leader(people):
    club = Club(leader_id=people["leader"].id)
    # created by someone else, e.g. a co-organizer
    event = Event(created_by=people["student"].id, club=club)

    ensure_can_manage_event(people["leader"], event)
    ensure_can_manage_event(people["student"], event)
    ensure_can_manage_event(people["admin"], event)
    for name in ("other_leader", "staff"):
        with pytest.raises(Forbidden):
            ensure_can_manage_event(people[name], event)


def test_official_event_is_managed_by_any_staff(people):
    event = Event(created_by=people["staff"].id, club=None)

    ensure_can_manage_event(people["staff"], event)
    ensure_can_manage_event(people["other_staff"], event)
    for name in ("student", "leader"):
        with pytest.raises(Forbidden):
            ensure_can_manage_event(people[name], event)


def test_campus_wide_post_needs_staff_or_admin(people):
    ensure_can_post(people["staff"], None)
    ensure_can_post(people["admin"], None)
    for name in ("student", "leader"):
        with pytest.raises(Forbidden):
            ensure_can_post(people[name], None)


def test_club_post_needs_that_clubs_leader(people):
    club = Club(leader_id=people["leader"].id)

    ensure_can_post(people["leader"], club)
    ensure_can_post(people["admin"], club)
    for name in ("other_leader", "staff", "student"):
        with pytest.raises(Forbidden):
            ensure_can_post(people[name], club)
