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
) -> CreateCompany:
    return CreateCompany(
        config=_FakeConfig(),
        company_repository=None,
        user_repository=user_repository,
        partition_manager=None,
        partition_metadata_repository=None,
        audit_log=None,
        role_cache=None,
        metering=None,
        document_stamp=None,
        unit_of_work=None,
        tracing=tracing,
    )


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
