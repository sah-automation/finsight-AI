"""Unit tests for the CreateCompany use case."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

from finsight.adapters.repositories.user_repository import UserRepository
from finsight.application.onboarding import CreateCompany
from finsight.core.types import Role
from finsight.domain.entities.user import MfaStatus, UserStatus


class _FakeConfig:
    pass


def _build_orchestrator(
    user_repository: UserRepository | None = None,
    tracing: Any = None,
    audit_log: Any = None,
    cognito_user_provisioning: Any = None,
) -> CreateCompany:
    return CreateCompany(
        config=_FakeConfig(),
        company_repository=None,
        user_repository=user_repository,
        partition_manager=None,
        partition_metadata_repository=None,
        audit_log=audit_log,
        role_cache=None,
        metering=None,
        document_stamp=None,
        unit_of_work=None,
        tracing=tracing,
        cognito_user_provisioning=cognito_user_provisioning,
    )


class _FakeProvisioning:
    def __init__(self, subject: str | None) -> None:
        self._subject = subject

    async def create_user(
        self,
        email: str,
        company_id: Any,
        temporary_password: str | None = None,
        role: str | None = None,
    ) -> str | None:
        return self._subject

    async def lookup_subject(self, email: str) -> str | None:
        return self._subject


class _RecordingAuditLog:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def write_audit_log(self, **kwargs: Any) -> None:
        self.events.append(kwargs)

    async def append(self, **kwargs: Any) -> None:
        self.events.append(kwargs)


class TestCreateCompanyUseCase:
    @pytest.mark.unit
    def test_create_company_creates_user_with_company_admin_role(self) -> None:
        """The first user created during onboarding should have COMPANY_ADMIN role."""
        user_repo = UserRepository()  # In-memory mode
        orchestrator = _build_orchestrator(user_repository=user_repo)

        request = {
            'company_name': 'Test Company',
            'region': 'us-east-1',
            'admin_email': 'admin@example.com',
        }

        result = asyncio.run(orchestrator.run(request))

        assert result is not None
        assert result.user is not None
        assert result.user.role == Role.COMPANY_ADMIN
        assert result.user.email == 'admin@example.com'
        assert result.user.status == UserStatus.INVITED
        assert result.user.mfa_status == MfaStatus.NOT_SET_UP

    @pytest.mark.unit
    def test_create_company_returns_user_with_correct_company_id(self) -> None:
        """The created user should be scoped to the newly created company."""
        user_repo = UserRepository()  # In-memory mode
        orchestrator = _build_orchestrator(user_repository=user_repo)

        request = {
            'company_name': 'Test Company',
            'region': 'us-east-1',
            'admin_email': 'admin@example.com',
        }

        result = asyncio.run(orchestrator.run(request))

        assert result is not None
        assert result.user is not None
        assert result.user.company_id == result.company_id

    @pytest.mark.unit
    def test_create_company_user_has_invitation_code(self) -> None:
        """The created user should have an invitation code and expiry."""
        user_repo = UserRepository()  # In-memory mode
        orchestrator = _build_orchestrator(user_repository=user_repo)

        request = {
            'company_name': 'Test Company',
            'region': 'us-east-1',
            'admin_email': 'admin@example.com',
        }

        result = asyncio.run(orchestrator.run(request))

        assert result is not None
        assert result.invitation_code is not None
        assert len(result.invitation_code) == 32  # 32-char hex = 256-bit entropy
        assert result.invitation_expires_at is not None

    @pytest.mark.unit
    def test_create_company_idempotent_with_request_key(self) -> None:
        """Repeated calls with the same request_key should return the same result."""
        user_repo = UserRepository()  # In-memory mode
        orchestrator = _build_orchestrator(user_repository=user_repo)

        request_key = str(uuid.uuid4())
        request = {
            'company_name': 'Test Company',
            'region': 'us-east-1',
            'admin_email': 'admin@example.com',
            'request_key': request_key,
        }

        result1 = asyncio.run(orchestrator.run(request))
        result2 = asyncio.run(orchestrator.run(request))

        assert result1 is not None
        assert result2 is not None
        assert result1.company_id == result2.company_id
        assert result1.user.id == result2.user.id
        assert result1.invitation_code == result2.invitation_code

    @pytest.mark.unit
    def test_create_company_validates_required_fields(self) -> None:
        """Onboarding should validate required input fields."""
        user_repo = UserRepository()
        orchestrator = _build_orchestrator(user_repository=user_repo)

        # Missing company_name
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                orchestrator.run(
                    {
                        'region': 'us-east-1',
                        'admin_email': 'admin@example.com',
                    }
                )
            )
        assert 'company name is required' in str(exc_info.value).lower()

        # Missing region
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                orchestrator.run(
                    {
                        'company_name': 'Test Company',
                        'admin_email': 'admin@example.com',
                    }
                )
            )
        assert 'region is required' in str(exc_info.value).lower()

        # Invalid region
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                orchestrator.run(
                    {
                        'company_name': 'Test Company',
                        'region': 'invalid-region',
                        'admin_email': 'admin@example.com',
                    }
                )
            )
        assert 'not approved' in str(exc_info.value).lower()

        # Missing admin_email
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                orchestrator.run(
                    {
                        'company_name': 'Test Company',
                        'region': 'us-east-1',
                    }
                )
            )
        assert 'admin email is required' in str(exc_info.value).lower()

        # Invalid admin_email
        with pytest.raises(Exception) as exc_info:
            asyncio.run(
                orchestrator.run(
                    {
                        'company_name': 'Test Company',
                        'region': 'us-east-1',
                        'admin_email': 'invalid-email',
                    }
                )
            )
        assert 'valid admin email is required' in str(exc_info.value).lower()

    @pytest.mark.unit
    def test_onboarding_links_created_admin_to_the_cognito_subject(self) -> None:
        """A created Company Admin is linked to the verified subject, not the email."""
        user_repo = UserRepository()  # In-memory mode
        orchestrator = _build_orchestrator(
            user_repository=user_repo,
            cognito_user_provisioning=_FakeProvisioning('sub-admin'),
        )

        result = asyncio.run(
            orchestrator.run(
                {
                    'company_name': 'Test Company',
                    'region': 'us-east-1',
                    'admin_email': 'admin@example.com',
                }
            )
        )

        assert result.user is not None
        assert result.user.identity_id == 'sub-admin'
        resolved = asyncio.run(user_repo.resolve_identity('sub-admin'))
        assert resolved is not None
        assert resolved.id == result.user.id

    @pytest.mark.unit
    def test_onboarding_records_a_warning_and_audit_entry_when_identity_is_missing(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """A missing identity link is recorded rather than silently ignored."""
        user_repo = UserRepository()  # In-memory mode
        audit_log = _RecordingAuditLog()
        orchestrator = _build_orchestrator(
            user_repository=user_repo,
            audit_log=audit_log,
            cognito_user_provisioning=_FakeProvisioning(None),
        )

        with caplog.at_level('WARNING'):
            result = asyncio.run(
                orchestrator.run(
                    {
                        'company_name': 'Test Company',
                        'region': 'us-east-1',
                        'admin_email': 'admin@example.com',
                    }
                )
            )

        assert result.user is not None
        assert result.user.identity_id is None
        assert str(result.company_id) in caplog.text
        assert str(result.user.id) in caplog.text
        missing = [
            event
            for event in audit_log.events
            if event.get('action') == 'company_admin_identity_link_missing'
        ]
        assert len(missing) == 1
        assert str(result.user.id) == missing[0]['resource_id']

    @pytest.mark.unit
    def test_repeated_onboarding_links_identity_to_the_persisted_user(self) -> None:
        """A repeat onboarding must write follow-ups to the persisted user id.

        The repository upserts on (company_id, email) and returns the existing
        row, whose id differs from the candidate generated for this attempt.
        Reusing the candidate id silently writes to no row.

        But the identity link must not be overwritten if it already exists and
        differs - link_identity is idempotent and protects the existing link.
        """
        request_key = str(uuid.uuid4())
        request = {
            'company_name': 'Test Company',
            'region': 'us-east-1',
            'admin_email': 'admin@example.com',
            'request_key': request_key,
        }

        repo = UserRepository()  # In-memory mode
        first = asyncio.run(
            _build_orchestrator(
                user_repository=repo,
                cognito_user_provisioning=_FakeProvisioning('sub-first'),
            ).run(request)
        )

        second = asyncio.run(
            _build_orchestrator(
                user_repository=repo,
                cognito_user_provisioning=_FakeProvisioning('sub-second'),
            ).run(request)
        )

        assert first.user is not None
        assert second.user is not None
        assert second.user.id == first.user.id
        # The existing identity link must NOT be overwritten
        assert second.user.identity_id == 'sub-first'
        resolved = asyncio.run(repo.resolve_identity('sub-first'))
        assert resolved is not None
        assert resolved.id == first.user.id

    @pytest.mark.unit
    def test_repeated_onboarding_keeps_an_existing_identity_link(self) -> None:
        """A retried onboarding attempt must not clear or replace a correct link."""
        request_key = str(uuid.uuid4())
        request = {
            'company_name': 'Test Company',
            'region': 'us-east-1',
            'admin_email': 'admin@example.com',
            'request_key': request_key,
        }

        first_repo = UserRepository()  # In-memory mode
        first = asyncio.run(
            _build_orchestrator(
                user_repository=first_repo,
                cognito_user_provisioning=_FakeProvisioning('sub-admin'),
            ).run(request)
        )

        # A later attempt without the in-process result cache, where Cognito
        # reports the user already exists (no subject returned).
        second_repo = first_repo
        second = asyncio.run(
            _build_orchestrator(
                user_repository=second_repo,
                cognito_user_provisioning=_FakeProvisioning(None),
            ).run(request)
        )

        assert first.user is not None
        assert second.user is not None
        assert second.user.identity_id == 'sub-admin'
        resolved = asyncio.run(second_repo.resolve_identity('sub-admin'))
        assert resolved is not None
        assert resolved.id == first.user.id
