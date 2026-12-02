from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user, require_role
from app.models import Role, User
from app.schemas.courses import CourseIn, CourseOut
from app.services import courses as service

router = APIRouter(prefix="/api", tags=["schedule"], dependencies=[Depends(get_current_user)])
staff_only = require_role(Role.staff, Role.admin)


@router.get("/courses", response_model=list[CourseOut])
def list_courses(session: Session = Depends(get_session)):
    return service.list_courses(session)


@router.post("/courses", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(data: CourseIn, _: User = Depends(staff_only), session: Session = Depends(get_session)):
    """Staff add a course with its weekly meetings (FR-17)."""
    return service.create_course(session, data)


@router.get("/courses/{course_id}", response_model=CourseOut)
def get_course(course_id: int, session: Session = Depends(get_session)):
    return service.get_course(session, course_id)


@router.put("/courses/{course_id}", response_model=CourseOut)
def update_course(course_id: int, data: CourseIn, _: User = Depends(staff_only),
                  session: Session = Depends(get_session)):
    return service.update_course(session, course_id, data)


@router.delete("/courses/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_course(course_id: int, _: User = Depends(staff_only), session: Session = Depends(get_session)):
    service.delete_course(session, course_id)


@router.get("/timetable/me", response_model=list[CourseOut])
def my_timetable(user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    return service.my_timetable(session, user)


@router.post("/timetable/me/{course_id}", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def add_to_timetable(course_id: int, user: User = Depends(get_current_user), session: Session = Depends(get_session)):
    """Add a course to my timetable; 409 if it overlaps a course already there (FR-18)."""
    return service.add_to_timetable(session, user, course_id)


@router.delete("/timetable/me/{course_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_timetable(course_id: int, user: User = Depends(get_current_user),
                          session: Session = Depends(get_session)):
    service.remove_from_timetable(session, user, course_id)
