"""Notifications configuration model."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field

from .strict_base_model import StrictBaseModel


class NotificationsConfig(StrictBaseModel):
    """Notifications preferences configuration."""

    event_types: Annotated[
        list[str],
        Field(
            ...,
            description='List of configured notification event types',
            min_length=1,
        ),
    ]
    default_email_enabled: Annotated[
        bool,
        Field(
            default=True,
            description='Default email enabled state for new preferences',
        ),
    ] = True
    default_push_enabled: Annotated[
        bool,
        Field(
            default=False,
            description='Default push enabled state for new preferences',
        ),
    ] = False
