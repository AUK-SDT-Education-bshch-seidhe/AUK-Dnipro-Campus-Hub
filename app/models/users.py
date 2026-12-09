import enum
from datetime import datetime

from sqlalchemy import (CheckConstraint, DateTime, Enum, ForeignKey, Identity, Index,
                        SmallInteger, String, func, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Role(enum.StrEnum):
    student = "student"
    club_leader = "club_leader"
    staff = "staff"
    admin = "admin"
    # the main admin: the only one who gives and takes the admin role; always exactly one
    owner = "owner"


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("year_of_study >= 1 AND year_of_study <= 6", name="year_of_study"),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    program: Mapped[str | None] = mapped_column(String(120))
    year_of_study: Mapped[int | None] = mapped_column(SmallInteger)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # set when the owner deletes the account; the row stays as "Deleted user" so their posts keep an author
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # logins from before this moment stop working (set on password reset)
    tokens_valid_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    roles: Mapped[list["UserRole"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="[UserRole.user_id]"
    )


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (
        # one owner at most: a second owner row fails in the database, not only in the code
        Index("uq_user_roles_one_owner", "role", unique=True, postgresql_where=text("role = 'owner'")),
    )

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[Role] = mapped_column(Enum(Role, name="role"), primary_key=True)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    granted_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    user: Mapped["User"] = relationship(back_populates="roles", foreign_keys=[user_id])


class PasswordResetToken(Base):
    # one row per "forgot password" request; only the SHA-256 of the token is stored,
    # so a leaked database can't be used to reset anyone's password
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    user: Mapped["User"] = relationship()


class RevokedSession(Base):
    # a login session ended with "log out"; its tokens are refused until they would expire anyway
    __tablename__ = "revoked_sessions"

    session_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
