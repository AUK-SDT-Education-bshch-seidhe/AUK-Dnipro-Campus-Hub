from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import Role


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    program: str | None
    year_of_study: int | None
    roles: list[Role]

    @field_validator("roles", mode="before")
    @classmethod
    def role_names(cls, v: list) -> list:
        # user.roles holds UserRole rows, not Role values
        return [getattr(r, "role", r) for r in v]


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    program: str | None = Field(default=None, max_length=120)
    year_of_study: int | None = Field(default=None, ge=1, le=6)

    @field_validator("full_name")
    @classmethod
    def full_name_not_null(cls, v: str | None) -> str:
        if v is None:
            raise ValueError("Name cannot be empty")
        return v


class DeleteAccountIn(BaseModel):
    # the password again: a stolen token alone must not be enough to delete the account
    password: str
