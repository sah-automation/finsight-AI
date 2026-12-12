"""The audit reader resolves actor names written as provider subjects.

User-management audit rows store the caller's Cognito subject in ``actor_id``
while self-service rows store the ``users`` row id. Reading only the name
captured at write time therefore renders "User <subject>" for every invite,
role change and deactivation. The reader has to fall back to the linked row,
matching either identifier, without a data migration.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from finsight.adapters.audit.postgres_audit_log_read import PostgresAuditLogRead

COMPANY = UUID('7e1a0000-0000-4000-8000-000000000001')
SUBJECT = UUID('d4984478-f071-705f-6b76-b33f022b0de4')
ROW_ID = UUID('499ce367-6530-4e2a-a7a3-1072ebad2485')


class _Row:
    def __init__(self, values: dict[str, Any]) -> None:
        self._mapping = values


class _Result:
    def __init__(self, rows: list[_Row]) -> None:
        self._rows = rows

    def fetchall(self) -> list[_Row]:
        return list(self._rows)

    def fetchone(self) -> _Row | None:
        return self._rows[0] if self._rows else None


class _Session:
    """Returns audit rows first, then the linked users for name resolution."""

    def __init__(self, audit_rows: list[_Row], user_rows: list[_Row]) -> None:
        self._audit_rows = audit_rows
        self._user_rows = user_rows
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def execute(self, statement: object, params: dict[str, Any] | None = None) -> _Result:
        sql = str(statement)
        self.calls.append((sql, dict(params or {})))
        if 'FROM users' in sql:
            return _Result(self._user_rows)
        return _Result(self._audit_rows)

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


def _audit_row(
    *,
    actor_id: UUID = SUBJECT,
    actor_display_name: str | None = None,
) -> _Row:
    detail: dict[str, Any] = {'role': 'audit_compliance'}
    if actor_display_name is not None:
        detail['actor_display_name'] = actor_display_name
    return _Row(
        {
            'id': uuid4(),
            'company_id': COMPANY,
            'actor_id': actor_id,
            'action': 'user.invited',
            'resource_type': 'user',
            'resource_id': str(uuid4()),
            'detail': detail,
            'created_at': datetime(2026, 12, 11, 20, 10, 21, tzinfo=UTC),
            'actor_display_name': actor_display_name,
            'resource_display_text': None,
            'detail_display_text': 'Invited as Audit & Compliance',
        }
    )


async def test_actor_name_comes_from_the_row_linked_by_provider_subject() -> None:
    session = _Session(
        [_audit_row()],
        [_Row({'id': ROW_ID, 'identity_id': str(SUBJECT), 'name': 'Sonu Gupta'})],
    )

    page = await PostgresAuditLogRead(session=session).list_entries(COMPANY)

    assert [entry.actor_display_name for entry in page.items] == ['Sonu Gupta']


async def test_actor_name_comes_from_the_row_matched_by_row_id() -> None:
    session = _Session(
        [_audit_row(actor_id=ROW_ID)],
        [_Row({'id': ROW_ID, 'identity_id': None, 'name': 'Kunal Kumar'})],
    )

    page = await PostgresAuditLogRead(session=session).list_entries(COMPANY)

    assert page.items[0].actor_display_name == 'Kunal Kumar'


async def test_name_captured_at_write_time_still_wins() -> None:
    session = _Session(
        [_audit_row(actor_display_name='Sonu G.')],
        [_Row({'id': ROW_ID, 'identity_id': str(SUBJECT), 'name': 'Sonu Gupta'})],
    )

    page = await PostgresAuditLogRead(session=session).list_entries(COMPANY)

    assert page.items[0].actor_display_name == 'Sonu G.'
    assert not [sql for sql, _ in session.calls if 'FROM users' in sql]


async def test_unlinked_actor_keeps_the_identifier_only_fallback() -> None:
    session = _Session([_audit_row()], [])

    page = await PostgresAuditLogRead(session=session).list_entries(COMPANY)

    assert page.items[0].actor_display_name == f'User {SUBJECT}'


async def test_missing_name_leaves_the_fallback_instead_of_an_empty_label() -> None:
    session = _Session(
        [_audit_row()],
        [_Row({'id': ROW_ID, 'identity_id': str(SUBJECT), 'name': '  '})],
    )

    page = await PostgresAuditLogRead(session=session).list_entries(COMPANY)

    assert page.items[0].actor_display_name == f'User {SUBJECT}'


async def test_lookup_is_scoped_to_the_entry_company_and_both_identifiers() -> None:
    session = _Session(
        [_audit_row()],
        [_Row({'id': ROW_ID, 'identity_id': str(SUBJECT), 'name': 'Sonu Gupta'})],
    )

    await PostgresAuditLogRead(session=session).list_entries(COMPANY)

    _, lookup_params = next((sql, params) for sql, params in session.calls if 'FROM users' in sql)
    assert lookup_params['company_id'] == str(COMPANY)
    assert lookup_params['actor_ids'] == [str(SUBJECT)]
