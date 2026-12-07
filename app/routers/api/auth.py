from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.database import get_session
from app.mailer import send_verification_link
from app.schemas.auth import RegisterIn, TokenOut
from app.schemas.users import UserOut
from app.security import create_access_token
from app.services.email_verification import verification_url
from app.services.users import authenticate, create_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    # a taken email raises EmailTakenError -> 409 via the handler in app/errors.py
    user = create_user(session, data)
    background.add_task(send_verification_link, user.email, verification_url(user))
    return user


@router.post("/login", response_model=TokenOut)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    session: Session = Depends(get_session),
):
    user = authenticate(session, form.username, form.password)
    # don't reveal which emails are registered
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Incorrect email or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if user.email_verified_at is None:
        # same rule as the login page; the link is sent again from there
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Confirm your email first")
    return TokenOut(access_token=create_access_token(user.id))
