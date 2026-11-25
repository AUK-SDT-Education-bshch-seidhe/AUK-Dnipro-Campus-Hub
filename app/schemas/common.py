from pydantic import BaseModel, ConfigDict


class PersonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str


class ClubRefOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
