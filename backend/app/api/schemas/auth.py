import uuid

from pydantic import BaseModel


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str | None
    role: str
    modules: list[str]
    payment_pm_id: int | None = None

    model_config = {"from_attributes": True}
