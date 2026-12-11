"""Postgres/Aurora user repository implementing the UserRepository port."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

from finsight.adapters.base import BaseRepository
from finsight.core.types import CompanyId, Role, UserId
from finsight.domain.entities.user import MfaStatus, User, UserStatus
from finsight.domain.ports.user_repository import UserRepository as UserRepositoryPort

_TABLE = 'users'

_SELECT_COLUMNS = (
    'id, company_id, email, role, mfa_status, status, '
    'last_active, created_at, updated_at, identity_id, name, photo_key, '
    'invitation_code, invitation_expires_at'
)
_RETURNING = f'RETURNING {_SELECT_COLUMNS}'

_INSERT_USER = f"""
INSERT INTO {_TABLE} (id, company_id, email, role, mfa_status, status)
VALUES (:id, :company_id, :email, :role, :mfa_status, :status)
ON CONFLICT (company_id, email) DO UPDATE
    SET role = EXCLUDED.role, updated_at = now()
{_RETURNING}
"""

_UPDATE_USER = f"""
UPDATE {_TABLE}
SET email = COALESCE(:email, email),
    role = COALESCE(:role, role),
    status = COALESCE(:status, status),
    updated_at = now()
WHERE company_id = :company_id AND id = :id
{_RETURNING}
"""

_DEACTIVATE_USER = f"""
UPDATE {_TABLE}
SET status = 'inactive', updated_at = now()
WHERE company_id = :company_id AND id = :id AND status <> 'inactive'
{_RETURNING}
"""

_DELETE_USER = f"""
DELETE FROM {_TABLE}
WHERE company_id = :company_id AND id = :id
RETURNING id
"""

_RESET_MFA = f"""
UPDATE {_TABLE}
SET mfa_status = 'required_not_setup',
    updated_at = now()
WHERE company_id = :company_id AND id = :id
{_RETURNING}
"""

_UPDATE_LAST_ACTIVE = f"""
UPDATE {_TABLE}
SET last_active = now(),
    updated_at = now()
WHERE company_id = :company_id AND id = :id
{_RETURNING}
"""

_UPDATE_PROFILE_FIELD = f"""
UPDATE {_TABLE}
SET {{column}} = :value,
    updated_at = now()
WHERE company_id = :company_id AND id = :id
{_RETURNING}
"""

_LINK_IDENTITY = f"""
UPDATE {_TABLE}
SET identity_id = :value,
    updated_at = now()
WHERE company_id = :company_id AND id = :id AND identity_id IS NULL
{_RETURNING}
"""

_REPAIR_IDENTITY = f"""
UPDATE {_TABLE}
SET identity_id = :value,
    updated_at = now()
WHERE company_id = :company_id AND id = :id
    AND (identity_id IS NULL OR identity_id LIKE '%@%')
{_RETURNING}
"""

_IDENTITY_LINK_GAP = "identity_id IS NULL OR identity_id LIKE '%@%'"

_GET_USER_BY_INVITATION_CODE = f"""
SELECT {_SELECT_COLUMNS} FROM {_TABLE}
WHERE company_id = :company_id AND invitation_code = :invitation_code
"""

_UPDATE_INVITATION_CODE = f"""
UPDATE {_TABLE}
SET invitation_code = :invitation_code,
    invitation_expires_at = :invitation_expires_at,
    updated_at = now()
WHERE company_id = :company_id AND id = :id
{_RETURNING}
"""

_CLEAR_INVITATION_CODE = f"""
UPDATE {_TABLE}
SET invitation_code = NULL,
    invitation_expires_at = NULL,
    updated_at = now()
WHERE company_id = :company_id AND id = :id
{_RETURNING}
"""


_ROW_KEYS = (
    'id',
    'company_id',
    'email',
    'role',
    'mfa_status',
    'status',
    'last_active',
    'created_at',
    'updated_at',
    'identity_id',
    'name',
    'photo_key',
    'invitation_code',
    'invitation_expires_at',
)


def _as_mapping(row: Any) -> dict[str, Any]:
    mapping = getattr(row, '_mapping', None)
    if mapping is not None:
        return dict(mapping)
    return {key: row[index] if len(row) > index else None for index, key in enumerate(_ROW_KEYS)}


def _row_to_user(row: Any) -> User | None:
    if row is None:
        return None
    values = _as_mapping(row)
    mfa_raw = values.get('mfa_status')
    status_raw = values.get('status')
    mfa_status = (
        mfa_raw
        if isinstance(mfa_raw, MfaStatus)
        else MfaStatus(str(mfa_raw))
        if mfa_raw
        else MfaStatus.NOT_SET_UP
    )
    status = (
        status_raw
        if isinstance(status_raw, UserStatus)
        else UserStatus(str(status_raw))
        if status_raw
        else UserStatus.INVITED
    )
    return User(
        id=UserId(str(values['id'])),
        company_id=CompanyId(str(values['company_id'])),
        email=str(values['email']),
        role=Role(str(values['role'])),
        mfa_status=mfa_status,
        status=status,
        identity_id=str(values['identity_id']) if values.get('identity_id') else None,
        name=str(values.get('name') or ''),
        photo_key=str(values['photo_key']) if values.get('photo_key') else None,
        last_active=values.get('last_active')
        if isinstance(values.get('last_active'), (datetime, type(None)))
        else None,
        created_at=values.get('created_at')
        if isinstance(values.get('created_at'), (datetime, type(None)))
        else None,
        updated_at=values.get('updated_at')
        if isinstance(values.get('updated_at'), (datetime, type(None)))
        else None,
    )


def _identity_needs_repair(identity_id: str | None) -> bool:
    """A missing link or an email-as-username value is not a verified subject."""
    return not identity_id or '@' in identity_id


def _create_user_memory(
    store: dict[str, User],
    company_id: CompanyId,
    user_id: UserId,
    email: str,
    role: Role,
) -> User:
    now = datetime.now(UTC)
    # Mirror the Postgres upsert on (company_id, email): an existing row keeps
    # its id and identity link, and only the role is refreshed.
    for existing in store.values():
        if existing.email == email:
            updated = replace(existing, role=role, updated_at=now)
            store[str(existing.id)] = updated
            return updated
    user = User(
        id=user_id,
        company_id=company_id,
        email=email,
        role=role,
        mfa_status=MfaStatus.NOT_SET_UP,
        status=UserStatus.INVITED,
        created_at=now,
        updated_at=now,
    )
    store[str(user_id)] = user
    return user


def _update_user_memory(
    store: dict[str, User],
    user_id: UserId,
    email: str | None,
    role: Role | None,
    status: UserStatus | None,
) -> User | None:
    existing = store.get(str(user_id))
    if existing is None:
        return None
    updated = replace(
        existing,
        email=email if email is not None else existing.email,
        role=role if role is not None else existing.role,
        status=status if status is not None else existing.status,
        updated_at=datetime.now(UTC),
    )
    store[str(user_id)] = updated
    return updated


def _deactivate_user_memory(store: dict[str, User], user_id: UserId) -> bool:
    existing = store.get(str(user_id))
    if existing is None or existing.status == UserStatus.INACTIVE:
        return False
    store[str(user_id)] = replace(
        existing, status=UserStatus.INACTIVE, updated_at=datetime.now(UTC)
    )
    return True


def _delete_user_memory(store: dict[str, User], user_id: UserId) -> bool:
    """Remove a row outright; absence is reported, never invented."""
    return store.pop(str(user_id), None) is not None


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
        identity_id=existing.identity_id,
        name=existing.name,
        photo_key=existing.photo_key,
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


def _update_profile_memory(
    store: dict[str, User],
    user_id: UserId,
    column: str,
    value: object,
) -> User | None:
    existing = store.get(str(user_id))
    if existing is None:
        return None
    now = datetime.now(UTC)
    if column == 'identity_id':
        updated = replace(existing, identity_id=str(value) if value else None, updated_at=now)
    elif column == 'name':
        updated = replace(existing, name=str(value or ''), updated_at=now)
    elif column == 'photo_key':
        updated = replace(existing, photo_key=str(value) if value else None, updated_at=now)
    else:
        updated = replace(existing, email=str(value), updated_at=now)
    store[str(user_id)] = updated
    return updated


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
        status: UserStatus | None = None,
    ) -> User | None:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return _update_user_memory(store, user_id, email, role, status)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _UPDATE_USER,
            {
                'company_id': str(company_id),
                'id': str(user_id),
                'email': email,
                'role': (str(role) if role is not None else None),
                'status': (str(status) if status is not None else None),
            },
        )
        return _row_to_user(await self._fetchone(result))

    async def update_last_active(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return _update_profile_memory(store, user_id, 'last_active', datetime.now(UTC))
        await self._set_rls_context(company_id)
        result = await self._execute(
            _UPDATE_LAST_ACTIVE,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        return _row_to_user(await self._fetchone(result))

    async def delete_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        if self._session is None:
            return _deactivate_user_memory(self._memory.get(str(company_id), {}), user_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _DEACTIVATE_USER,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        return await self._fetchone(result) is not None

    async def permanently_delete_user(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> bool:
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            return _delete_user_memory(store, user_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _DELETE_USER,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        return await self._fetchone(result) is not None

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

    async def get_user_by_identity_id(
        self,
        company_id: CompanyId,
        identity_id: str,
    ) -> User | None:
        if self._session is None:
            return next(
                (
                    user
                    for user in self._memory.get(str(company_id), {}).values()
                    if user.identity_id == identity_id
                ),
                None,
            )
        await self._set_rls_context(company_id)
        query = (
            f'SELECT {_SELECT_COLUMNS} FROM {_TABLE} '
            'WHERE company_id = :company_id AND identity_id = :identity_id'
        )
        result = await self._execute(
            query, {'company_id': str(company_id), 'identity_id': identity_id}
        )
        return _row_to_user(await self._fetchone(result))

    async def resolve_identity(self, identity_id: str) -> User | None:
        """Resolve the caller's own linked record by verified identity id.

        Session-bootstrap only: used when a verified token has no company/role
        claims. Identity ids are expected to be globally unique (a Cognito sub),
        so this should return at most the caller's own record. No company_id is
        accepted because the caller's company is what we are resolving.

        If multiple records match, fail closed and return None.
        """
        if self._session is None:
            matches = [
                user
                for company_users in self._memory.values()
                for user in company_users.values()
                if user.identity_id == identity_id
            ]
            if len(matches) != 1:
                return None
            return matches[0]
        # No RLS context set: users table is not RLS-partitioned and the lookup
        # is constrained to the caller's own verified identity id.
        query = f'SELECT {_SELECT_COLUMNS} FROM {_TABLE} WHERE identity_id = :identity_id LIMIT 2'
        result = await self._execute(query, {'identity_id': identity_id})
        rows = await self._fetchall(result)
        if len(rows) != 1:
            return None
        return _row_to_user(rows[0])

    async def _set_profile_field(
        self,
        company_id: CompanyId,
        user_id: UserId,
        column: str,
        value: object,
    ) -> User | None:
        if self._session is None:
            return _update_profile_memory(
                self._memory.get(str(company_id), {}), user_id, column, value
            )
        await self._set_rls_context(company_id)
        query = _UPDATE_PROFILE_FIELD.format(column=column)
        result = await self._execute(
            query,
            {'company_id': str(company_id), 'id': str(user_id), 'value': value},
        )
        return _row_to_user(await self._fetchone(result))

    async def link_identity(
        self,
        company_id: CompanyId,
        user_id: UserId,
        identity_id: str,
    ) -> User | None:
        """Backfill an unlinked row; never reassign an existing identity."""
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            existing = store.get(str(user_id))
            if existing is None:
                return None
            if existing.identity_id:
                return existing
            return _update_profile_memory(store, user_id, 'identity_id', identity_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _LINK_IDENTITY,
            {'company_id': str(company_id), 'id': str(user_id), 'value': identity_id},
        )
        linked = _row_to_user(await self._fetchone(result))
        return linked if linked is not None else await self.get_user(company_id, user_id)

    async def list_users_with_identity_link_gap(
        self,
        company_id: CompanyId | None = None,
    ) -> list[User]:
        """List users whose identity is missing or still the email username."""
        if self._session is None:
            stores = (
                self._memory.values()
                if company_id is None
                else [self._memory.get(str(company_id), {})]
            )
            return [
                user
                for store in stores
                for user in store.values()
                if _identity_needs_repair(user.identity_id)
            ]
        query = f'SELECT {_SELECT_COLUMNS} FROM {_TABLE} WHERE {_IDENTITY_LINK_GAP}'
        params: dict[str, Any] = {}
        if company_id is not None:
            query += ' AND company_id = :company_id'
            params['company_id'] = str(company_id)
        query += ' ORDER BY created_at'
        result = await self._execute(query, params)
        users: list[User] = []
        for row in await self._fetchall(result):
            user = _row_to_user(row)
            if user is not None:
                users.append(user)
        return users

    async def repair_identity_link(
        self,
        company_id: CompanyId,
        user_id: UserId,
        identity_id: str,
    ) -> User | None:
        """Replace a missing or email-shaped link; keep a correct link intact."""
        if self._session is None:
            store = self._memory.get(str(company_id), {})
            existing = store.get(str(user_id))
            if existing is None or not _identity_needs_repair(existing.identity_id):
                return None
            return _update_profile_memory(store, user_id, 'identity_id', identity_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _REPAIR_IDENTITY,
            {'company_id': str(company_id), 'id': str(user_id), 'value': identity_id},
        )
        return _row_to_user(await self._fetchone(result))

    async def get_user_by_invitation_code(
        self,
        company_id: CompanyId,
        invitation_code: str,
    ) -> User | None:
        """Get a user by invitation code within the tenant scope."""
        if self._session is None:
            for _user in self._memory.get(str(company_id), {}).values():
                # Note: memory store doesn't track invitation_code, so this won't work in tests
                # but the SQL path will
                pass
            return None
        await self._set_rls_context(company_id)
        result = await self._execute(
            _GET_USER_BY_INVITATION_CODE,
            {'company_id': str(company_id), 'invitation_code': invitation_code},
        )
        return _row_to_user(await self._fetchone(result))

    async def update_invitation_code(
        self,
        company_id: CompanyId,
        user_id: UserId,
        invitation_code: str | None,
        invitation_expires_at: datetime | None,
    ) -> User | None:
        """Update a user's invitation code and expiry."""
        if self._session is None:
            # Memory store doesn't track invitation_code
            return await self.get_user(company_id, user_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _UPDATE_INVITATION_CODE,
            {
                'company_id': str(company_id),
                'id': str(user_id),
                'invitation_code': invitation_code,
                'invitation_expires_at': invitation_expires_at,
            },
        )
        return _row_to_user(await self._fetchone(result))

    async def clear_invitation_code(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> User | None:
        """Clear the invitation code after successful sign-up."""
        if self._session is None:
            return await self.get_user(company_id, user_id)
        await self._set_rls_context(company_id)
        result = await self._execute(
            _CLEAR_INVITATION_CODE,
            {'company_id': str(company_id), 'id': str(user_id)},
        )
        return _row_to_user(await self._fetchone(result))

    async def update_name(
        self,
        company_id: CompanyId,
        user_id: UserId,
        name: str,
    ) -> User | None:
        return await self._set_profile_field(company_id, user_id, 'name', name)

    async def set_email(
        self,
        company_id: CompanyId,
        user_id: UserId,
        email: str,
    ) -> User | None:
        return await self._set_profile_field(company_id, user_id, 'email', email)

    async def set_photo_key(
        self,
        company_id: CompanyId,
        user_id: UserId,
        photo_key: str | None,
    ) -> User | None:
        return await self._set_profile_field(company_id, user_id, 'photo_key', photo_key)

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
