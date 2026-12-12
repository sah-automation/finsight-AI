"""Resolve audit actor names through the linked users row.

User-management events store the caller's provider subject in ``actor_id``
while self-service events store the ``users`` row id. A reader that only looks
up the row id therefore renders ``User <subject>`` for invites, role changes
and deactivations. This lookup keeps historical rows readable without a data
migration: it matches either identifier, scoped to the entry's company.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

_ACTOR_NAME_SQL = """
    SELECT id::text AS id, identity_id, name
    FROM users
    WHERE company_id = :company_id
      AND (id::text = ANY(:actor_ids) OR identity_id = ANY(:actor_ids))
"""


def _unresolved_actor_ids(records: list[dict[str, Any]]) -> list[str]:
    """Return actor ids that still have no name captured at write time."""
    return sorted(
        {
            str(record['actor_id'])
            for record in records
            if record.get('actor_id') and not record.get('actor_display_name')
        }
    )


async def _load_actor_names(
    execute: Callable[..., Awaitable[Any]],
    fetch_all: Callable[[Any], Awaitable[list[Any]]],
    company_id: Any,
    actor_ids: list[str],
) -> dict[str, str]:
    """Map both identifiers to a non-empty name; a failure yields no names."""
    try:
        result = await execute(
            _ACTOR_NAME_SQL,
            {'company_id': str(company_id), 'actor_ids': actor_ids},
            company_id=str(company_id),
        )
        rows = await fetch_all(result)
    except Exception:  # noqa: BLE001 - a display name must not fail the page
        return {}

    names: dict[str, str] = {}
    for row in rows:
        mapping = dict(row._mapping)
        name = str(mapping.get('name') or '').strip()
        if not name:
            continue
        if mapping.get('id'):
            names[str(mapping['id'])] = name
        if mapping.get('identity_id'):
            names.setdefault(str(mapping['identity_id']), name)
    return names


def _apply_actor_names(records: list[dict[str, Any]], names: dict[str, str]) -> None:
    """Fill only the missing names so a captured display name still wins."""
    for record in records:
        if not record.get('actor_id') or record.get('actor_display_name'):
            continue
        record['actor_display_name'] = names.get(str(record['actor_id']))


async def fill_actor_names(
    execute: Callable[..., Awaitable[Any]],
    fetch_all: Callable[[Any], Awaitable[list[Any]]],
    company_id: Any,
    records: list[dict[str, Any]],
) -> None:
    """Fill a missing actor name from the row linked to the stored actor id."""
    actor_ids = _unresolved_actor_ids(records)
    if not company_id or not actor_ids:
        return
    names = await _load_actor_names(execute, fetch_all, company_id, actor_ids)
    _apply_actor_names(records, names)


__all__ = ['fill_actor_names']
