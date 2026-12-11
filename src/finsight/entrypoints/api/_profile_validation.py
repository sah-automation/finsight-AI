"""Approved validation copy for the self-scoped Profile API."""

from __future__ import annotations

import re
from contextlib import contextmanager
from typing import TYPE_CHECKING

from fastapi import HTTPException

from finsight.core.errors import CognitoError, EmailDeliveryError, ValidationError
from finsight.core.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Iterator

_LOGGER = get_logger(__name__)

NAME_ERROR = 'Enter your name.'
COMPANY_NAME_ERROR = 'Enter a company name.'
EMAIL_ERROR = 'Enter a valid email address.'
CODE_ERROR = 'Enter the 6-digit code.'
PHOTO_ERROR = 'Use a PNG or JPG up to 2 MB.'
SERVICE_ERROR = 'Profile service is unavailable.'

MAX_NAME_LENGTH = 100
MAX_PHOTO_BYTES = 2_097_152
CONTENT_TYPES = ('image/png', 'image/jpeg')

_EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_CODE_PATTERN = re.compile(r'^\d{6}$')


@contextmanager
def _profile_errors() -> Iterator[None]:
    """Translate provider failures into plain, approved HTTP errors."""
    try:
        yield
    except ValidationError as exc:
        raise HTTPException(status_code=400, detail=exc.message or NAME_ERROR) from exc
    except (CognitoError, EmailDeliveryError) as exc:
        # The response carries approved copy, so record the failure type here:
        # otherwise a provider outage leaves no application-log trace at all.
        _LOGGER.warning('Profile provider call failed (%s).', type(exc).__name__)
        raise HTTPException(status_code=502, detail=SERVICE_ERROR) from exc


def _validate_name(name: str) -> str:
    text = name.strip()
    if not text or len(text) > MAX_NAME_LENGTH:
        raise HTTPException(status_code=400, detail=NAME_ERROR)
    return text


def _validate_company_name(name: str) -> str:
    text = name.strip()
    if not text or len(text) > MAX_NAME_LENGTH:
        raise HTTPException(status_code=400, detail=COMPANY_NAME_ERROR)
    return text


def _validate_email(email: str) -> str:
    text = email.strip()
    if not _EMAIL_PATTERN.fullmatch(text):
        raise HTTPException(status_code=400, detail=EMAIL_ERROR)
    return text


def _validate_code(code: str) -> str:
    text = code.strip()
    if not _CODE_PATTERN.fullmatch(text):
        raise HTTPException(status_code=400, detail=CODE_ERROR)
    return text


def _validate_photo(content_type: str, size_bytes: int) -> None:
    if content_type not in CONTENT_TYPES or not 0 < size_bytes <= MAX_PHOTO_BYTES:
        raise HTTPException(status_code=400, detail=PHOTO_ERROR)
