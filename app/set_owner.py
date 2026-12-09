"""Make an admin the owner: python -m app.set_owner admin@example.com

In the app only the owner passes the role on. When the owner can't (the account is lost,
the person left), someone with access to the database moves it here.
The old owner stays an admin; remove that with app.remove_admin if needed.
"""
import sys

from sqlalchemy.orm import Session

from app.create_admin import find_user
from app.database import SessionLocal
from app.models import AuditAction, NotificationKind, Role, User
from app.permissions import has_role
from app.services.admin import move_owner
from app.services.audit import record
from app.services.notifications import notify


def set_owner(session: Session, user: User) -> str:
    if has_role(user, Role.owner):
        return f"{user.email} is the owner already."
    # the owner manages admins, so it must be one; make it with app.create_admin first
    if not has_role(user, Role.admin):
        return f"{user.email} is not an admin. Run python -m app.create_admin {user.email} first."
    move_owner(session, user, None)
    notify(session, user.id, NotificationKind.role_granted,
           "You are the owner now: you give and take the admin role", "/profile")
    record(session, None, AuditAction.owner_changed, user=user)
    session.commit()
    return f"{user.email} is the owner now."


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.set_owner <email>")
    email = sys.argv[1].strip().lower()
    with SessionLocal() as session:
        user = find_user(session, email)
        if user is None:
            sys.exit(f"No account with the email {email}.")
        # typing the email again guards against a typo in the command
        if input(f"Type {email} again to make it the owner: ").strip().lower() != email:
            sys.exit("Cancelled, nothing changed.")
        print(set_owner(session, user))
