from app.create_admin import make_admin
from app.models import Role
from app.permissions import has_role


def test_make_admin(session, make_user):
    user = make_user("first")
    assert make_admin(session, user.email.upper()) == f"{user.email} is now an admin."
    session.refresh(user)
    assert has_role(user, Role.admin)
    assert make_admin(session, user.email) == f"{user.email} is already an admin."


def test_make_admin_unknown_email(session):
    assert "Register in the app first" in make_admin(session, "nobody@auk.edu.ua")
