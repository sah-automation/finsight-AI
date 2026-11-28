"""Contract tests for the AuditLogRead port."""

from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from finsight.core.types import CompanyId
from finsight.domain.ports.audit_log_read import AuditLogRead
from finsight.domain.value_objects.audit_log_entry import AuditLogEntry
from finsight.domain.value_objects.audit_log_page import AuditLogPage

pytestmark = pytest.mark.contract

COMPANY_A = CompanyId('7e1a0000-0000-4000-8000-000000000001')
COMPANY_B = CompanyId('7e1a0000-0000-4000-8000-000000000002')
COMPANY_A_UUID = UUID('7e1a0000-0000-4000-8000-000000000001')
COMPANY_B_UUID = UUID('7e1a0000-0000-4000-8000-000000000002')
ACTOR_1 = uuid4()
ACTOR_2 = uuid4()


def _encode_cursor(created_at: str, entry_id: UUID) -> str:
    """Encode cursor as base64 JSON of created_at and id."""
    payload = json.dumps(
        {'created_at': created_at, 'id': str(entry_id)},
        separators=(',', ':'),
    ).encode('utf-8')
    return base64.urlsafe_b64encode(payload).rstrip(b'=').decode('ascii')


def _apply_filters(
    entries: list[dict[str, Any]],
    *,
    action: list[str] | None,
    actor_id: UUID | None,
    resource_type: str | None,
    resource_id: str | None,
    from_ts: Any | None,
    to_ts: Any | None,
    query: str | None,
) -> list[dict[str, Any]]:
    filtered = entries
    if action:
        filtered = [e for e in filtered if e.get('action') in action]
    if actor_id:
        filtered = [e for e in filtered if str(e.get('actor_id') or '') == str(actor_id)]
    if resource_type:
        filtered = [e for e in filtered if e.get('resource_type') == resource_type]
    if resource_id:
        filtered = [e for e in filtered if str(e.get('resource_id') or '') == resource_id]
    if from_ts:
        filtered = [e for e in filtered if e.get('created_at') >= from_ts]
    if to_ts:
        filtered = [e for e in filtered if e.get('created_at') <= to_ts]
    if query:
        needle = query.casefold()
        filtered = [
            e
            for e in filtered
            if needle
            in ' '.join(
                str(e.get(field) or '')
                for field in (
                    'actor_display_name',
                    'resource_display_text',
                    'detail_display_text',
                )
            ).casefold()
        ]
    return filtered


class _InMemoryAuditLogRead(AuditLogRead):
    """In-memory fake implementation of AuditLogRead for contract tests."""

    def __init__(self) -> None:
        self._entries: list[dict[str, Any]] = []

    def _add_entry(self, entry: dict[str, Any]) -> None:
        """Add an entry for testing."""
        self._entries.append(entry)

    async def list_entries(
        self,
        company_id: UUID,
        *,
        action: list[str] | None = None,
        actor_id: UUID | None = None,
        resource_type: str | None = None,
        resource_id: str | None = None,
        from_ts: Any | None = None,
        to_ts: Any | None = None,
        query: str | None = None,
        limit: int = 50,
        cursor: str | None = None,
    ) -> AuditLogPage:
        # Validate limit
        if limit < 1 or limit > 100:
            raise ValueError('limit must be between 1 and 100.')

        # Filter by company
        entries = [e for e in self._entries if str(e.get('company_id')) == str(company_id)]

        # Apply filters
        entries = _apply_filters(
            entries,
            action=action,
            actor_id=actor_id,
            resource_type=resource_type,
            resource_id=resource_id,
            from_ts=from_ts,
            to_ts=to_ts,
            query=query,
        )

        # Sort by created_at DESC, id DESC
        entries.sort(
            key=lambda e: (e.get('created_at').isoformat(), str(e.get('id'))), reverse=True
        )

        # Cursor pagination
        if cursor:
            try:
                padding = '=' * (-len(cursor) % 4)
                payload = json.loads(base64.urlsafe_b64decode(cursor + padding).decode('utf-8'))
                cursor_created_at = payload['created_at']
                cursor_id = UUID(str(payload['id']))
                filtered = []
                for e in entries:
                    e_created = e.get('created_at').isoformat()
                    e_id = str(e.get('id'))
                    if e_created < cursor_created_at or (
                        e_created == cursor_created_at and e_id < str(cursor_id)
                    ):
                        filtered.append(e)
                entries = filtered
            except (TypeError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ValueError('Invalid cursor.') from exc

        # Take limit + 1 to detect next page
        page_entries = entries[: limit + 1]
        next_cursor = None
        if len(page_entries) > limit:
            page_entries = page_entries[:limit]
            last = page_entries[-1]
            next_cursor = _encode_cursor(
                last.get('created_at').isoformat(), UUID(str(last.get('id')))
            )

        return AuditLogPage(
            items=[AuditLogEntry.from_row(e) for e in page_entries],
            next_cursor=next_cursor,
        )

    async def list_actions(self, company_id: UUID) -> list[str]:
        """List distinct actions available to one company."""
        return sorted(
            {
                str(e.get('action'))
                for e in self._entries
                if str(e.get('company_id')) == str(company_id)
            }
        )


def _make_entry(
    *,
    company_id: CompanyId,
    actor_id: str | None = None,
    action: str = 'document.uploaded',
    resource_type: str = 'document',
    resource_id: str | None = None,
    detail: dict | None = None,
    created_at: datetime | None = None,
    actor_display_name: str | None = None,
    resource_display_text: str | None = None,
    detail_display_text: str | None = None,
) -> dict:
    entry_id = uuid4()
    return {
        'id': entry_id,
        'company_id': company_id,
        'actor_id': actor_id,
        'action': action,
        'resource_type': resource_type,
        'resource_id': resource_id,
        'detail': detail or {},
        'created_at': created_at or datetime.now(UTC),
        'actor_display_name': actor_display_name,
        'resource_display_text': resource_display_text,
        'detail_display_text': detail_display_text,
    }


@pytest.fixture
def repository() -> _InMemoryAuditLogRead:
    return _InMemoryAuditLogRead()


class TestAuditLogReadContract:
    async def test_list_entries_returns_entries_for_company_only(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        """Entries are scoped to the requested company."""
        e1 = _make_entry(company_id=COMPANY_A, action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_B, action='document.uploaded')
        repository._add_entry(e1)
        repository._add_entry(e2)

        page = await repository.list_entries(COMPANY_A, limit=10)

        assert len(page.items) == 1
        assert page.items[0].company_id == COMPANY_A_UUID
        assert page.next_cursor is None

    async def test_action_filter_works(self, repository: _InMemoryAuditLogRead) -> None:
        """Filter by action type (OR logic for multiple actions)."""
        e1 = _make_entry(company_id=COMPANY_A, action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_A, action='user.invited')
        e3 = _make_entry(company_id=COMPANY_A, action='document.deleted')
        repository._add_entry(e1)
        repository._add_entry(e2)
        repository._add_entry(e3)

        page = await repository.list_entries(
            COMPANY_A, action=['document.uploaded', 'document.deleted'], limit=10
        )

        assert len(page.items) == 2
        actions = {item.action for item in page.items}
        assert actions == {'document.uploaded', 'document.deleted'}

    async def test_actor_id_filter_works(self, repository: _InMemoryAuditLogRead) -> None:
        """Filter by actor ID."""
        e1 = _make_entry(company_id=COMPANY_A, actor_id=str(ACTOR_1), action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_A, actor_id=str(ACTOR_2), action='document.uploaded')
        repository._add_entry(e1)
        repository._add_entry(e2)

        page = await repository.list_entries(COMPANY_A, actor_id=ACTOR_1, limit=10)

        assert len(page.items) == 1
        assert page.items[0].actor_id == ACTOR_1

    async def test_resource_type_filter_works(self, repository: _InMemoryAuditLogRead) -> None:
        """Filter by resource type."""
        e1 = _make_entry(company_id=COMPANY_A, resource_type='document', action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_A, resource_type='user', action='user.invited')
        repository._add_entry(e1)
        repository._add_entry(e2)

        page = await repository.list_entries(COMPANY_A, resource_type='document', limit=10)

        assert len(page.items) == 1
        assert page.items[0].resource_type == 'document'

    async def test_date_range_filter_works(self, repository: _InMemoryAuditLogRead) -> None:
        """Filter by date range (from_ts, to_ts inclusive)."""
        early = datetime(2025, 1, 1, tzinfo=UTC)
        mid = datetime(2025, 6, 1, tzinfo=UTC)
        late = datetime(2025, 12, 1, tzinfo=UTC)
        e1 = _make_entry(company_id=COMPANY_A, action='a', created_at=early)
        e2 = _make_entry(company_id=COMPANY_A, action='b', created_at=mid)
        e3 = _make_entry(company_id=COMPANY_A, action='c', created_at=late)
        repository._add_entry(e1)
        repository._add_entry(e2)
        repository._add_entry(e3)

        # from_ts only
        page = await repository.list_entries(COMPANY_A, from_ts=mid, limit=10)
        assert len(page.items) == 2
        assert all(item.created_at >= mid for item in page.items)

        # to_ts only
        page = await repository.list_entries(COMPANY_A, to_ts=mid, limit=10)
        assert len(page.items) == 2
        assert all(item.created_at <= mid for item in page.items)

        # both
        page = await repository.list_entries(COMPANY_A, from_ts=mid, to_ts=late, limit=10)
        assert len(page.items) == 2
        assert all(mid <= item.created_at <= late for item in page.items)

    async def test_cursor_pagination_returns_next_page(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        """Cursor pagination returns correct next page."""
        # Create 5 entries with known ordering
        datetime(2025, 1, 1, tzinfo=UTC)
        for i in range(5):
            e = _make_entry(
                company_id=COMPANY_A,
                action=f'action_{i}',
                created_at=datetime(2025, 1, i + 1, tzinfo=UTC),
            )
            repository._add_entry(e)

        # First page (limit=2)
        page1 = await repository.list_entries(COMPANY_A, limit=2)
        assert len(page1.items) == 2
        assert page1.next_cursor is not None

        # Second page
        page2 = await repository.list_entries(COMPANY_A, limit=2, cursor=page1.next_cursor)
        assert len(page2.items) == 2
        assert page2.next_cursor is not None

        # Third page (last one)
        page3 = await repository.list_entries(COMPANY_A, limit=2, cursor=page2.next_cursor)
        assert len(page3.items) == 1
        assert page3.next_cursor is None

        # All items should be unique and in descending created_at order
        all_items = page1.items + page2.items + page3.items
        assert len(all_items) == 5
        assert all_items[0].created_at >= all_items[1].created_at >= all_items[2].created_at

    async def test_empty_result_returns_empty_list_null_cursor(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        """Empty result returns empty list and null cursor."""
        page = await repository.list_entries(COMPANY_A, limit=10)

        assert page.items == []
        assert page.next_cursor is None

    async def test_company_isolation_user_a_cannot_see_user_b_logs(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        """User A cannot see User B's company logs."""
        e1 = _make_entry(company_id=COMPANY_A, action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_B, action='document.uploaded')
        repository._add_entry(e1)
        repository._add_entry(e2)

        page_a = await repository.list_entries(COMPANY_A, limit=10)
        page_b = await repository.list_entries(COMPANY_B, limit=10)

        assert len(page_a.items) == 1
        assert page_a.items[0].company_id == COMPANY_A_UUID
        assert len(page_b.items) == 1
        assert page_b.items[0].company_id == COMPANY_B_UUID

    async def test_limit_validation(self, repository: _InMemoryAuditLogRead) -> None:
        """Limit must be between 1 and 100."""
        with pytest.raises(ValueError, match='limit must be between 1 and 100'):
            await repository.list_entries(COMPANY_A, limit=0)

        with pytest.raises(ValueError, match='limit must be between 1 and 100'):
            await repository.list_entries(COMPANY_A, limit=101)

    async def test_invalid_cursor_raises_error(self, repository: _InMemoryAuditLogRead) -> None:
        """Invalid cursor raises ValueError."""
        with pytest.raises(ValueError, match='Invalid cursor'):
            await repository.list_entries(COMPANY_A, cursor='not-a-valid-cursor')

    async def test_default_sort_is_created_at_desc(self, repository: _InMemoryAuditLogRead) -> None:
        """Default sort order is created_at DESC."""
        early = datetime(2025, 1, 1, tzinfo=UTC)
        late = datetime(2025, 12, 31, tzinfo=UTC)
        e1 = _make_entry(company_id=COMPANY_A, action='early', created_at=early)
        e2 = _make_entry(company_id=COMPANY_A, action='late', created_at=late)
        repository._add_entry(e1)
        repository._add_entry(e2)

        page = await repository.list_entries(COMPANY_A, limit=10)

        assert len(page.items) == 2
        assert page.items[0].action == 'late'  # Latest first
        assert page.items[1].action == 'early'

    async def test_multiple_filters_combined_with_and(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        """Multiple filters are combined with AND logic."""
        e1 = _make_entry(
            company_id=COMPANY_A,
            actor_id=str(ACTOR_1),
            action='document.uploaded',
            resource_type='document',
            created_at=datetime(2025, 6, 1, tzinfo=UTC),
        )
        e2 = _make_entry(
            company_id=COMPANY_A,
            actor_id=str(ACTOR_1),
            action='user.invited',
            resource_type='user',
            created_at=datetime(2025, 6, 1, tzinfo=UTC),
        )
        e3 = _make_entry(
            company_id=COMPANY_A,
            actor_id=str(ACTOR_2),
            action='document.uploaded',
            resource_type='document',
            created_at=datetime(2025, 6, 1, tzinfo=UTC),
        )
        repository._add_entry(e1)
        repository._add_entry(e2)
        repository._add_entry(e3)

        # action + actor_id + resource_type
        page = await repository.list_entries(
            COMPANY_A,
            action=['document.uploaded'],
            actor_id=ACTOR_1,
            resource_type='document',
            limit=10,
        )

        assert len(page.items) == 1
        assert page.items[0].action == 'document.uploaded'
        assert page.items[0].actor_id == ACTOR_1
        assert page.items[0].resource_type == 'document'

    async def test_display_fields_are_preserved_with_non_leaking_fallbacks(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        repository._add_entry(
            _make_entry(
                company_id=COMPANY_A,
                actor_id=str(ACTOR_1),
                resource_id='doc-1',
                actor_display_name='Priya Nair',
                resource_display_text='Q3 Report',
                detail_display_text='Uploaded version 2',
            )
        )
        repository._add_entry(
            _make_entry(company_id=COMPANY_A, actor_id=str(ACTOR_2), action='layout.updated')
        )

        page = await repository.list_entries(COMPANY_A, limit=10)
        by_action = {item.action: item for item in page.items}

        assert by_action['document.uploaded'].actor_display_name == 'Priya Nair'
        assert by_action['document.uploaded'].resource_display_text == 'Q3 Report'
        assert by_action['document.uploaded'].detail_display_text == 'Uploaded version 2'
        assert by_action['layout.updated'].actor_display_name == f'User {ACTOR_2}'
        assert by_action['layout.updated'].resource_display_text == 'document'
        assert by_action['layout.updated'].detail_display_text == 'No detail recorded.'

    async def test_query_filter_searches_display_fields(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        repository._add_entry(
            _make_entry(
                company_id=COMPANY_A,
                action='document.uploaded',
                actor_display_name='Priya Nair',
                resource_display_text='Q3 Report',
                detail_display_text='Uploaded version 2',
            )
        )
        repository._add_entry(
            _make_entry(
                company_id=COMPANY_A,
                action='user.invited',
                actor_display_name='Asha Kapoor',
                resource_display_text='carol@example.com',
                detail_display_text='Invited as Audit & Compliance',
            )
        )

        page = await repository.list_entries(COMPANY_A, query='q3 report', limit=10)

        assert [item.action for item in page.items] == ['document.uploaded']

    async def test_list_actions_is_distinct_and_company_scoped(
        self, repository: _InMemoryAuditLogRead
    ) -> None:
        repository._add_entry(_make_entry(company_id=COMPANY_A, action='user.invited'))
        repository._add_entry(_make_entry(company_id=COMPANY_A, action='user.invited'))
        repository._add_entry(_make_entry(company_id=COMPANY_A, action='document.uploaded'))
        repository._add_entry(_make_entry(company_id=COMPANY_B, action='secret.action'))

        assert await repository.list_actions(COMPANY_A) == [
            'document.uploaded',
            'user.invited',
        ]
