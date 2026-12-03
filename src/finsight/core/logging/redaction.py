"""Sensitive-field redaction for structured logs."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from finsight.core.logging.never_log import load_never_log_deny_fields

# The deny-list is shared with the web BFF (config/never_log.yaml); there is no
# second copy to drift. The loader fails loudly if the file is missing or
# malformed, so logging never silently runs without content redaction.
SENSITIVE_FIELD_NAMES: frozenset[str] = load_never_log_deny_fields()

REDACTED = '[REDACTED]'


def _redact_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return redact_sensitive_fields(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item) for item in value)
    return value


def redact_sensitive_fields(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Return a copy with sensitive field values replaced (recursively)."""
    result: dict[str, Any] = {}
    for key, value in fields.items():
        if key.lower() in SENSITIVE_FIELD_NAMES:
            result[key] = REDACTED
        else:
            result[key] = _redact_value(value)
    return result
