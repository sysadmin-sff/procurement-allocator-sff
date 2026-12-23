import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

AssignableRole = Literal["admin", "employee", "accountant", "project_manager", "gantt_viewer"]


class UserCreate(BaseModel):
    email: str
    role: AssignableRole
    is_active: bool = True


class UserUpdate(BaseModel):
    role: AssignableRole | None = None
    is_active: bool | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str | None
    role: str = Field(validation_alias="effective_role")
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None

    model_config = {"from_attributes": True}
