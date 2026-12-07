from fastapi import APIRouter, BackgroundTasks, Depends, status
from sqlalchemy.orm import Session

from app.database import get_session
from app.deps import get_current_user
from app.errors import Forbidden
from app.mailer import send_account_deleted
from app.models import User
from app.schemas.users import DeleteAccountIn, UserOut, UserUpdate
from app.security import verify_password
from app.services.account_deletion import delete_account
from app.services.users import update_profile

router = APIRouter(prefix="/api/users", tags=["users"])


@router.get("/me", response_model=UserOut)
def read_me(user: User = Depends(get_current_user)):
    return user


@router.patch("/me", response_model=UserOut)
def update_me(
    data: UserUpdate,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    return update_profile(session, user, data)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_me(
    body: DeleteAccountIn,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Delete your account: personal data is erased, posts stay as "Deleted user".
    403 if the password is wrong, 409 if you lead a club or are the only admin.
    The app shows its own confirmation before calling this."""
    if not verify_password(body.password, user.password_hash):
        raise Forbidden("Incorrect password")
    address = user.email
    delete_account(session, user)
    background.add_task(send_account_deleted, address)
