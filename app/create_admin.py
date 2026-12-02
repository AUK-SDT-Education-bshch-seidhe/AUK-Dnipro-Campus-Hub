"""Make an existing account an admin: python -m app.create_admin you@auk.edu.ua

The first admin can't be made in the app (only an admin can grant roles),
so it is made here by someone with access to the server.
"""
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import Role, User, UserRole
from app.permissions import has_role


def make_admin(session: Session, email: str) -> str:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None:
        return f"No account with the email {email}. Register in the app first."
    if has_role(user, Role.admin):
        return f"{user.email} is already an admin."
    user.roles.append(UserRole(role=Role.admin))
    session.commit()
    return f"{user.email} is now an admin."


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python -m app.create_admin <email>")
    with SessionLocal() as session:
        print(make_admin(session, sys.argv[1]))
