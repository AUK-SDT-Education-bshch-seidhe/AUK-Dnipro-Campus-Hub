import datetime
from typing import Optional

from sqlalchemy import (CheckConstraint, DateTime, ForeignKeyConstraint, Identity, Integer, PrimaryKeyConstraint, SmallInteger, String, Text, Time, UniqueConstraint, text)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models import User

class Course(Base):
    __tablename__ = 'courses'
    __table_args__ = (
        PrimaryKeyConstraint('id', name='courses_pkey'),
        UniqueConstraint('code', name='courses_code_key')
    )

    id: Mapped[int] = mapped_column(Integer, Identity(start=1, increment=1, minvalue=1, maxvalue=2147483647, cycle=False, cache=1), primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(20), nullable=False, comment='e.g. SDT 208')
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    instructor: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text)
    room: Mapped[Optional[str]] = mapped_column(String(50))

    course_meetings: Mapped[list['CourseMeeting']] = relationship('CourseMeetings', back_populates='course')
    timetable_entries: Mapped[list['TimetableEntrie']] = relationship('TimetableEntries', back_populates='course')


class CourseMeeting(Base):
    __tablename__ = 'course_meetings'
    __table_args__ = (
        CheckConstraint('end_time > start_time', name='ck_meetings_time_order'),
        CheckConstraint('weekday >= 1 AND weekday <= 7', name='ck_meetings_weekday'),
        ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE', deferrable=True, name='course_meetings_course_id_fkey'),
        PrimaryKeyConstraint('course_id', 'weekday', name='course_meetings_pkey')
    )

    course_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    weekday: Mapped[int] = mapped_column(SmallInteger, primary_key=True, comment='1 = Monday ... 7 = Sunday')
    start_time: Mapped[datetime.time] = mapped_column(Time, nullable=False)
    end_time: Mapped[datetime.time] = mapped_column(Time, nullable=False)

    course: Mapped['Course'] = relationship('Course', back_populates='course_meetings')


class TimetableEntrie(Base):
    __tablename__ = 'timetable_entries'
    __table_args__ = (
        ForeignKeyConstraint(['course_id'], ['courses.id'], ondelete='CASCADE', deferrable=True, name='timetable_entries_course_id_fkey'),
        ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE', deferrable=True, name='timetable_entries_user_id_fkey'),
        PrimaryKeyConstraint('user_id', 'course_id', name='timetable_entries_pkey')
    )

    user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    course_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    added_at: Mapped[datetime.datetime] = mapped_column(DateTime(True), nullable=False, server_default=text('now()'))

    course: Mapped['Course'] = relationship('Course', back_populates='timetable_entries')
    user: Mapped['User'] = relationship('User', back_populates='timetable_entries')
