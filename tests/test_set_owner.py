from app.models import Role
from app.permissions import has_role
from app.set_owner import set_owner


def test_set_owner_moves_the_role(session, make_user):
    owner, admin, student = make_user("owner", Role.owner), make_user("admin", Role.admin), make_user("student")
    assert "create_admin" in set_owner(session, student)
    assert set_owner(session, admin) == f"{admin.email} is the owner now."
    session.refresh(owner)
    session.refresh(admin)
    # the old owner stays an admin
    assert [r.role for r in owner.roles] == [Role.admin]
    assert has_role(admin, Role.owner)
    assert "already" in set_owner(session, admin)
