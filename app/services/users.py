from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import Conflict
from app.models import Role, User, UserRole
from app.schemas.auth import RegisterIn
from app.schemas.users import UserUpdate
from app.security import hash_password, verify_password


def give_leader_role(user: User, granted_by: int) -> None:
    # a club leader is a student, so a staff member who dropped the student role gets it back
    for role in (Role.club_leader, Role.student):
        if not any(r.role == role for r in user.roles):
            user.roles.append(UserRole(role=role, granted_by=granted_by))


class EmailTakenError(Conflict):
    detail = "Email already registered"


def create_user(session: Session, data: RegisterIn) -> User:
    user = User(
        email=data.email,
        password_hash=hash_password(data.password),
        full_name=data.full_name,
    )
    user.roles.append(UserRole(role=Role.student))
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        # rely on uq_users_email, a SELECT check first would race with parallel requests
        session.rollback()
        raise EmailTakenError
    return user


def authenticate(session: Session, email: str, password: str) -> User | None:
    user = session.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or not verify_password(password, user.password_hash):
        return None
    return user


def update_profile(session: Session, user: User, data: UserUpdate) -> User:
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    session.commit()
    session.refresh(user)
    return user
