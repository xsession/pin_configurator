"""Small request validation helpers for Flask-like request objects."""
from __future__ import annotations

from typing import Any, Protocol


class JsonRequest(Protocol):
    is_json: bool

    def get_json(self, *, silent: bool = False) -> Any: ...


class JsonBodyError(ValueError):
    """Raised when a request does not contain a usable JSON object."""


def require_json_object(request: JsonRequest) -> dict[str, Any]:
    """Return a JSON object or raise a stable, user-facing validation error."""
    if not request.is_json:
        raise JsonBodyError("Request body must use application/json.")
    body = request.get_json(silent=True)
    if body is None:
        raise JsonBodyError("Request body contains invalid or empty JSON.")
    if not isinstance(body, dict):
        raise JsonBodyError("Request JSON must be an object.")
    return body
