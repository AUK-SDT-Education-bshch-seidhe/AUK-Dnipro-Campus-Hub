from sqlalchemy import select

from app.create_admin import create_admin_account, find_user
from app.models import Notification, NotificationKind, Role, UserRole
from app.permissions import has_role
from app.remove_admin import confirm, remove_admin


def test_remove_admin_gives_student_back(session, make_user):
    # someone else is the owner, so this admin can be removed
    make_user("owner", Role.owner)
    create_admin_account(session, "rogue@gmail.com", "Rogue Admin", "long-enough-1")
    user = find_user(session, "rogue@gmail.com")
    assert remove_admin(session, user) == "rogue@gmail.com is no longer an admin."
    session.refresh(user)
    assert [r.role for r in user.roles] == [Role.student]
    kinds = session.scalars(select(Notification.kind).where(Notification.user_id == user.id)).all()
    assert kinds == [NotificationKind.role_revoked]


def test_remove_admin_keeps_other_roles(session, make_user):
    # accounts made before admin became a separate account may still have other roles
    user = make_user("helper", Role.staff)
    user.roles.append(UserRole(role=Role.admin))
    session.commit()
    remove_admin(session, user)
    session.refresh(user)
    assert not has_role(user, Role.admin)
    assert has_role(user, Role.student) and has_role(user, Role.staff)


def test_remove_admin_not_an_admin(session, make_user):
    user = make_user("plain")
    assert remove_admin(session, user) == f"{user.email} is not an admin."
    session.refresh(user)
    assert [r.role for r in user.roles] == [Role.student]


def test_confirm_needs_the_same_email(monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: " Rogue@Gmail.com ")
    assert confirm("rogue@gmail.com", last_admin=False)
    monkeypatch.setattr("builtins.input", lambda prompt: "other@gmail.com")
    assert not confirm("rogue@gmail.com", last_admin=True)


def test_remove_admin_keeps_the_owner(session, make_user):
    owner = make_user("owner", Role.owner)
    assert "app.set_owner" in remove_admin(session, owner)
    session.refresh(owner)
    assert has_role(owner, Role.admin)
