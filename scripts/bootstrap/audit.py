"""Audit fixtures for the live Settings e2e guard."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

_FIXTURE_MARKER = 'live-guard-fixture'
_FIXTURE_COUNT = 10


async def ensure_audit_fixtures(session: Any, company_id: Any) -> None:
    """Seed backend audit rows for the guard's pagination and display assertions."""
    await session.execute(
        text(
            'DELETE FROM audit_logs WHERE company_id = :company_id '
            "AND detail->>'detail_display_text' LIKE :marker"
        ),
        {'company_id': str(company_id), 'marker': f'%{_FIXTURE_MARKER}%'},
    )

    base = datetime.now(UTC).replace(microsecond=0)
    for index in range(_FIXTURE_COUNT):
        detail = {
            'actor_display_name': f'Bootstrap Auditor {index}',
            'resource_display_text': f'bootstrap-audit-{index}@example.com',
            'detail_display_text': f'{_FIXTURE_MARKER}-{index} profile change',
        }
        await session.execute(
            text(
                'INSERT INTO audit_logs '
                '(company_id, actor_id, action, resource_type, resource_id, detail, created_at) '
                'VALUES '
                '(:company_id, NULL, :action, :resource_type, :resource_id, '
                'CAST(:detail AS jsonb), :created_at)'
            ),
            {
                'company_id': str(company_id),
                'action': 'profile_update',
                'resource_type': 'user',
                'resource_id': f'bootstrap-audit-{index}',
                'detail': json.dumps(detail),
                'created_at': base - timedelta(seconds=index),
            },
        )
    await session.commit()
