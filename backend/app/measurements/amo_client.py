"""Kept for existing imports: the client moved to `app.amo.client` (ADR-0065)."""

from app.amo.client import (  # noqa: F401
    AmoAuthError,
    AmoClient,
    AmoError,
    AmoHttpError,
    AmoRateLimitError,
    AmoTransportError,
    Params,
)
