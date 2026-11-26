"""Contract tests for the notification preferences repository port.

The production SQL adapter is exercised through a recording session that
answers the migration 0010 SQL shapes, so the shared contract runs without a
database while still testing the real adapter.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from finsight.adapters.repositories.postgres_notification_preferences import (
    PostgresNotificationPreferences,
)
from finsight.core.types import CompanyId, UserId
from finsight.domain.ports.notification_preferences_port import (
    NotificationPreferencesPort,
)
from tests.support.notification_preferences import (
    NotificationPreferencesSqlSession,
    config,
)

if TYPE_CHECKING:
    from finsight.domain.ports.notification_preferences_port import NotificationPreferencesPort

pytestmark = pytest.mark.contract

COMPANY = CompanyId('7e1a0000-0000-4000-8000-000000000001')
OTHER_COMPANY = CompanyId('7e1a0000-0000-4000-8000-000000000002')
USER = UserId('8e1a0000-0000-4000-8000-000000000001')
OTHER_USER = UserId('8e1a0000-0000-4000-8000-000000000002')


@pytest.fixture
def injected_config() -> Any:
    return config()


@pytest.fixture
def session(injected_config: Any) -> NotificationPreferencesSqlSession:
    return NotificationPreferencesSqlSession(injected_config)


@pytest.fixture
def repository(
    injected_config: Any, session: NotificationPreferencesSqlSession
) -> NotificationPreferencesPort:
    return PostgresNotificationPreferences(config=injected_config, session=session)


class TestNotificationPreferencesRepositoryContract:
    async def test_get_preferences_returns_all_configured_event_types_with_defaults(
        self, repository: NotificationPreferencesPort, session: NotificationPreferencesSqlSession
    ) -> None:
        prefs = await repository.get_preferences(COMPANY, USER)

        # Should return all configured event types
        assert len(prefs) == 4
        event_types = {p.event_type for p in prefs}
        assert event_types == {
            'ingestion_complete',
            'job_failed',
            'dashboard_stale',
            'weekly_digest',
        }

        # All should have defaults (email=true, push=false)
        for pref in prefs:
            assert pref.email_enabled is True
            assert pref.push_enabled is False

        # No writes should have occurred
        assert not any(
            keyword in statement
            for statement, _ in session.statements
            for keyword in ('INSERT', 'UPDATE', 'DELETE')
        )

    async def test_get_preferences_returns_stored_values_when_present(
        self, repository: NotificationPreferencesPort, session: NotificationPreferencesSqlSession
    ) -> None:
        # Pre-populate with custom values
        await repository.update_preference(
            COMPANY, USER, 'ingestion_complete', email_enabled=False, push_enabled=True
        )
        await repository.update_preference(
            COMPANY, USER, 'job_failed', email_enabled=True, push_enabled=True
        )

        prefs = await repository.get_preferences(COMPANY, USER)

        # Check custom values
        ingestion = next(p for p in prefs if p.event_type == 'ingestion_complete')
        assert ingestion.email_enabled is False
        assert ingestion.push_enabled is True

        job_failed = next(p for p in prefs if p.event_type == 'job_failed')
        assert job_failed.email_enabled is True
        assert job_failed.push_enabled is True

        # Others should still have defaults
        dashboard = next(p for p in prefs if p.event_type == 'dashboard_stale')
        assert dashboard.email_enabled is True
        assert dashboard.push_enabled is False

    async def test_get_preferences_is_company_and_user_scoped(
        self, repository: NotificationPreferencesPort
    ) -> None:
        # Save preferences for one company/user
        await repository.update_preference(COMPANY, USER, 'ingestion_complete', email_enabled=False)

        # Other company should get defaults
        other_company_prefs = await repository.get_preferences(OTHER_COMPANY, USER)
        ingestion_other = next(
            p for p in other_company_prefs if p.event_type == 'ingestion_complete'
        )
        assert ingestion_other.email_enabled is True

        # Other user should get defaults
        other_user_prefs = await repository.get_preferences(COMPANY, OTHER_USER)
        ingestion_other_user = next(
            p for p in other_user_prefs if p.event_type == 'ingestion_complete'
        )
        assert ingestion_other_user.email_enabled is True

    async def test_update_preference_persists_and_returns_updated(
        self, repository: NotificationPreferencesPort
    ) -> None:
        updated = await repository.update_preference(
            COMPANY, USER, 'ingestion_complete', email_enabled=False, push_enabled=True
        )

        assert updated.event_type == 'ingestion_complete'
        assert updated.email_enabled is False
        assert updated.push_enabled is True

        # Verify it's persisted
        prefs = await repository.get_preferences(COMPANY, USER)
        ingestion = next(p for p in prefs if p.event_type == 'ingestion_complete')
        assert ingestion.email_enabled is False
        assert ingestion.push_enabled is True

    async def test_update_preference_partial_email_only(
        self, repository: NotificationPreferencesPort
    ) -> None:
        # First set both
        await repository.update_preference(
            COMPANY, USER, 'job_failed', email_enabled=False, push_enabled=True
        )

        # Then update only email
        updated = await repository.update_preference(
            COMPANY, USER, 'job_failed', email_enabled=True
        )

        assert updated.email_enabled is True
        assert updated.push_enabled is True  # Should remain unchanged

    async def test_update_preference_partial_push_only(
        self, repository: NotificationPreferencesPort
    ) -> None:
        # First set both
        await repository.update_preference(
            COMPANY, USER, 'job_failed', email_enabled=False, push_enabled=True
        )

        # Then update only push
        updated = await repository.update_preference(
            COMPANY, USER, 'job_failed', push_enabled=False
        )

        assert updated.email_enabled is False  # Should remain unchanged
        assert updated.push_enabled is False

    async def test_update_preference_unknown_event_type_raises(
        self, repository: NotificationPreferencesPort
    ) -> None:
        with pytest.raises(ValueError, match='Unknown event_type'):
            await repository.update_preference(COMPANY, USER, 'unknown_event', email_enabled=True)

    async def test_update_preference_creates_missing_row(
        self, repository: NotificationPreferencesPort
    ) -> None:
        # Update a preference that doesn't exist yet
        updated = await repository.update_preference(
            COMPANY, USER, 'weekly_digest', email_enabled=False
        )

        assert updated.event_type == 'weekly_digest'
        assert updated.email_enabled is False
        assert updated.push_enabled is False  # Default

        # Verify it's now in the full list
        prefs = await repository.get_preferences(COMPANY, USER)
        weekly = next(p for p in prefs if p.event_type == 'weekly_digest')
        assert weekly.email_enabled is False
