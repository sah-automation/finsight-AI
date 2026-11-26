"""Port for reading and writing a user's notification preferences.

The port operates at the company/user/event_type granularity. Event types are
a closed set from config (notifications.event_types). A miss returns the
config-defined defaults without writing. Updates are partial - only the
provided fields are changed.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from finsight.core.types import CompanyId, UserId


@dataclass(frozen=True, slots=True)
class NotificationPreference:
    """A single notification preference for an event type."""

    event_type: str
    email_enabled: bool
    push_enabled: bool


class NotificationPreferencesPort(ABC):
    """Tenant- and user-scoped notification preferences store."""

    @abstractmethod
    async def get_preferences(
        self,
        company_id: CompanyId,
        user_id: UserId,
    ) -> list[NotificationPreference]:
        """Return all notification preferences for the user.

        Returns preferences for all configured event types. Missing preferences
        are returned with config defaults (email_enabled=true, push_enabled=false).
        """
        raise NotImplementedError

    @abstractmethod
    async def update_preference(
        self,
        company_id: CompanyId,
        user_id: UserId,
        event_type: str,
        *,
        email_enabled: bool | None = None,
        push_enabled: bool | None = None,
    ) -> NotificationPreference:
        """Update a single notification preference.

        Only the provided fields are updated. Returns the updated preference.
        Raises ValueError if event_type is not in the configured event types.
        """
        raise NotImplementedError


# Backwards-compatible alias for callers that used the pre-review class name.
NotificationPreferencesRepository = NotificationPreferencesPort

__all__ = [
    'NotificationPreference',
    'NotificationPreferencesPort',
    'NotificationPreferencesRepository',
]
