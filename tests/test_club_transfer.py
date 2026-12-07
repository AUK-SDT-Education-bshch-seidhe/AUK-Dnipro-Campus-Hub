import html

from sqlalchemy import select

from app.models import Club, ClubMembership, MembershipStatus, Notification, Role, User
from app.permissions import has_role
from tests.conftest import log_in


def robotics(session) -> Club:
    session.expire_all()
    return session.scalar(select(Club).where(Club.name == "Robotics & Code Club"))


def test_leader_hands_the_club_to_a_member(client, session, demo):
    leader, student = demo["leader"], demo["student"]
    club = robotics(session)
    log_in(client, leader)

    r = client.post(f"/clubs/{club.id}/transfer", data={"member_id": student.id, "confirm": club.name})
    assert r.headers["location"] == f"/clubs/{club.id}"

    club = robotics(session)
    assert club.leader_id == student.id
    session.refresh(student)
    assert has_role(student, Role.club_leader)
    # the new leader has no membership row, the old one became a member
    rows = {m.user_id: m.status for m in session.scalars(select(ClubMembership).where(ClubMembership.club_id == club.id))}
    assert student.id not in rows
    assert rows[leader.id] == MembershipStatus.approved
    # the old leader still leads Debate Society, so keeps the role
    session.refresh(leader)
    assert has_role(leader, Role.club_leader)
    assert session.scalar(select(Notification).where(
        Notification.user_id == student.id, Notification.message.contains("now the leader of")))


def test_wrong_name_changes_nothing(client, session, demo):
    club = robotics(session)
    log_in(client, demo["leader"])
    r = client.post(f"/clubs/{club.id}/transfer", data={"member_id": demo["student"].id, "confirm": "robotics"})
    assert r.status_code == 422
    assert "type the club name exactly" in html.unescape(r.text)
    assert robotics(session).leader_id == demo["leader"].id


def test_only_members_can_become_leader(client, session, demo):
    club = robotics(session)
    log_in(client, demo["leader"])
    # student2 only asked to join, the request is still pending
    r = client.post(f"/clubs/{club.id}/transfer", data={"member_id": demo["student2"].id, "confirm": club.name})
    assert r.status_code == 404
    assert robotics(session).leader_id == demo["leader"].id


def test_a_member_cant_take_the_club(client, session, demo):
    club = robotics(session)
    log_in(client, demo["student"])
    r = client.post(f"/clubs/{club.id}/transfer", data={"member_id": demo["student"].id, "confirm": club.name})
    assert r.status_code == 403


def test_role_goes_when_no_club_is_left(client, session, demo):
    leader, student = demo["leader"], demo["student"]
    log_in(client, leader)
    # the student is in Robotics already; approve them in Debate too, then hand over both clubs
    debate = session.scalar(select(Club).where(Club.name == "Debate Society"))
    membership = session.scalar(select(ClubMembership).where(
        ClubMembership.club_id == debate.id, ClubMembership.user_id == student.id))
    membership.status = MembershipStatus.approved
    session.commit()
    for club in (robotics(session), debate):
        client.post(f"/clubs/{club.id}/transfer", data={"member_id": student.id, "confirm": club.name})
    session.expire_all()
    assert not has_role(session.get(User, leader.id), Role.club_leader)


def test_delete_club_needs_the_name(client, session, demo):
    club = robotics(session)
    log_in(client, demo["leader"])
    assert client.post(f"/clubs/{club.id}/delete", data={"confirm": "nope"}).status_code == 422
    assert robotics(session) is not None
    assert client.post(f"/clubs/{club.id}/delete", data={"confirm": club.name}).status_code == 303
    assert robotics(session) is None


def test_manage_page_shows_the_danger_zone(client, session, demo):
    club = robotics(session)
    log_in(client, demo["leader"])
    page = client.get(f"/clubs/{club.id}/manage").text
    assert 'data-dialog-open="transfer-club"' in page
    assert 'data-dialog-open="delete-club"' in page
    assert "onsubmit=\"return confirm(" not in page
