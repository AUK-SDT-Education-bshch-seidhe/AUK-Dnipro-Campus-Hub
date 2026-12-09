import pytest

from app import create_admin
from app.create_admin import ask_for_new_account, create_admin_account, find_user, make_admin
from app.models import Role
from app.permissions import has_role
from app.security import verify_password


def test_make_admin(session, make_user):
    user = make_user("first")
    assert make_admin(session, user.email.upper()).startswith(f"{user.email} is now an admin. Its other roles were removed.")
    session.refresh(user)
    assert has_role(user, Role.admin)
    assert make_admin(session, user.email) == f"{user.email} is already an admin."


def test_make_admin_unknown_email(session):
    assert "Register in the app first" in make_admin(session, "nobody@auk.edu.ua")


def test_create_admin_account_with_any_domain(session):
    message = create_admin_account(session, "owner@gmail.com", "Hub Owner", "long-enough-1")
    assert message == "Created admin account owner@gmail.com. It is the owner too (the first admin)."
    user = find_user(session, "owner@gmail.com")
    assert user.full_name == "Hub Owner"
    assert verify_password("long-enough-1", user.password_hash)
    # admin only: the admin account is not a student
    assert {r.role for r in user.roles} == {Role.admin, Role.owner}
    # made from the command line, so no email link is needed
    assert user.email_verified_at is not None


def fake_prompts(monkeypatch, name: str, *passwords: str):
    monkeypatch.setattr("builtins.input", lambda prompt: name)
    answers = iter(passwords)
    monkeypatch.setattr(create_admin, "getpass", lambda prompt: next(answers))


def test_ask_for_new_account(monkeypatch):
    fake_prompts(monkeypatch, "  Hub Owner ", "long-enough-1", "long-enough-1")
    assert ask_for_new_account("owner@gmail.com") == ("Hub Owner", "long-enough-1")


@pytest.mark.parametrize("name, passwords, error", [
    ("", ("long-enough-1", "long-enough-1"), "name must be"),
    ("Hub Owner", ("long-enough-1", "other-password"), "don't match"),
    ("Hub Owner", ("short", "short"), "at least 8"),
])
def test_ask_for_new_account_refuses(monkeypatch, name, passwords, error):
    fake_prompts(monkeypatch, name, *passwords)
    with pytest.raises(SystemExit) as stop:
        ask_for_new_account("owner@gmail.com")
    assert error in str(stop.value)


def test_make_admin_refuses_a_leader(session, make_user):
    leader = make_user("leader", Role.club_leader)
    assert "no leader" in make_admin(session, leader.email)
    session.refresh(leader)
    assert not has_role(leader, Role.admin)


def test_first_admin_is_the_owner(session, make_user):
    first, second = make_user("first"), make_user("second")
    assert "owner too" in make_admin(session, first.email)
    assert "owner" not in make_admin(session, second.email)
    session.refresh(first)
    session.refresh(second)
    assert has_role(first, Role.owner) and not has_role(second, Role.owner)
    # a new admin account isn't the owner while there is one
    assert "owner" not in create_admin_account(session, "help@gmail.com", "Helper", "long-enough-1")
