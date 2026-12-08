from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_login
from app.config import settings
from app.mailer import send_password_changed, send_reset_link, send_verification_link
from app.rate_limit import client_ip, forgot_password_limiter, login_limiter, register_limiter
from app.schemas.auth import EmailIn, MessageOut, RegisterIn, ResetPasswordIn, TokenIn, TokenOut
from app.schemas.users import UserOut
from app.security import create_access_token
from app.services.email_verification import confirm_email, verification_url
from app.services.password_reset import request_reset, reset_password
from app.errors import NotAuthenticated
from app.services.sessions import Login, end_all_sessions, end_session, refresh
from app.services.users import authenticate, create_user

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(data: RegisterIn, request: Request, background: BackgroundTasks,
             session: Session = Depends(get_session)):
    register_limiter.check(client_ip(request))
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
    login_limiter.check(form.username)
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


@router.post("/refresh", response_model=TokenOut)
def refresh_token(login: Login | None = Depends(get_login)):
    """A new token for the same login while the old one still works. The app calls this when
    the token is older than a day, so an active user isn't logged out. 401 if the token is no good."""
    if login is None:
        raise NotAuthenticated
    return TokenOut(access_token=refresh(login.token))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(login: Login | None = Depends(get_login), session: Session = Depends(get_session)):
    """End this login: the token and every refreshed copy of it stop working."""
    if login is None:
        raise NotAuthenticated
    end_session(session, login.token)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all(login: Login | None = Depends(get_login), session: Session = Depends(get_session)):
    """Log out on every device, this one too, e.g. after losing a phone."""
    if login is None:
        raise NotAuthenticated
    end_all_sessions(login.user)
    session.commit()


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT)
def verify_email(body: TokenIn, session: Session = Depends(get_session)):
    """Confirm the email with the token from the email link (for an app that opens the link itself). 422 if invalid."""
    confirm_email(session, body.token)


@router.post("/forgot-password", response_model=MessageOut, status_code=status.HTTP_202_ACCEPTED)
def forgot_password(body: EmailIn, background: BackgroundTasks, session: Session = Depends(get_session)):
    """Email a reset link. The answer is the same whether the account exists or not."""
    forgot_password_limiter.check(body.email)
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
