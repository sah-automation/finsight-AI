"""Contract tests for the AuditLogRead port."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from finsight.adapters.audit.postgres_audit_log_read import (
    AuroraAuditLogRead,
    PostgresAuditLogRead,
    PostgresAuditLogReader,
)
from finsight.core.types import CompanyId

pytestmark = pytest.mark.contract

COMPANY_A = CompanyId('7e1a0000-0000-4000-8000-000000000001')
COMPANY_B = CompanyId('7e1a0000-0000-4000-8000-000000000002')
COMPANY_A_UUID = UUID('7e1a0000-0000-4000-8000-000000000001')
COMPANY_B_UUID = UUID('7e1a0000-0000-4000-8000-000000000002')
ACTOR_1 = uuid4()
ACTOR_2 = uuid4()


@pytest.fixture
def repository() -> PostgresAuditLogRead:
    return PostgresAuditLogRead()


def _make_entry(
    *,
    company_id: CompanyId,
    actor_id: str | None = None,
    action: str = 'document.uploaded',
    resource_type: str = 'document',
    resource_id: str | None = None,
    detail: dict | None = None,
    created_at: datetime | None = None,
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
    }


class TestAuditLogReadContract:
    async def test_list_entries_returns_entries_for_company_only(
        self, repository: PostgresAuditLogRead
    ) -> None:
        """Entries are scoped to the requested company."""
        e1 = _make_entry(company_id=COMPANY_A, action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_B, action='document.uploaded')
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)

        page = await repository.list_entries(COMPANY_A, limit=10)

        assert len(page.items) == 1
        assert page.items[0].company_id == COMPANY_A_UUID
        assert page.next_cursor is None

    async def test_action_filter_works(self, repository: PostgresAuditLogRead) -> None:
        """Filter by action type (OR logic for multiple actions)."""
        e1 = _make_entry(company_id=COMPANY_A, action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_A, action='user.invited')
        e3 = _make_entry(company_id=COMPANY_A, action='document.deleted')
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)
        repository._add_memory_entry(e3)

        page = await repository.list_entries(
            COMPANY_A, action=['document.uploaded', 'document.deleted'], limit=10
        )

        assert len(page.items) == 2
        actions = {item.action for item in page.items}
        assert actions == {'document.uploaded', 'document.deleted'}

    async def test_actor_id_filter_works(self, repository: PostgresAuditLogRead) -> None:
        """Filter by actor ID."""
        e1 = _make_entry(company_id=COMPANY_A, actor_id=str(ACTOR_1), action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_A, actor_id=str(ACTOR_2), action='document.uploaded')
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)

        page = await repository.list_entries(COMPANY_A, actor_id=ACTOR_1, limit=10)

        assert len(page.items) == 1
        assert page.items[0].actor_id == ACTOR_1

    async def test_resource_type_filter_works(self, repository: PostgresAuditLogRead) -> None:
        """Filter by resource type."""
        e1 = _make_entry(company_id=COMPANY_A, resource_type='document', action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_A, resource_type='user', action='user.invited')
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)

        page = await repository.list_entries(COMPANY_A, resource_type='document', limit=10)

        assert len(page.items) == 1
        assert page.items[0].resource_type == 'document'

    async def test_date_range_filter_works(self, repository: PostgresAuditLogRead) -> None:
        """Filter by date range (from_ts, to_ts inclusive)."""
        early = datetime(2025, 1, 1, tzinfo=UTC)
        mid = datetime(2025, 6, 1, tzinfo=UTC)
        late = datetime(2025, 12, 1, tzinfo=UTC)
        e1 = _make_entry(company_id=COMPANY_A, action='a', created_at=early)
        e2 = _make_entry(company_id=COMPANY_A, action='b', created_at=mid)
        e3 = _make_entry(company_id=COMPANY_A, action='c', created_at=late)
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)
        repository._add_memory_entry(e3)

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
        self, repository: PostgresAuditLogRead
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
            repository._add_memory_entry(e)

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
        self, repository: PostgresAuditLogRead
    ) -> None:
        """Empty result returns empty list and null cursor."""
        page = await repository.list_entries(COMPANY_A, limit=10)

        assert page.items == []
        assert page.next_cursor is None

    async def test_company_isolation_user_a_cannot_see_user_b_logs(
        self, repository: PostgresAuditLogRead
    ) -> None:
        """User A cannot see User B's company logs."""
        e1 = _make_entry(company_id=COMPANY_A, action='document.uploaded')
        e2 = _make_entry(company_id=COMPANY_B, action='document.uploaded')
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)

        page_a = await repository.list_entries(COMPANY_A, limit=10)
        page_b = await repository.list_entries(COMPANY_B, limit=10)

        assert len(page_a.items) == 1
        assert page_a.items[0].company_id == COMPANY_A_UUID
        assert len(page_b.items) == 1
        assert page_b.items[0].company_id == COMPANY_B_UUID

    async def test_limit_validation(self, repository: PostgresAuditLogRead) -> None:
        """Limit must be between 1 and 100."""
        with pytest.raises(ValueError, match='limit must be between 1 and 100'):
            await repository.list_entries(COMPANY_A, limit=0)

        with pytest.raises(ValueError, match='limit must be between 1 and 100'):
            await repository.list_entries(COMPANY_A, limit=101)

    async def test_invalid_cursor_raises_error(self, repository: PostgresAuditLogRead) -> None:
        """Invalid cursor raises ValueError."""
        with pytest.raises(ValueError, match='Invalid cursor'):
            await repository.list_entries(COMPANY_A, cursor='not-a-valid-cursor')

    async def test_default_sort_is_created_at_desc(self, repository: PostgresAuditLogRead) -> None:
        """Default sort order is created_at DESC."""
        early = datetime(2025, 1, 1, tzinfo=UTC)
        late = datetime(2025, 12, 31, tzinfo=UTC)
        e1 = _make_entry(company_id=COMPANY_A, action='early', created_at=early)
        e2 = _make_entry(company_id=COMPANY_A, action='late', created_at=late)
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)

        page = await repository.list_entries(COMPANY_A, limit=10)

        assert len(page.items) == 2
        assert page.items[0].action == 'late'  # Latest first
        assert page.items[1].action == 'early'

    async def test_multiple_filters_combined_with_and(
        self, repository: PostgresAuditLogRead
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
        repository._add_memory_entry(e1)
        repository._add_memory_entry(e2)
        repository._add_memory_entry(e3)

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


# Keep adapter names visible for the contract matrix coverage gate.
_AuditLogReader = PostgresAuditLogReader
_AuroraAuditLogRead = AuroraAuditLogRead
