"""SQL-path tests for the user repository reads.

The contract suite exercises the in-memory seam, which stores whole entities
and therefore cannot catch a production read that omits columns: the row
mapper silently falls back to empty defaults, so the Users pane rendered every
display name blank even though the row had one. These tests lock the columns
the API contract needs.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from finsight.adapters.repositories.user_repository import UserRepository
from finsight.core.types import CompanyId, UserId

COMPANY = CompanyId('7e1a0000-0000-4000-8000-000000000001')
USER = UserId('8e1a0000-0000-4000-8000-000000000001')

_DISPLAY_COLUMNS = ('name', 'identity_id', 'photo_key')


def _row() -> dict[str, Any]:
    return {
        'id': str(USER),
        'company_id': str(COMPANY),
        'email': 'alice@example.com',
        'role': 'company_admin',
        'mfa_status': 'enabled',
        'status': 'active',
        'last_active': None,
        'created_at': None,
        'updated_at': None,
        'identity_id': 'sub-1',
        'name': 'Alice Anderson',
        'photo_key': f'{COMPANY}/avatars/{USER}',
        'invitation_code': None,
        'invitation_expires_at': None,
    }


class _Row:
    """Minimal SQLAlchemy-Row stand-in for the repository's mapping reader."""

    def __init__(self, values: dict[str, Any]) -> None:
        self._mapping = values


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def fetchall(self) -> list[Any]:
        return self._rows

    def fetchone(self) -> Any:
        return self._rows[0] if self._rows else None


class _RecordingSession:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = [_Row(row) if isinstance(row, dict) else row for row in rows]
        self.statements: list[str] = []
        self.commits = 0
        self.rollbacks = 0

    def execute(self, statement: Any, params: dict[str, Any] | None = None) -> _Result:
        del params
        self.statements.append(str(statement))
        return _Result(self.rows)

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


def _user_selects(session: _RecordingSession) -> list[str]:
    """Return the statements that read user columns (not the RLS context)."""
    return [
        statement
        for statement in session.statements
        if 'FROM users' in statement and 'set_config' not in statement
    ]


@pytest.mark.parametrize(
    ('operation', 'args'),
    [
        ('list_users', (COMPANY,)),
        ('get_user', (COMPANY, USER)),
        ('get_user_by_email', (COMPANY, 'alice@example.com')),
    ],
)
def test_user_reads_select_the_display_columns(operation: str, args: tuple[Any, ...]) -> None:
    session = _RecordingSession([_row()])
    repository = UserRepository(session=session)

    asyncio.run(getattr(repository, operation)(*args))

    statements = _user_selects(session)
    assert statements, f'{operation} did not read the users table'
    select = statements[0]
    for column in _DISPLAY_COLUMNS:
        assert column in select, f'{operation} read omitted {column}: {select}'


def test_list_users_maps_the_selected_row_to_the_entity() -> None:
    session = _RecordingSession([_row()])
    repository = UserRepository(session=session)

    users = asyncio.run(repository.list_users(COMPANY))

    assert len(users) == 1
    user = users[0]
    assert user.name == 'Alice Anderson'
    assert user.identity_id == 'sub-1'
    assert user.photo_key == f'{COMPANY}/avatars/{USER}'
