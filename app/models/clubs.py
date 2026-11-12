from typing import Optional
import datetime
import enum

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKeyConstraint, Identity, Index, Integer, PrimaryKeyConstraint, String, Text, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.users import User
from app.models.events import Announcement, Event

class ClubCategory(str, enum.Enum):
    ACADEMIC = 'academic'
    ARTS = 'arts'
    SPORTS = 'sports'
    TECHNOLOGY = 'technology'
    SOCIAL = 'social'
    VOLUNTEERING = 'volunteering'
    OTHER = 'other'


class ClubStatus(str, enum.Enum):
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'

class MembershipStatus(str, enum.Enum):
    PENDING = 'pending'
    APPROVED = 'approved'
    REJECTED = 'rejected'


class Club(Base):
    __tablename__ = 'clubs'
    __table_args__ = (
        CheckConstraint("status <> 'approved'::club_status OR leader_id IS NOT NULL", name='ck_clubs_approved_has_leader'),
        CheckConstraint("status <> 'rejected'::club_status OR rejection_reason IS NOT NULL", name='ck_clubs_rejection_has_reason'),
        ForeignKeyConstraint(['leader_id'], ['users.id'], ondelete='RESTRICT', deferrable=True, name='clubs_leader_id_fkey'),
        ForeignKeyConstraint(['requested_by'], ['users.id'], ondelete='RESTRICT', deferrable=True, name='clubs_requested_by_fkey'),
        ForeignKeyConstraint(['reviewed_by'], ['users.id'], ondelete='SET NULL', deferrable=True, name='clubs_reviewed_by_fkey'),
        PrimaryKeyConstraint('id', name='clubs_pkey'),
        UniqueConstraint('name', name='clubs_name_key'),
        Index('clubs_leader_id_idx', 'leader_id'),
        Index('clubs_status_category_idx', 'status', 'category')
    )

    id: Mapped[int] = mapped_column(Integer, Identity(start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[ClubCategory] = mapped_column(Enum(ClubCategory, values_callable=lambda cls: [member.value for member in cls], name='club_category'), nullable=False)
    status: Mapped[ClubStatus] = mapped_column(Enum(ClubStatus, values_callable=lambda cls: [member.value for member in cls], name='club_status'), nullable=False, server_default=text("'pending'::club_status"))
    requested_by: Mapped[int] = mapped_column(Integer, nullable=False, comment='student who proposed the club')
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text)
    leader_id: Mapped[Optional[int]] = mapped_column(Integer, comment='set to requested_by when approved (FR-07)')
    reviewed_by: Mapped[Optional[int]] = mapped_column(Integer, comment='admin who approved/rejected')
    reviewed_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))

    leader: Mapped[Optional['User']] = relationship('User', foreign_keys=[leader_id], back_populates='clubs_leader')
    users: Mapped['User'] = relationship('User', foreign_keys=[requested_by], back_populates='clubs_requested_by')
    users_: Mapped[Optional['User']] = relationship('User', foreign_keys=[reviewed_by], back_populates='clubs_reviewed_by')
    announcements: Mapped[list['Announcement']] = relationship('Announcement', back_populates='club')
    club_memberships: Mapped[list['ClubMembership']] = relationship('ClubMembership', back_populates='club')
    events: Mapped[list['Event']] = relationship('Event', back_populates='club')


class ClubMembership(Base):
    __tablename__ = 'club_memberships'
    __table_args__ = (
        ForeignKeyConstraint(['club_id'], ['clubs.id'], ondelete='CASCADE', deferrable=True, name='club_memberships_club_id_fkey'),
        ForeignKeyConstraint(['decided_by'], ['users.id'], ondelete='SET NULL', deferrable=True, name='club_memberships_decided_by_fkey'),
        ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE', deferrable=True, name='club_memberships_user_id_fkey'),
        PrimaryKeyConstraint('id', name='club_memberships_pkey'),
        Index('club_memberships_user_id_status_idx', 'user_id', 'status'),
        Index('uq_membership_club_user', 'club_id', 'user_id', unique=True),
        {'comment': 'Join requests and members in one table. Leaving or being removed '
                'deletes the row (FR-10).'}
    )

    id: Mapped[int] = mapped_column(Integer, Identity(start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), primary_key=True, autoincrement=True)
    club_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[MembershipStatus] = mapped_column(Enum(MembershipStatus, values_callable=lambda cls: [member.value for member in cls], name='membership_status'), nullable=False, server_default=text("'pending'::membership_status"))
    requested_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    decided_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(True))
    decided_by: Mapped[Optional[int]] = mapped_column(Integer, comment='club leader who approved/rejected')

    club: Mapped['Club'] = relationship('Club', back_populates='club_memberships')
    users: Mapped[Optional['User']] = relationship('User', foreign_keys=[decided_by], back_populates='club_memberships_decided_by')
    user: Mapped['User'] = relationship('User', foreign_keys=[user_id], back_populates='club_memberships_user')

