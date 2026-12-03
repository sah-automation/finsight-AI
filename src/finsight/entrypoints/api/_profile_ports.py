"""Container boundary types for the self-scoped Profile API."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException


@dataclass(frozen=True)
class _ProfilePorts:
    """Ports required by the profile endpoints."""

    identity_directory: Any
    user_repository: Any
    object_storage: Any
    audit_log: Any
    companies: Any


def _get_port(container: Any, name: str, *, error: str) -> Any:
    """Read a required port or fail loudly with a plain HTTP error."""
    port = getattr(container, name, None)
    if port is None:
        raise HTTPException(status_code=500, detail=error)
    return port
