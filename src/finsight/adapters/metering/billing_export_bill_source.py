"""Read provider bills from the existing company-scoped billing export."""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING, cast

from finsight.domain.ports.provider_bill_source import ProviderBillSource

if TYPE_CHECKING:
    from finsight.core.types import CompanyId
    from finsight.domain.ports.object_storage import ObjectStorage

_BILL_FIELD = 'provider_billed_usd'
_MISSING_OBJECT_CODES = frozenset(
    {'NoSuchKey', 'NoSuchBucket', 'ObjectNotFound', 'NotFound', '404'}
)


def _is_missing_bill_error(exc: Exception) -> bool:
    """Match the storage layer's missing-object shapes without hiding transient errors."""
    if isinstance(exc, FileNotFoundError):
        return True
    response = getattr(exc, 'response', None)
    if isinstance(response, dict):
        error = response.get('Error')
        if isinstance(error, dict) and str(error.get('Code')) in _MISSING_OBJECT_CODES:
            return True
    code = getattr(exc, 'code', None)
    if code is not None and not callable(code) and str(code) in _MISSING_OBJECT_CODES:
        return True
    text = str(exc).lower()
    return (
        '(404)' in text or 'does not exist' in text or 'nosuchkey' in text or 'no such key' in text
    )


class BillingExportBillSource(ProviderBillSource):
    """Read-only view of a provider bill already delivered to object storage."""

    def __init__(
        self,
        object_storage: ObjectStorage,
        *,
        bucket: str,
        prefix: str = 'billing',
    ) -> None:
        if not bucket or bucket.strip() != bucket:
            raise ValueError('billing export bucket must be a non-empty stripped value')
        clean_prefix = prefix.strip().strip('/')
        if not clean_prefix or '..' in clean_prefix or clean_prefix != prefix.strip():
            raise ValueError('billing export prefix must be a relative, non-empty path')
        self.object_storage = object_storage
        self.bucket = bucket
        self.prefix = clean_prefix

    async def get_billed_total_usd(
        self, company_id: object, year: int, month: int
    ) -> Decimal | None:
        """Return the billed total, or None when this month's bill has not landed."""
        key = f'{company_id}/{self.prefix}/{year:04d}-{month:02d}.json'
        try:
            payload = await self.object_storage.get_object(
                cast('CompanyId', company_id), key, bucket=self.bucket
            )
        except Exception as exc:
            if _is_missing_bill_error(exc):
                return None
            raise
        if not payload:
            return None
        try:
            document = json.loads(payload)
            raw_total = document[_BILL_FIELD]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f'invalid provider billing export at {key}') from exc
        if isinstance(raw_total, bool) or not isinstance(raw_total, (str, int, float)):
            raise ValueError(f'invalid provider billing export at {key}')  # noqa: TRY004
        try:
            return Decimal(str(raw_total))
        except InvalidOperation as exc:
            raise ValueError(f'invalid provider billing export at {key}') from exc
