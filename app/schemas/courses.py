from datetime import time

from pydantic import BaseModel, ConfigDict, Field


class MeetingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    weekday: int
    start_time: time
    end_time: time


class CourseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    title: str
    description: str | None
    instructor: str
    room: str | None
    meetings: list[MeetingOut]


class MeetingIn(BaseModel):
    # 1 = Monday ... 7 = Sunday
    weekday: int = Field(ge=1, le=7)
    start_time: time
    end_time: time


class CourseIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    instructor: str = Field(min_length=1, max_length=120)
    room: str | None = Field(default=None, max_length=50)
    meetings: list[MeetingIn] = Field(default_factory=list)
