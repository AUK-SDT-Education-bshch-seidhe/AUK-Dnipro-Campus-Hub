from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.database import get_session
from app.config import settings
from app.mailer import send_password_changed, send_reset_link, send_verification_link
from app.schemas.auth import EmailIn, MessageOut, RegisterIn, ResetPasswordIn, TokenIn, TokenOut
from app.schemas.users import UserOut
from app.security import create_access_token
from app.services.email_verification import confirm_email, verification_url
from app.services.password_reset import request_reset, reset_password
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
    background: BackgroundTasks,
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
        # same as the login page: the password is right, so send a fresh link
        background.add_task(send_verification_link, user.email, verification_url(user))
        # returned, not raised: a raised error would drop the background task with the email
        return JSONResponse({"detail": "Confirm your email first. We sent a new link."},
                            status_code=status.HTTP_403_FORBIDDEN)
    return TokenOut(access_token=create_access_token(user.id))


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def verify_email(body: TokenIn, session: Session = Depends(get_session)):
    """Confirm the email with the token from the email link (for an app that opens the link itself). 422 if invalid."""
    confirm_email(session, body.token)


@router.post("/forgot-password", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def forgot_password(body: EmailIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    """Email a reset link. The answer is the same whether the account exists or not."""
    token = request_reset(session, body.email)
    if token:
        background.add_task(send_reset_link, body.email.strip().lower(),
                            f"{settings.app_url}/reset-password?token={token}")
    return MessageOut(detail="If an account with this email exists, we sent a link to reset the password.")


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
def set_new_password(body: ResetPasswordIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    """Set a new password with the token from the email. 422 if the link expired or was used.
    No token comes back: the user logs in again with the new password."""
    user = reset_password(session, body.token, body.password)
    background.add_task(send_password_changed, user.email)
