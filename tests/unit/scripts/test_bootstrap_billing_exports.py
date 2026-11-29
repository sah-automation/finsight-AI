"""Billing export fixtures for the live Settings reconciliation assertion."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

SCRIPTS_DIR = Path(__file__).parent.parent.parent.parent / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR / 'bootstrap'))

from bootstrap import s3
from bootstrap.companies import DEV_MOCK_COMPANY_ID


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], bytes] = {}

    def head_bucket(self, **_kwargs: Any) -> dict[str, Any]:
        return {}

    def put_object(self, **kwargs: Any) -> None:
        assert kwargs['ContentType'] == 'application/json'
        self.objects[(kwargs['Bucket'], kwargs['Key'])] = kwargs['Body']


async def test_ensure_billing_exports_writes_both_guard_months(monkeypatch: object) -> None:
    client = _FakeS3Client()
    config = SimpleNamespace(
        metering=SimpleNamespace(
            billing_export_bucket='test-billing-exports',
            billing_export_prefix='billing',
        )
    )
    company_id = DEV_MOCK_COMPANY_ID
    monkeypatch.setattr(  # type: ignore[attr-defined]
        s3, 'aws_client_settings', lambda: {'endpoint_url': 'http://localhost:4566'}
    )
    monkeypatch.setattr(s3, '_localstack_reachable', lambda _url: True)  # type: ignore[attr-defined]
    monkeypatch.setattr(s3, '_build_s3_client', lambda _config: client)  # type: ignore[attr-defined]
    monkeypatch.setattr(
        s3,
        '_billing_export_months',
        lambda: ['2026-10', '2026-11'],  # type: ignore[attr-defined]
    )

    await s3.ensure_billing_exports(config, company_id)

    assert set(client.objects) == {
        (
            'test-billing-exports',
            f'{company_id}/billing/2026-10.json',
        ),
        (
            'test-billing-exports',
            f'{company_id}/billing/2026-11.json',
        ),
    }
    for body in client.objects.values():
        assert float(json.loads(body)['provider_billed_usd']) > 0
