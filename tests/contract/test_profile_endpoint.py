"""HTTP contract tests for the self-scoped Profile API (issue #409).

The tests drive the router through a Starlette test client with only the
authenticated identity headers the other endpoint tests use. Fake ports are
injected at the container boundary so assertions stay on observable behaviour:
status codes, response bodies, store state and audit entries.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from finsight.core.errors import CognitoError, ValidationError
from finsight.domain.entities.user import MfaStatus, User, UserStatus
from finsight.domain.value_objects.email_change_challenge import EmailChangeChallenge
from finsight.domain.value_objects.identity_attributes import IdentityAttributes
from finsight.domain.value_objects.presigned_upload import PresignedUpload
from finsight.entrypoints.api import profile

pytestmark = pytest.mark.contract

COMPANY = '7e1a0000-0000-4000-8000-000000000001'
USER = '8e1a0000-0000-4000-8000-000000000001'
IDENTITY = 'sub-1'
EMAIL = 'alice@example.com'
NEW_EMAIL = 'new@example.com'
HEADERS = {'x-company-id': COMPANY, 'x-user-id': IDENTITY, 'x-role': 'company_admin'}

NAME_ERROR = 'Enter your name.'
COMPANY_NAME_ERROR = 'Enter a company name.'
EMAIL_ERROR = 'Enter a valid email address.'
CODE_ERROR = 'Enter the 6-digit code.'
PHOTO_ERROR = 'Use a PNG or JPG up to 2 MB.'


class _FakeIdentityDirectory:
    def __init__(self) -> None:
        self.attributes = {
            IDENTITY: IdentityAttributes(identity_id=IDENTITY, email=EMAIL, name='Alice Example')
        }
        self.pending: dict[str, tuple[str, str]] = {}
        self.issued_codes: list[str] = []
        self.fail_reads = False
        self._next_codes = iter(['123456', '654321', '111222'])

    async def get_attributes(self, company_id: Any, identity_id: str) -> IdentityAttributes:
        if self.fail_reads:
            raise CognitoError('Provider unavailable.')
        attributes = self.attributes.get(identity_id)
        if attributes is None:
            raise CognitoError('Unknown identity.')
        pending = self.pending.get(identity_id)
        return replace(attributes, pending_email=pending[1] if pending else None)

    async def set_name(self, company_id: Any, identity_id: str, name: str) -> IdentityAttributes:
        text = name.strip()
        if not text or len(text) > 100:
            raise ValidationError(NAME_ERROR)
        self.attributes[identity_id] = replace(
            self.attributes[identity_id], name=text, pending_email=None
        )
        return await self.get_attributes(company_id, identity_id)

    async def request_email_change(
        self, company_id: Any, identity_id: str, email: str
    ) -> EmailChangeChallenge:
        if '@' not in email:
            raise ValidationError(EMAIL_ERROR)
        code = next(self._next_codes, '999999')
        self.issued_codes.append(code)
        self.pending[identity_id] = (code, email)
        return EmailChangeChallenge(code=code)

    async def verify_email_change(
        self, company_id: Any, identity_id: str, code: str
    ) -> IdentityAttributes:
        pending = self.pending.get(identity_id)
        if pending is None or pending[0] != code or len(code) != 6:
            raise ValidationError(CODE_ERROR)
        del self.pending[identity_id]
        self.attributes[identity_id] = replace(
            self.attributes[identity_id], email=pending[1], pending_email=None
        )
        return await self.get_attributes(company_id, identity_id)


class _FakeUserRepository:
    def __init__(self, *, identity_id: str | None = IDENTITY) -> None:
        self.users: dict[str, User] = {
            USER: User(
                id=USER,
                company_id=COMPANY,
                email=EMAIL,
                role='company_admin',
                mfa_status=MfaStatus.NOT_SET_UP,
                status=UserStatus.ACTIVE,
                identity_id=identity_id,
                name='Alice Example',
            )
        }

    async def get_user_by_identity_id(self, company_id: Any, identity_id: str) -> User | None:
        return next(
            (
                user
                for user in self.users.values()
                if str(user.company_id) == str(company_id) and user.identity_id == identity_id
            ),
            None,
        )

    async def get_user_by_email(self, company_id: Any, email: str) -> User | None:
        return next(
            (
                user
                for user in self.users.values()
                if str(user.company_id) == str(company_id) and user.email.lower() == email.lower()
            ),
            None,
        )

    async def get_user(self, company_id: Any, user_id: Any) -> User | None:
        user = self.users.get(str(user_id))
        return user if user is not None and str(user.company_id) == str(company_id) else None

    async def link_identity(self, company_id: Any, user_id: Any, identity_id: str) -> User | None:
        user = await self.get_user(company_id, user_id)
        if user is None:
            return None
        updated = replace(user, identity_id=identity_id)
        self.users[str(user_id)] = updated
        return updated

    async def update_name(self, company_id: Any, user_id: Any, name: str) -> User | None:
        user = await self.get_user(company_id, user_id)
        if user is None:
            return None
        updated = replace(user, name=name)
        self.users[str(user_id)] = updated
        return updated

    async def set_email(self, company_id: Any, user_id: Any, email: str) -> User | None:
        user = await self.get_user(company_id, user_id)
        if user is None:
            return None
        updated = replace(user, email=email)
        self.users[str(user_id)] = updated
        return updated

    async def set_photo_key(
        self, company_id: Any, user_id: Any, photo_key: str | None
    ) -> User | None:
        user = await self.get_user(company_id, user_id)
        if user is None:
            return None
        updated = replace(user, photo_key=photo_key)
        self.users[str(user_id)] = updated
        return updated

    async def resolve_identity(self, identity_id: str) -> User | None:
        matches = [
            user
            for user in self.users.values()
            if getattr(user, 'identity_id', None) == identity_id
        ]
        return matches[0] if len(matches) == 1 else None


class _FakeObjectStorage:
    def __init__(self, *, head_metadata: dict[str, Any] | None = None) -> None:
        self.head_metadata = head_metadata or {
            'content_type': 'image/png',
            'content_length': 100,
        }
        self.deleted: list[str] = []
        self.headed: list[str] = []
        self.uploaded: list[str] = []

    async def generate_presigned_upload_url(
        self, company_id: Any, key: str, **kwargs: Any
    ) -> PresignedUpload:
        self.uploaded.append(key)
        return PresignedUpload(f'https://uploads.test/{key}', key=key)

    async def generate_presigned_download_url(
        self, company_id: Any, key: str, **kwargs: Any
    ) -> PresignedUpload:
        return PresignedUpload(f'https://downloads.test/{key}', key=key)

    async def head_object(self, company_id: Any, key: str, **kwargs: Any) -> dict[str, Any]:
        self.headed.append(key)
        return self.head_metadata

    async def delete_object(self, company_id: Any, key: str, **kwargs: Any) -> bool:
        self.deleted.append(key)
        return True


class _FakeAuditLog:
    def __init__(self) -> None:
        self.entries: list[dict[str, Any]] = []

    async def append(self, company_id: Any = None, **kwargs: Any) -> None:
        self.entries.append({'company_id': company_id, **kwargs})


class _FakeCompanyRepository:
    def __init__(self, name: str = 'Test Company') -> None:
        self.name = name
        self.updates: list[str] = []

    async def get_company(self, company_id: Any) -> SimpleNamespace:
        return SimpleNamespace(name=self.name)

    async def update_company(
        self, company_id: Any, name: str | None = None, **_kwargs: Any
    ) -> SimpleNamespace:
        if name is not None:
            self.name = name
            self.updates.append(name)
        return SimpleNamespace(name=self.name)


def _client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    directory: _FakeIdentityDirectory | None = None,
    repository: _FakeUserRepository | None = None,
    storage: _FakeObjectStorage | None = None,
    audit: _FakeAuditLog | None = None,
    companies: _FakeCompanyRepository | None = None,
) -> TestClient:
    monkeypatch.setattr(
        profile,
        'get_container',
        lambda: SimpleNamespace(
            identity_directory=directory or _FakeIdentityDirectory(),
            user_repository=repository or _FakeUserRepository(),
            object_storage=storage or _FakeObjectStorage(),
            audit_log=audit or _FakeAuditLog(),
            company_repository=companies or _FakeCompanyRepository(),
        ),
    )
    app = FastAPI()
    app.include_router(profile.router)
    return TestClient(app)


def _user(responses: dict[str, Any]) -> _FakeUserRepository:
    repository = _FakeUserRepository()
    for key, value in responses.items():
        setattr(repository.users[USER], key, value)
    return repository


def test_get_profile_returns_caller_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)

    response = client.get('/profile', headers=HEADERS)

    assert response.status_code == 200
    body = response.json()
    assert body == {
        'contract_version': 1,
        'name': 'Alice Example',
        'email': EMAIL,
        'company_name': 'Test Company',
        'role': 'company_admin',
        'role_name': 'Company Admin',
        'photo_url': None,
        'email_pending': False,
    }


def test_get_profile_backfills_identity_link_from_current_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _FakeUserRepository(identity_id=None)
    client = _client(monkeypatch, repository=repository)

    response = client.get('/profile', headers=HEADERS)

    assert response.status_code == 200
    assert repository.users[USER].identity_id == IDENTITY


def test_patch_profile_persists_name_and_audits(monkeypatch: pytest.MonkeyPatch) -> None:
    directory = _FakeIdentityDirectory()
    repository = _FakeUserRepository()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, directory=directory, repository=repository, audit=audit)

    response = client.patch('/profile', json={'name': '  Alice Renamed  '}, headers=HEADERS)

    assert response.status_code == 200
    assert response.json()['name'] == 'Alice Renamed'
    assert repository.users[USER].name == 'Alice Renamed'
    assert directory.attributes[IDENTITY].name == 'Alice Renamed'
    assert [entry['action'] for entry in audit.entries] == ['user.name_changed']
    assert audit.entries[0]['details'] == {'field': 'name'}
    assert audit.entries[0]['actor_display_name'] == 'Alice Renamed'
    assert audit.entries[0]['resource_display_text'] == EMAIL
    assert audit.entries[0]['detail_display_text'] == 'Name changed.'


def test_patch_profile_renames_the_company_for_a_company_admin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    companies = _FakeCompanyRepository()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, companies=companies, audit=audit)

    response = client.patch('/profile', json={'company_name': '  Renamed Co  '}, headers=HEADERS)

    assert response.status_code == 200, response.text
    assert response.json()['company_name'] == 'Renamed Co'
    assert companies.name == 'Renamed Co'
    assert companies.updates == ['Renamed Co']
    assert [entry['action'] for entry in audit.entries] == ['company.name_changed']
    assert audit.entries[0]['resource_type'] == 'company'
    assert audit.entries[0]['details'] == {'field': 'company_name'}
    assert audit.entries[0]['detail_display_text'] == 'Company name changed.'


def test_patch_profile_rejects_company_rename_for_other_roles(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    companies = _FakeCompanyRepository()
    client = _client(monkeypatch, companies=companies)

    response = client.patch(
        '/profile',
        json={'company_name': 'Renamed Co'},
        headers={**HEADERS, 'x-role': 'audit_compliance'},
    )

    assert response.status_code == 403
    assert companies.updates == []


def test_patch_profile_rejects_an_empty_company_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    companies = _FakeCompanyRepository()
    client = _client(monkeypatch, companies=companies)

    response = client.patch('/profile', json={'company_name': '   '}, headers=HEADERS)

    assert response.status_code == 400
    assert response.json()['detail'] == COMPANY_NAME_ERROR
    assert companies.updates == []


def test_patch_profile_requires_at_least_one_field(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)

    response = client.patch('/profile', json={}, headers=HEADERS)

    assert response.status_code == 400


def test_patch_profile_can_update_name_and_company_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    companies = _FakeCompanyRepository()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, companies=companies, audit=audit)

    response = client.patch(
        '/profile',
        json={'name': 'Alice Renamed', 'company_name': 'Renamed Co'},
        headers=HEADERS,
    )

    assert response.status_code == 200, response.text
    assert response.json()['name'] == 'Alice Renamed'
    assert response.json()['company_name'] == 'Renamed Co'
    assert [entry['action'] for entry in audit.entries] == [
        'user.name_changed',
        'company.name_changed',
    ]


def test_patch_profile_rejects_empty_name_with_approved_copy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = _client(monkeypatch)

    response = client.patch('/profile', json={'name': '   '}, headers=HEADERS)

    assert response.status_code == 400
    assert response.json()['detail'] == NAME_ERROR


def test_email_change_marks_pending_without_changing_current_email(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = _FakeIdentityDirectory()
    repository = _FakeUserRepository()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, directory=directory, repository=repository, audit=audit)

    response = client.post('/profile/email-change', json={'email': NEW_EMAIL}, headers=HEADERS)

    assert response.status_code == 200
    assert response.json()['email_pending'] is True
    assert response.json()['email'] == EMAIL
    assert directory.pending[IDENTITY][1] == NEW_EMAIL
    assert repository.users[USER].email == EMAIL
    assert audit.entries == []


def test_email_change_rejects_malformed_and_duplicate_emails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _FakeUserRepository()
    repository.users['other-user'] = replace(
        repository.users[USER], id='other-user', email='taken@example.com'
    )
    client = _client(monkeypatch, repository=repository)

    malformed = client.post(
        '/profile/email-change', json={'email': 'not-an-email'}, headers=HEADERS
    )
    duplicate = client.post(
        '/profile/email-change', json={'email': 'taken@example.com'}, headers=HEADERS
    )

    assert malformed.status_code == 400
    assert malformed.json()['detail'] == EMAIL_ERROR
    assert duplicate.status_code == 409


def test_verify_email_commits_both_stores_only_with_correct_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    directory = _FakeIdentityDirectory()
    repository = _FakeUserRepository()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, directory=directory, repository=repository, audit=audit)
    client.post('/profile/email-change', json={'email': NEW_EMAIL}, headers=HEADERS)

    wrong = client.post('/profile/email-verify', json={'code': '000000'}, headers=HEADERS)
    assert wrong.status_code == 400
    assert wrong.json()['detail'] == CODE_ERROR
    assert repository.users[USER].email == EMAIL
    assert audit.entries == []

    right = client.post('/profile/email-verify', json={'code': '123456'}, headers=HEADERS)
    assert right.status_code == 200
    body = right.json()
    assert body['email'] == NEW_EMAIL
    assert body['email_pending'] is False
    assert repository.users[USER].email == NEW_EMAIL
    assert directory.attributes[IDENTITY].email == NEW_EMAIL
    assert [entry['action'] for entry in audit.entries] == ['user.email_changed']


def test_second_code_request_supersedes_the_first(monkeypatch: pytest.MonkeyPatch) -> None:
    directory = _FakeIdentityDirectory()
    client = _client(monkeypatch, directory=directory)

    client.post('/profile/email-change', json={'email': NEW_EMAIL}, headers=HEADERS)
    client.post('/profile/email-change', json={'email': 'other@example.com'}, headers=HEADERS)

    stale = client.post('/profile/email-verify', json={'code': '123456'}, headers=HEADERS)
    assert stale.status_code == 400
    assert stale.json()['detail'] == CODE_ERROR


def test_short_code_is_rejected_with_approved_copy(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)

    response = client.post('/profile/email-verify', json={'code': '123'}, headers=HEADERS)

    assert response.status_code == 400
    assert response.json()['detail'] == CODE_ERROR


def test_photo_upload_issues_target_without_recording_it(monkeypatch: pytest.MonkeyPatch) -> None:
    repository = _FakeUserRepository()
    storage = _FakeObjectStorage()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, repository=repository, storage=storage, audit=audit)

    response = client.put(
        '/profile/photo',
        json={'content_type': 'image/png', 'size_bytes': 100},
        headers=HEADERS,
    )

    assert response.status_code == 200
    body = response.json()
    assert body['upload_url'].startswith('https://uploads.test/')
    assert body['key'] == f'{COMPANY}/avatars/{USER}'
    assert body['max_bytes'] == 2097152
    assert body['content_types'] == ['image/png', 'image/jpeg']
    assert storage.uploaded == [body['key']]
    assert storage.headed == []
    assert repository.users[USER].photo_key is None
    assert audit.entries == []


def test_photo_upload_confirms_only_after_the_object_exists(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _FakeUserRepository()
    storage = _FakeObjectStorage()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, repository=repository, storage=storage, audit=audit)

    issued = client.put(
        '/profile/photo',
        json={'content_type': 'image/png', 'size_bytes': 100},
        headers=HEADERS,
    )
    key = issued.json()['key']
    confirmed = client.put(
        '/profile/photo',
        json={'content_type': 'image/png', 'size_bytes': 100, 'key': key},
        headers=HEADERS,
    )

    assert confirmed.status_code == 200
    assert confirmed.json()['key'] == key
    assert storage.headed == [key]
    assert repository.users[USER].photo_key == key
    assert [entry['action'] for entry in audit.entries] == ['user.photo_changed']


def test_photo_upload_rejects_a_key_outside_the_callers_prefix(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository = _FakeUserRepository()
    storage = _FakeObjectStorage()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, repository=repository, storage=storage, audit=audit)

    response = client.put(
        '/profile/photo',
        json={
            'content_type': 'image/png',
            'size_bytes': 100,
            'key': f'{COMPANY}/avatars/someone-else',
        },
        headers=HEADERS,
    )

    assert response.status_code == 400
    assert response.json()['detail'] == PHOTO_ERROR
    assert storage.headed == []
    assert repository.users[USER].photo_key is None
    assert audit.entries == []


def test_photo_upload_rejects_invalid_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)

    wrong_type = client.put(
        '/profile/photo',
        json={'content_type': 'text/plain', 'size_bytes': 100},
        headers=HEADERS,
    )
    oversized = client.put(
        '/profile/photo',
        json={'content_type': 'image/png', 'size_bytes': 2097153},
        headers=HEADERS,
    )

    assert wrong_type.status_code == 400
    assert wrong_type.json()['detail'] == PHOTO_ERROR
    assert oversized.status_code == 400
    assert oversized.json()['detail'] == PHOTO_ERROR


def test_photo_upload_rejects_bad_stored_object(monkeypatch: pytest.MonkeyPatch) -> None:
    repository = _FakeUserRepository()
    storage = _FakeObjectStorage(head_metadata={'content_type': 'text/plain'})
    client = _client(monkeypatch, repository=repository, storage=storage)

    issued = client.put(
        '/profile/photo',
        json={'content_type': 'image/png', 'size_bytes': 100},
        headers=HEADERS,
    )
    response = client.put(
        '/profile/photo',
        json={
            'content_type': 'image/png',
            'size_bytes': 100,
            'key': issued.json()['key'],
        },
        headers=HEADERS,
    )

    assert response.status_code == 400
    assert response.json()['detail'] == PHOTO_ERROR
    assert repository.users[USER].photo_key is None


def test_photo_removal_clears_key_and_deletes_object(monkeypatch: pytest.MonkeyPatch) -> None:
    repository = _FakeUserRepository()
    key = f'{COMPANY}/avatars/{USER}.png'
    repository.users[USER] = replace(repository.users[USER], photo_key=key)
    storage = _FakeObjectStorage()
    audit = _FakeAuditLog()
    client = _client(monkeypatch, repository=repository, storage=storage, audit=audit)

    response = client.delete('/profile/photo', headers=HEADERS)

    assert response.status_code == 200
    assert response.json()['photo_url'] is None
    assert repository.users[USER].photo_key is None
    assert storage.deleted == [key]
    assert [entry['action'] for entry in audit.entries] == ['user.photo_removed']
    assert audit.entries[0]['detail_display_text'] == 'Profile photo removed.'


def test_profile_has_no_route_for_another_user_id(monkeypatch: pytest.MonkeyPatch) -> None:
    client = _client(monkeypatch)

    response = client.get(f'/profile/{USER}', headers=HEADERS)

    assert response.status_code == 404


def test_identity_directory_failure_is_not_reported_as_success(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    directory = _FakeIdentityDirectory()
    directory.fail_reads = True
    client = _client(monkeypatch, directory=directory)

    with caplog.at_level('WARNING'):
        response = client.patch('/profile', json={'name': 'Alice Renamed'}, headers=HEADERS)

    assert response.status_code == 502
    assert response.json()['detail'] == 'Profile service is unavailable.'
    # The approved 502 copy replaces the provider error, so the failure must
    # still leave a trace in the logs without leaking the raw message.
    assert any(
        'CognitoError' in record.getMessage() and 'Provider unavailable.' not in record.getMessage()
        for record in caplog.records
    ), 'expected a warning naming the provider error type'
