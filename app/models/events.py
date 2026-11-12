from typing import Optional
import datetime
import enum

from sqlalchemy import Boolean, CheckConstraint, DateTime, Enum, ForeignKeyConstraint, Identity, Index, Integer, PrimaryKeyConstraint, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.users import User
from app.models.clubs import Club


class RegistrationStatus(str, enum.Enum):
    REGISTERED = 'registered'
    WAITLISTED = 'waitlisted'
    CANCELLED = 'cancelled'


class EventStatus(str, enum.Enum):
    PUBLISHED = 'published'
    CANCELLED = 'cancelled'

class Announcement(Base):
    __tablename__ = 'announcements'
    __table_args__ = (
        ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='RESTRICT', deferrable=True, name='announcements_author_id_fkey'),
        ForeignKeyConstraint(['club_id'], ['clubs.id'], ondelete='CASCADE', deferrable=True, name='announcements_club_id_fkey'),
        PrimaryKeyConstraint('id', name='announcements_pkey'),
        Index('ix_announcements_feed', 'club_id', 'is_pinned', 'published_at')
    )

    id: Mapped[int] = mapped_column(Integer, Identity(start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), primary_key=True, autoincrement=True)
    author_id: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    is_pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    published_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    club_id: Mapped[Optional[int]] = mapped_column(Integer, comment='NULL = campus-wide (staff only)')

    author: Mapped['User'] = relationship('User', back_populates='announcements')
    club: Mapped[Optional['Club']] = relationship('Club', back_populates='announcements')


class Event(Base):
    __tablename__ = 'events'
    __table_args__ = (
        CheckConstraint('capacity > 0', name='ck_events_capacity_positive'),
        CheckConstraint('ends_at > starts_at', name='ck_events_time_order'),
        CheckConstraint('registration_deadline <= starts_at', name='ck_events_deadline_before_start'),
        ForeignKeyConstraint(['club_id'], ['clubs.id'], ondelete='CASCADE', deferrable=True, name='events_club_id_fkey'),
        ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='RESTRICT', deferrable=True, name='events_created_by_fkey'),
        PrimaryKeyConstraint('id', name='events_pkey'),
        Index('events_club_id_starts_at_idx', 'club_id', 'starts_at'),
        Index('events_created_by_idx', 'created_by'),
        Index('events_starts_at_idx', 'starts_at')
    )

    id: Mapped[int] = mapped_column(Integer, Identity(start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), primary_key=True, autoincrement=True)
    created_by: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    starts_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    ends_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    registration_deadline: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False)
    status: Mapped[EventStatus] = mapped_column(Enum(EventStatus, values_callable=lambda cls: [member.value for member in cls], name='event_status'), nullable=False, server_default=text("'published'::event_status"))
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text('false'))
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))
    club_id: Mapped[Optional[int]] = mapped_column(Integer, comment='NULL = official campus event created by staff')

    club: Mapped[Optional['Club']] = relationship('Club', back_populates='events')
    users: Mapped['User'] = relationship('User', back_populates='events')
    event_registrations: Mapped[list['EventRegistration']] = relationship('EventRegistrations', back_populates='event')


class EventRegistration(Base):
    __tablename__ = 'event_registrations'
    __table_args__ = (
        ForeignKeyConstraint(['event_id'], ['events.id'], ondelete='CASCADE', deferrable=True, name='event_registrations_event_id_fkey'),
        ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE', deferrable=True, name='event_registrations_user_id_fkey'),
        PrimaryKeyConstraint('id', name='event_registrations_pkey'),
        Index('event_registrations_user_id_status_idx', 'user_id', 'status'),
        Index('ix_registration_waitlist', 'event_id', 'status', 'created_at'),
        Index('uq_registration_event_user', 'event_id', 'user_id', unique=True),
        {'comment': 'Waitlist position is computed (count of earlier waitlisted rows), '
                'not stored.'}
    )

    id: Mapped[int] = mapped_column(Integer, Identity(start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), primary_key=True, autoincrement=True)
    event_id: Mapped[int] = mapped_column(Integer, nullable=False)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[RegistrationStatus] = mapped_column(Enum(RegistrationStatus, values_callable=lambda cls: [member.value for member in cls], name='registration_status'), nullable=False)
    created_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'), comment='waitlist order = order of created_at')
    updated_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

    event: Mapped['Event'] = relationship('Event', back_populates='event_registrations')
    user: Mapped['User'] = relationship('User', back_populates='event_registrations')

