from sqlalchemy import select

from app.models import Club
from tests.conftest import auth_headers, log_in


def club_id(session, name: str) -> int:
    return session.scalar(select(Club.id).where(Club.name == name))


def test_club_writes_need_login(client, session, demo):
    cid = club_id(session, "Debate Society")
    for method, url in [("post", "/api/clubs"), ("put", f"/api/clubs/{cid}"), ("delete", f"/api/clubs/{cid}"),
                        ("post", f"/api/clubs/{cid}/membership"), ("get", f"/api/clubs/{cid}/requests")]:
        assert client.request(method, url).status_code == 401, url


def test_propose_club(client, demo):
    h = auth_headers(demo["student"])
    body = {"name": "Chess Club", "description": "Blitz on Mondays", "category": "social"}
    r = client.post("/api/clubs", json=body, headers=h)
    assert r.status_code == 201 and r.json()["status"] == "pending"
    assert client.post("/api/clubs", json=body, headers=h).status_code == 409
    assert client.post("/api/clubs", json={**body, "name": " "}, headers=h).status_code == 422


def test_join_and_leader_decides(client, session, demo):
    cid = club_id(session, "Debate Society")
    r = client.post(f"/api/clubs/{cid}/membership", headers=auth_headers(demo["student2"]))
    assert r.status_code == 201 and r.json()["status"] == "pending"
    mid = r.json()["id"]

    # only the leader sees and decides requests
    assert client.get(f"/api/clubs/{cid}/requests", headers=auth_headers(demo["student"])).status_code == 403
    leader = auth_headers(demo["leader"])
    pending = client.get(f"/api/clubs/{cid}/requests", headers=leader).json()
    assert mid in [m["id"] for m in pending]
    r = client.post(f"/api/clubs/{cid}/requests/{mid}/approve", headers=leader)
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert client.post(f"/api/clubs/{cid}/requests/{mid}/reject", headers=leader).status_code == 409


def test_leader_edits_and_removes(client, session, demo):
    cid = club_id(session, "Robotics & Code Club")
    body = {"name": "Robotics Club", "description": "Robots and code", "category": "technology"}
    assert client.put(f"/api/clubs/{cid}", json=body, headers=auth_headers(demo["student"])).status_code == 403
    leader = auth_headers(demo["leader"])
    assert client.put(f"/api/clubs/{cid}", json=body, headers=leader).json()["name"] == "Robotics Club"

    # seed: student2 is a member of Robotics
    assert client.delete(f"/api/clubs/{cid}/members/{demo['student2'].id}", headers=leader).status_code == 204
    assert client.delete(f"/api/clubs/{cid}/members/{demo['leader'].id}", headers=leader).status_code == 409


def test_leave_club(client, session, demo):
    cid = club_id(session, "Robotics & Code Club")
    h = auth_headers(demo["student2"])
    assert client.delete(f"/api/clubs/{cid}/membership", headers=h).status_code == 204
    assert client.delete(f"/api/clubs/{cid}/membership", headers=h).status_code == 404
    assert client.delete(f"/api/clubs/{cid}/membership", headers=auth_headers(demo["leader"])).status_code == 409


def test_clubs_are_for_students(client, session, demo):
    staff, admin = demo["staff"], demo["admin"]
    client.delete(f"/api/admin/users/{staff.id}/roles/student", headers=auth_headers(admin))
    h = auth_headers(staff)
    body = {"name": "Chess Club", "description": "Blitz on Mondays", "category": "social"}
    assert client.post("/api/clubs", json=body, headers=h).status_code == 403
    cid = club_id(session, "Debate Society")
    assert client.post(f"/api/clubs/{cid}/membership", headers=h).status_code == 403

    # the pages hide the buttons and refuse the form
    log_in(client, staff)
    assert "/clubs/create" not in client.get("/clubs").text
    assert f"/clubs/{cid}/join" not in client.get(f"/clubs/{cid}").text
    assert client.get("/clubs/create").status_code == 403
