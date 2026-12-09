"""Make an admin: python -m app.create_admin you@example.com

An existing account gets the admin role and loses its other roles (an admin only moderates). For an email with no account the script asks
for a name and a password and creates an admin-only account: any email domain works here,
so the admin doesn't have to use a student address.

The first admin can't be made in the app (only an admin can grant roles),
so it is made here by someone with access to the database. The first admin is also the owner.
"""
import sys
from datetime import UTC, datetime
from getpass import getpass

from pydantic import ValidationError

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import AuditAction, Role, User, UserRole
from app.permissions import has_role, role_grant_blocker
from app.schemas.auth import NewPasswordIn
from app.security import hash_password
from app.services.admin import admin_grant_blocker, get_owner, make_admin_only, move_owner
from app.services.audit import record


def find_user(session: Session, email: str) -> User | None:
    return session.scalar(select(User).where(User.email == email.strip().lower()))


def make_admin(session: Session, email: str) -> str:
    user = find_user(session, email)
    if user is None:
        return f"No account with the email {email}. Register in the app first."
    if has_role(user, Role.admin):
        return f"{user.email} is already an admin."
    # the same rules as in the app: a leader or someone in clubs and events needs a separate account
    if blocker := role_grant_blocker(user, Role.admin) or admin_grant_blocker(session, user):
        return f"{user.email}: {blocker}"
    make_admin_only(user, None)
    # no actor: the log shows it was done from the server
    record(session, None, AuditAction.role_granted, user=user, details=Role.admin)
    message = f"{user.email} is now an admin. Its other roles were removed."
    if get_owner(session) is None:
        session.flush()
        move_owner(session, user, None)
        record(session, None, AuditAction.owner_changed, user=user)
        message += " It is the owner too (the first admin)."
    session.commit()
    return message


def create_admin_account(session: Session, email: str, full_name: str, password: str) -> str:
    roles = [UserRole(role=Role.admin)]
    # the first admin is the owner too: someone has to manage the admins
    first = get_owner(session) is None
    if first:
        roles.append(UserRole(role=Role.owner))
    user = User(
        email=email.strip().lower(),
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        roles=roles,
        # made by someone with database access, so no email link is needed
        email_verified_at=datetime.now(UTC),
    )
    session.add(user)
    session.flush()
    record(session, None, AuditAction.role_granted, user=user, details=Role.admin)
    if first:
        record(session, None, AuditAction.owner_changed, user=user)
    session.commit()
    return f"Created admin account {user.email}." + (" It is the owner too (the first admin)." if first else "")


def ask_for_new_account(email: str) -> tuple[str, str]:
    # getpass hides the password while typing and keeps it out of the shell history
    print(f"No account with the email {email} yet. Creating an admin account.")
    full_name = input("Full name: ").strip()
    if not full_name or len(full_name) > 120:
        sys.exit("The name must be 1 to 120 characters.")
    password = getpass("Password: ")
    if getpass("Password again: ") != password:
        sys.exit("The passwords don't match.")
    try:
        # the same password rules as at registration
        NewPasswordIn(password=password)
    except ValidationError as e:
        sys.exit(e.errors()[0]["msg"])
    return full_name, password


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.create_admin <email>")
    email = sys.argv[1].strip().lower()
    if "@" not in email:
        sys.exit(f"{email} doesn't look like an email.")
    with SessionLocal() as session:
        if find_user(session, email):
            print(make_admin(session, email))
        else:
            full_name, password = ask_for_new_account(email)
            print(create_admin_account(session, email, full_name, password))
