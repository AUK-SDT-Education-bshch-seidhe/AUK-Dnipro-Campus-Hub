"""Take the admin role away: python -m app.remove_admin admin@example.com

In the app an admin gives up only their own admin role, so a rogue or lost admin
account is removed here by someone with access to the database.
The account itself stays; it is left with the student role, like in the app.
"""
import sys

from sqlalchemy.orm import Session

from app.create_admin import find_user
from app.database import SessionLocal
from app.models import AuditAction, NotificationKind, Role, User, UserRole
from app.permissions import has_role
from app.services.admin import count_admins
from app.services.audit import record
from app.services.notifications import notify


def remove_admin(session: Session, user: User) -> str:
    user_role = next((role for role in user.roles if role.role == Role.admin), None)
    if not user_role:
        return f"{user.email} is not an admin."
    if has_role(user, Role.owner):
        return f"{user.email} is the owner. Make another admin the owner first: python -m app.set_owner <email>"
    user.roles.remove(user_role)
    if not user.roles:
        user.roles.append(UserRole(role=Role.student))
    message = "Your admin role has been revoked."
    notify(session, user.id, NotificationKind.role_revoked, message, link="/profile")
    record(session, None, AuditAction.role_revoked, user=user, details=Role.admin)
    session.commit()
    return f"{user.email} is no longer an admin."


def confirm(email: str, last_admin: bool) -> bool:
    # typing the email again guards against a typo in the command
    if last_admin:
        print("This is the last admin: nobody will manage the app until you run app.create_admin.")
    return input(f"Type {email} again to remove the admin role: ").strip().lower() == email


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.remove_admin <email>")
    email = sys.argv[1].strip().lower()
    with SessionLocal() as session:
        user = find_user(session, email)
        if user is None:
            sys.exit(f"No account with the email {email}.")
        if has_role(user, Role.admin) and not confirm(email, count_admins(session) <= 1):
            sys.exit("Cancelled, nothing changed.")
        print(remove_admin(session, user))
