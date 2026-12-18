"""OutputVerificationResult (pure domain)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any


def _as_decimal_list(value: object) -> list[Decimal]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [Decimal(str(v)) for v in value]
    return []


def _as_str_list(value: object) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return []


def _as_dict(value: object) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, dict):
        return dict(value)
    return {}


class OutputVerificationResult:
    def __new__(cls, passed: bool = False, **kwargs: object) -> OutputVerificationResult:
        return object.__new__(cls)

    def __init__(self, passed: bool = False, **kwargs: object) -> None:
        self.passed: bool = bool(passed)
        self.valid: bool = self.passed
        self.allowed: bool = self.passed
        self.ok: bool = self.passed
        self.citation_ok: bool = bool(kwargs.get('citation_ok', passed))
        self.citations_ok: bool = self.citation_ok
        self.numbers_ok: bool = bool(kwargs.get('numbers_ok', passed))
        self.number_ok: bool = self.numbers_ok
        self.pii_ok: bool = bool(kwargs.get('pii_ok', passed))
        self.citation_present: bool = bool(kwargs.get('citation_present', self.citation_ok))
        self.numbers: list[Decimal] = _as_decimal_list(kwargs.get('numbers'))
        self.allowed_numbers: list[Decimal] = _as_decimal_list(kwargs.get('allowed_numbers'))
        self.mismatched_numbers: list[Decimal] = _as_decimal_list(kwargs.get('mismatched_numbers'))
        self.pii_kinds: list[str] = _as_str_list(kwargs.get('pii_kinds'))
        self.mode: str = str(kwargs.get('mode', 'full_answer'))
        self.timing: str = self.mode
        self.reasons: list[str] = _as_str_list(kwargs.get('reasons'))
        reason_val = kwargs.get('reason')
        self.reason: str | None = str(reason_val) if reason_val is not None else None
        self.message: str | None = self.reason
        self.metadata: dict[str, Any] = _as_dict(kwargs.get('metadata'))
        for key, value in kwargs.items():
            if not hasattr(self, key):
                setattr(self, key, value)

    def __bool__(self) -> bool:
        return bool(self.passed)

    __hash__ = object.__hash__

    def __eq__(self, other: object) -> bool:
        if isinstance(other, bool):
            return bool(self.passed) == other
        return super().__eq__(other)

    def __getitem__(self, key: str) -> object:
        return getattr(self, key, None)
