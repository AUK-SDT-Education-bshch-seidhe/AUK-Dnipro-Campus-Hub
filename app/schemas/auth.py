from pydantic import BaseModel, Field, field_validator

from app.config import settings


def check_password_length(v: str) -> str:
    # bcrypt only accepts up to 72 bytes
    if len(v.encode()) > 72:
        raise ValueError("Password is too long")
    return v


class RegisterIn(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=8)
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("email")
    @classmethod
    def check_email(cls, v: str) -> str:
        v = v.strip().lower()
        local_part, _, domain = v.partition("@")
        if not local_part or domain != settings.allowed_email_domain:
            raise ValueError(f"Use your @{settings.allowed_email_domain} email")
        return v

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return check_password_length(v)


class NewPasswordIn(BaseModel):
    # the same rules as at registration
    password: str = Field(min_length=8)

    @field_validator("password")
    @classmethod
    def check_password(cls, v: str) -> str:
        return check_password_length(v)


class ResetPasswordIn(NewPasswordIn):
    token: str


class EmailIn(BaseModel):
    email: str = Field(max_length=255)


class TokenIn(BaseModel):
    token: str


class MessageOut(BaseModel):
    detail: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
