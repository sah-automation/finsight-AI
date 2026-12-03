"""Audit fixtures the live Settings guard reads from the seeded backend."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).parent.parent.parent.parent / 'scripts'
sys.path.insert(0, str(SCRIPTS_DIR))
sys.path.insert(0, str(SCRIPTS_DIR / 'bootstrap'))

from bootstrap import audit
from bootstrap.companies import DEV_MOCK_COMPANY_ID


class _FakeSession:
    def __init__(self) -> None:
        self.params: list[dict[str, Any]] = []
        self.commits = 0

    async def execute(self, _statement: Any, params: dict[str, Any] | None = None) -> None:
        if params is not None:
            self.params.append(params)

    async def commit(self) -> None:
        self.commits += 1


async def test_ensure_audit_fixtures_seeds_paginated_rows() -> None:
    session = _FakeSession()
    company_id = DEV_MOCK_COMPANY_ID

    await audit.ensure_audit_fixtures(session, company_id)

    assert session.commits == 1
    inserts = [params for params in session.params if 'detail' in params]
    assert len(inserts) == 10
    details = [json.loads(str(params['detail'])) for params in inserts]
    for index, detail in enumerate(details):
        assert detail['actor_display_name']
        assert detail['resource_display_text']
        assert detail['detail_display_text']
        assert f'fixture-{index}' in detail['detail_display_text']
    created_at = [params['created_at'] for params in inserts]
    assert len(set(created_at)) == 10
