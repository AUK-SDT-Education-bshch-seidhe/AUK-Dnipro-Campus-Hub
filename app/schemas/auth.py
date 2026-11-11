from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.config import settings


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
        # bcrypt only accepts up to 72 bytes
        if len(v.encode()) > 72:
            raise ValueError("Password is too long")
        return v


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    program: str | None
    year_of_study: int | None
