from fastapi import Depends, HTTPException

from app.auth.dependencies import require_module, require_role
from app.models import User

require_gantt_view = require_module("gantt")
require_gantt_admin = require_role("admin")


def can_edit_gantt(user: User) -> bool:
    return user.effective_role in {"project_manager", "admin", "superadmin"}


def require_gantt_edit(user: User = Depends(require_gantt_view)) -> User:
    if not can_edit_gantt(user):
        raise HTTPException(403, "Insufficient permissions")
    return user
