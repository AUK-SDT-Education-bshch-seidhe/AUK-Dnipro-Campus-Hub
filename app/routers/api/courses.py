from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.models import User
from app.schemas.courses import CourseOut
from app.services import courses as service

router = APIRouter(prefix="/api", tags=["schedule"], dependencies=[Depends(get_current_user)])


@router.get("/courses", response_model=list[CourseOut])
def list_courses(session: Session = Depends(get_session)):
    return service.list_courses(session)


@router.get("/courses/{course_id}", response_model=CourseOut)
def get_course(course_id: int, session: Session = Depends(get_session)):
    return service.get_course(session, course_id)


@router.get("/timetable/me", response_model=list[CourseOut])
def my_timetable(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return service.my_timetable(session, user)
