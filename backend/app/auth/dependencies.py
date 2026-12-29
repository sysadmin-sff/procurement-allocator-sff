import os
import secrets
from collections.abc import Callable

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.auth.cookies import read_csrf_header, read_session_id
from app.auth.service import get_valid_session, touch_session
from app.core.database import get_db
from app.models import User

_MUTATING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _csrf_token_matches(header_token: str | None, session_token: str) -> bool:
    """Fail-closed by construction: any exception while preparing or comparing
    the two values (encoding failure, unexpected type, etc.) is treated as a
    mismatch, never re-raised. The only way this returns True is a genuine
    constant-time byte-for-byte match."""
    if header_token is None:
        return False
    try:
        header_bytes = header_token.encode("utf-8", errors="strict")
        session_bytes = session_token.encode("utf-8", errors="strict")
    except Exception:
        return False
    try:
        return secrets.compare_digest(header_bytes, session_bytes)
    except Exception:
        return False


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    session_id = read_session_id(request)
    if session_id is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    session = get_valid_session(db, session_id)
    if session is None:
        raise HTTPException(status_code=401, detail="Not authenticated")

    if request.method in _MUTATING_METHODS:
        if not _csrf_token_matches(read_csrf_header(request), session.csrf_token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")

    touch_session(db, session)
    return session.user


def require_role(role: str) -> Callable[[User], User]:
    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.effective_role not in (role, "superadmin"):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return _dependency


MODULE_ROLES = {
    "procurement": {"admin", "employee"},
    "users": {"admin"},
    "measurements": {"admin", "accountant"},
    "installation": {"admin", "accountant"},
    "gantt": {"admin", "project_manager", "employee", "gantt_viewer"},
    # ADR-0107: admin gets the panel; observer and AI analysis stay owner-only in pm/router.py.
    "pm": {"admin"},
}


def can_access(user: User, module: str) -> bool:
    if not user.is_active:
        return False
    if user.effective_role == "superadmin":
        return True
    if module == "installation" and user.effective_role == "admin":
        return True
    if module in {"installation", "gantt"} and os.getenv(module.upper() + "_PUBLISHED") != "1":
        return False
    return user.effective_role in MODULE_ROLES[module]


PAYMENT_MANAGERS = {
    "permit@screen-factory-florida.com": 10219178,  # Jackie Kori
    "install@screen-factory-florida.com": 10640566,  # Robert Brown
}


def payment_pm_id(user: User) -> int | None:
    if user.effective_role == "project_manager" and can_access(user, "gantt"):
        return PAYMENT_MANAGERS.get(user.email.casefold())
    return None


def require_module(module: str) -> Callable[[User], User]:
    def check(user: User = Depends(get_current_user)) -> User:
        if not can_access(user, module):
            raise HTTPException(status_code=403, detail="Insufficient permissions")
        return user

    return check


require_procurement = require_module("procurement")
