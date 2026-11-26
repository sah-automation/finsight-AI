"""Postgres/Aurora user repository implementing the UserRepository port."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from finsight.adapters.base import BaseRepository
from finsight.core.types import CompanyId, Role, UserId
from finsight.domain.entities.user import MfaStatus, User, UserStatus
from finsight.domain.ports.user_repository import UserRepository as UserRepositoryPort

_TABLE = 'users'

_INSERT_USER = f"""
INSERT INTO {_TABLE} (id, company_id, email, role, mfa_status, status)
VALUES (:id, :company_id, :email, :role, :mfa_status, :status)
ON CONFLICT (company_id, email) DO UPDATE
    SET role = EXCLUDED.role, updated_at = now()
RETURNING id, company_id, email, role, mfa_status, status, last_active, created_at, updated_at
"""

_UPDATE_USER = f"""
UPDATE {_TABLE}
SET email = COALESCE(:email, email),
    role = COALESCE(:role, role),
    updated_at = now()
WHERE company_id = :company_id AND id = :id
RETURNING id, company_id, email, role, mfa_status, status, last_active, created_at, updated_at
"""

_RESET_MFA = f"""
UPDATE {_TABLE}
SET mfa_status = 'required_not_setup',
    updated_at = now()
WHERE company_id = :company_id AND id = :id
RETURNING id, company_id, email, role, mfa_status, status, last_active, created_at, updated_at
"""

_UPDATE_LAST_ACTIVE = f"""
UPDATE {_TABLE}
SET last_active = now(),
    updated_at = now()
WHERE company_id = :company_id AND id = :id
RETURNING id, company_id, email, role, mfa_status, status, last_active, created_at, updated_at
"""


def _row_to_user(row: Any) -> User | None:
    if row is None:
        return None
    mapping = getattr(row, '_mapping', None)
    if mapping is not None:
        user_id = mapping['id']
        company_id = mapping['company_id']
        email = mapping['email']
        role = mapping['role']
        mfa_status_raw = mapping.get('mfa_status', MfaStatus.NOT_SET_UP)
        status_raw = mapping.get('status', UserStatus.INVITED)
        last_active = mapping.get('last_active')
        created_at = mapping.get('created_at') if hasattr(mapping, 'get') else mapping['created_at']
        updated_at = mapping.get('updated_at') if hasattr(mapping, 'get') else mapping['updated_at']
    else:
        # Fallback for tuple-like rows
        # Indices: 0=id, 1=company_id, 2=email, 3=role, 4=mfa_status, 5=status,
        # 6=last_active, 7=created_at, 8=updated_at
        mfa_status_idx = 4
        status_idx = 5
        last_active_idx = 6
        created_at_idx = 7
        updated_at_idx = 8
        user_id = row[0]
        company_id = row[1]
        email = row[2]
        role = row[3]
        mfa_status_raw = row[mfa_status_idx] if len(row) > mfa_status_idx else MfaStatus.NOT_SET_UP
        status_raw = row[status_idx] if len(row) > status_idx else UserStatus.INVITED
        last_active = row[last_active_idx] if len(row) > last_active_idx else None
        created_at = row[created_at_idx] if len(row) > created_at_idx else None
        updated_at = row[updated_at_idx] if len(row) > updated_at_idx else None

    # Convert string values to enum types
    if isinstance(mfa_status_raw, MfaStatus):
        mfa_status = mfa_status_raw
    else:
        mfa_status = MfaStatus(str(mfa_status_raw)) if mfa_status_raw else MfaStatus.NOT_SET_UP

    if isinstance(status_raw, UserStatus):
        status = status_raw
    else:
        status = UserStatus(str(status_raw)) if status_raw else UserStatus.INVITED

    return User(
        id=UserId(str(user_id)),
        company_id=CompanyId(str(company_id)),
        email=str(email),
        role=Role(str(role)),
        mfa_status=mfa_status,
        status=status,
        last_active=last_active if isinstance(last_active, (datetime, type(None))) else None,
        created_at=created_at if isinstance(created_at, (datetime, type(None))) else None,
        updated_at=updated_at if isinstance(updated_at, (datetime, type(None))) else None,
    )


def _create_user_memory(
    store: dict[str, User],
    company_id: CompanyId,
    user_id: UserId,
    email: str,
    role: Role,
) -> User:
    now = datetime.now(UTC)
    for existing_id, existing_user in list(store.items()):
        if existing_user.email == email and existing_id != str(user_id):
            del store[existing_id]
    prior = store.get(str(user_id))
    user = User(
        id=user_id,
        company_id=company_id,
        email=email,
        role=role,
        mfa_status=MfaStatus.NOT_SET_UP,
        status=UserStatus.INVITED,
        created_at=prior.created_at if prior is not None else now,
        updated_at=now,
    )
    store[str(user_id)] = user
    return user


def _update_user_memory(
    store: dict[str, User],
    user_id: UserId,
    email: str | None,
    role: Role | None,
) -> User | None:
    existing = store.get(str(user_id))
    if existing is None:
        return None
    updated = User(
        id=existing.id,
        company_id=existing.company_id,
        email=email if email is not None else existing.email,
        role=role if role is not None else existing.role,
        mfa_status=existing.mfa_status,
        status=existing.status,
        last_active=existing.last_active,
        created_at=existing.created_at,
        updated_at=datetime.now(UTC),
    )
    store[str(user_id)] = updated
    return updated


def _reset_mfa_memory(
    store: dict[str, User],
    user_id: UserId,
) -> User | None:
    existing = store.get(str(user_id))
    if existing is None:
        return None
    updated = User(
        id=existing.id,
        company_id=existing.company_id,
        email=existing.email,
        role=existing.role,
        mfa_status=MfaStatus.REQUIRED_NOT_SETUP,
        status=existing.status,
        last_active=existing.last_active,
        created_at=existing.created_at,
        updated_at=datetime.now(UTC),
    )
    store[str(user_id)] = updated
    return updated


def _resend_invite_memory(
    store: dict[str, User],
    user_id: UserId,
) -> bool:
    existing = store.get(str(user_id))
    return not (existing is None or existing.status != UserStatus.INVITED)


class UserRepository(UserRepositoryPort, BaseRepository):
    """Concrete user repository with RLS context enforcement."""

    def __init__(self, session: Any | None = None, **kwargs: Any) -> None:
        super().__init__(session, **kwargs)
        self._memory: dict[str, dict[str, User]] = {}

    async def create_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
        email: str,
        role: Role,
    ) -> User:
        if self._session is None:
            store = self._memory.setdefault(str(company_id), {})
            return _create_user_memory(store, company_id, user_id, email, role)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _INSERT_USER,
            {
                'id': str(user_id),
                'company_id': str(company_id),
                'email': email,
                'role': str(role),
                'mfa_status': str(MfaStatus.NOT_SET_UP),
                'status': str(UserStatus.INVITED),
            },
        )
        user_row = _row_to_user(await self._fetchone(result))
        if user_row is None:
            return User(
                id=user_id,
                company_id=company_id,
                email=email,
                role=role,
                mfa_status=MfaStatus.NOT_SET_UP,
                status=UserStatus.INVITED,
            )
        return user_row

    async def get_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        if self._session is None:
            return self._memory.get(str(company_id), {}).get(str(user_id))
        await self._set_rls_context(company_id)
        query = (
            f'SELECT id, company_id, email, role, mfa_status, status, '
            f'last_active, created_at, updated_at '
            f'FROM {_TABLE} WHERE company_id = :company_id AND id = :id'
        )
        result = await self._execute(
            query,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        row = await self._fetchone(result)
        return _row_to_user(row)

    async def get_user_by_email(
        self,
        company_id: CompanyId,
        email: str,
    ) -> User | None:
        if self._session is None:
            for user in self._memory.get(str(company_id), {}).values():
                if user.email == email:
                    return user
            return None
        await self._set_rls_context(company_id)
        query = (
            f'SELECT id, company_id, email, role, mfa_status, status, '
            f'last_active, created_at, updated_at '
            f'FROM {_TABLE} WHERE company_id = :company_id AND email = :email'
        )
        result = await self._execute(
            query,
            {'company_id': str(company_id), 'email': email},
        )
        row = await self._fetchone(result)
        return _row_to_user(row)

    async def list_users(
        self,
        company_id: CompanyId,
    ) -> list[User]:
        if self._session is None:
            return list(self._memory.get(str(company_id), {}).values())
        await self._set_rls_context(company_id)
        query = (
            f'SELECT id, company_id, email, role, mfa_status, status, '
            f'last_active, created_at, updated_at '
            f'FROM {_TABLE} WHERE company_id = :company_id ORDER BY created_at DESC'
        )
        result = await self._execute(
            query,
            {'company_id': str(company_id)},
        )
        rows = (
            result.fetchall()
            if hasattr(result, 'fetchall')
            else list(result)
            if result is not None
            else []
        )
        users: list[User] = []
        for row in rows:
            user = _row_to_user(row)
            if user is not None:
                users.append(user)
        return users

    async def update_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
        email: str | None = None,
        role: Role | None = None,
    ) -> User | None:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return _update_user_memory(store, user_id, email, role)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _UPDATE_USER,
            {
                'company_id': str(company_id),
                'id': str(user_id),
                'email': email,
                'role': (str(role) if role is not None else None),
            },
        )
        return _row_to_user(await self._fetchone(result))

    async def delete_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            existed = str(user_id) in store
            store.pop(str(user_id), None)
            return existed
        await self._set_rls_context(company_id)
        result = await self._execute(
            f'DELETE FROM {_TABLE} WHERE company_id = :company_id AND id = :id',
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        rowcount = getattr(result, 'rowcount', None)
        if rowcount is None:
            return True
        return bool(rowcount)

    async def reset_mfa(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return _reset_mfa_memory(store, user_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _RESET_MFA,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        return _row_to_user(await self._fetchone(result))

    async def resend_invite(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return _resend_invite_memory(store, user_id)
        await self._set_rls_context(company_id)
        # First check if user exists and is in invited status
        query = f'SELECT status FROM {_TABLE} WHERE company_id = :company_id AND id = :id'
        result = await self._execute(
            query,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        row = await self._fetchone(result)
        if row is None:
            return False
        mapping = getattr(row, '_mapping', None)
        status_raw = mapping['status'] if mapping is not None else row[0]
        if isinstance(status_raw, UserStatus):
            status_enum = status_raw
        else:
            status_enum = UserStatus(str(status_raw))
        return status_enum == UserStatus.INVITED

    async def count_users_by_role(
        self,
        company_id: CompanyId,
        role: Role,
    ) -> int:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return sum(1 for u in store.values() if u.role == role)
        await self._set_rls_context(company_id)
        query = f'SELECT COUNT(*) FROM {_TABLE} WHERE company_id = :company_id AND role = :role'
        result = await self._execute(
            query,
            {'company_id': str(company_id), 'role': str(role)},
        )
        row = await self._fetchone(result)
        mapping = getattr(row, '_mapping', None)
        if mapping is not None:
            return (
                int(mapping['count']) if 'count' in mapping else int(next(iter(mapping.values())))
            )
        return int(row[0]) if row else 0

    async def count_all_users(
        self,
        company_id: CompanyId,
    ) -> int:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return len(store)
        await self._set_rls_context(company_id)
        query = f'SELECT COUNT(*) FROM {_TABLE} WHERE company_id = :company_id'
        result = await self._execute(
            query,
            {'company_id': str(company_id)},
        )
        row = await self._fetchone(result)
        mapping = getattr(row, '_mapping', None)
        if mapping is not None:
            return (
                int(mapping['count']) if 'count' in mapping else int(next(iter(mapping.values())))
            )
        return int(row[0]) if row else 0


PostgresUserRepository = UserRepository
UserRepositoryAdapter = PostgresUserRepository
PostgresUserRepo = PostgresUserRepository
RLSUserRepository = UserRepository
UserRepo = PostgresUserRepository

__all__ = [
    'PostgresUserRepo',
    'PostgresUserRepository',
    'RLSUserRepository',
    'UserRepo',
    'UserRepository',
    'UserRepositoryAdapter',
]
