"""phase 2.6: notification_preferences table and its read/update primitives

Revision ID: 0010_notification_preferences
Revises: 0009_dashboard_layouts
Create Date: 2026-11-26 00:00:00.000000

The notification preferences store of Phase 2.6: one company/user/event_type-keyed
table holding per-event email/push toggles. Reads return all configured event types
with defaults for missing rows. Updates are partial - only the provided fields
are changed. The caller supplies the config-driven event types so unknown types
are rejected at the API layer.

Notes:
- ``user_id`` is TEXT (not UUID) because the authenticated principal's user id is
  an email / identity identifier, not a UUID.
- The update function's RETURN TABLE uses ``out_event_type`` (not ``event_type``)
  because ``RETURNS TABLE (event_type TEXT, ...)`` implicitly declares a PL/pgSQL
  variable named ``event_type`` that conflicts with unqualified column references
  in the INSERT / ON CONFLICT clauses.
"""

from __future__ import annotations

import copy
import logging
from typing import TYPE_CHECKING

from alembic import op

_LOGGER = logging.getLogger('alembic.versions.0010_notification_preferences')

# The config loader import can fail during migration runs that only carry
# VECTOR_DB_* env vars; the documented schema defaults are baked instead.
try:
    from finsight.core.config import load_config
except Exception as exc:  # import failure must not break the migration
    load_config = None  # type: ignore[assignment]
    _LOGGER.warning('Config loader unavailable (%s); baking schema defaults', exc)

if TYPE_CHECKING:
    from collections.abc import Sequence

# Documented defaults from config/schema.yaml (notifications.event_types),
# used only when the full profile cannot be resolved.
_DEFAULT_EVENT_TYPES: list[str] = [
    'ingestion_complete',
    'job_failed',
    'dashboard_stale',
    'weekly_digest',
]
_DEFAULT_EMAIL_ENABLED = True
_DEFAULT_PUSH_ENABLED = False


def _default_event_types() -> list[str]:
    """Resolve ``notifications.event_types`` as env.py/0009 resolve their values.

    The production migration path supplies only VECTOR_DB_* variables, so the
    full profile cannot be resolved there; the documented schema defaults are
    baked with a warning. A profile that loads but has no notifications section
    fails loudly instead of falling back silently.
    """
    if load_config is not None:
        try:
            config = load_config()
        except Exception as exc:  # env-only migration path
            _LOGGER.warning('App config unusable (%s); baking schema defaults', exc)
        else:
            if config.notifications is None:
                raise RuntimeError('notifications config section is required by the migration')
            return list(config.notifications.event_types)
    return copy.deepcopy(_DEFAULT_EVENT_TYPES)


revision: str = '0010_notification_preferences'
down_revision: str | None = '0009_dashboard_layouts'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the notification_preferences table, its isolation policy and read/update primitives."""
    default_email = _DEFAULT_EMAIL_ENABLED
    default_push = _DEFAULT_PUSH_ENABLED

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS notification_preferences (
            company_id       UUID        NOT NULL,
            user_id          TEXT        NOT NULL,
            event_type       TEXT        NOT NULL,
            email_enabled    BOOLEAN     NOT NULL DEFAULT true,
            push_enabled     BOOLEAN     NOT NULL DEFAULT false,
            updated_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (company_id, user_id, event_type)
        )
        """
    )

    # Company isolation, same policy shape as every other company-scoped table.
    op.execute('ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE notification_preferences FORCE ROW LEVEL SECURITY')
    op.execute(
        'DROP POLICY IF EXISTS notification_preferences_company_isolation ON notification_preferences'
    )
    op.execute(
        """
        CREATE POLICY notification_preferences_company_isolation ON notification_preferences
            USING (company_id = current_setting('app.company_id', true)::uuid)
            WITH CHECK (company_id = current_setting('app.company_id', true)::uuid)
        """
    )

    # Return all configured event types with current settings (or defaults if missing).
    # Defaults are hardcoded literals (not a JSON value with colons) to avoid
    # SQLAlchemy interpreting ':true'/'false' as bind parameters.
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION notification_preferences_get(
            p_company_id UUID,
            p_user_id TEXT,
            p_event_types JSONB
        ) RETURNS TABLE (
            event_type TEXT,
            email_enabled BOOLEAN,
            push_enabled BOOLEAN,
            updated_at TIMESTAMPTZ
        )
        LANGUAGE plpgsql
        AS $function$
        DECLARE
            v_event_type TEXT;
            v_email BOOLEAN;
            v_push BOOLEAN;
            v_updated TIMESTAMPTZ;
            v_idx INTEGER;
        BEGIN
            -- Loop through all configured event types
            FOR v_idx IN 0 .. jsonb_array_length(p_event_types) - 1 LOOP
                v_event_type := p_event_types ->> v_idx;

                -- Try to find existing preference
                SELECT np.email_enabled, np.push_enabled, np.updated_at
                INTO v_email, v_push, v_updated
                FROM notification_preferences AS np
                WHERE np.company_id = p_company_id
                  AND np.user_id = p_user_id
                  AND np.event_type = v_event_type;

                IF NOT FOUND THEN
                    -- Use config defaults
                    v_email := {'true' if default_email else 'false'};
                    v_push := {'true' if default_push else 'false'};
                    v_updated := NULL;
                END IF;

                RETURN QUERY SELECT v_event_type, v_email, v_push, v_updated;
            END LOOP;
        END
        $function$
        """
    )

    # Partial update: only the provided fields are changed.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION notification_preference_update(
            p_company_id UUID,
            p_user_id TEXT,
            p_event_type TEXT,
            p_email_enabled BOOLEAN DEFAULT NULL,
            p_push_enabled BOOLEAN DEFAULT NULL
        ) RETURNS TABLE (
            out_event_type TEXT,
            email_enabled BOOLEAN,
            push_enabled BOOLEAN,
            updated_at TIMESTAMPTZ
        )
        LANGUAGE plpgsql
        AS $function$
        DECLARE
            v_email BOOLEAN;
            v_push BOOLEAN;
            v_updated TIMESTAMPTZ;
        BEGIN
            -- Get current values
            SELECT np.email_enabled, np.push_enabled
            INTO v_email, v_push
            FROM notification_preferences AS np
            WHERE np.company_id = p_company_id
              AND np.user_id = p_user_id
              AND np.event_type = p_event_type;

            IF NOT FOUND THEN
                -- Use config defaults for missing row
                v_email := true;
                v_push := false;
            END IF;

            -- Apply partial updates
            IF p_email_enabled IS NOT NULL THEN
                v_email := p_email_enabled;
            END IF;
            IF p_push_enabled IS NOT NULL THEN
                v_push := p_push_enabled;
            END IF;

            -- Upsert
            INSERT INTO notification_preferences (company_id, user_id, event_type, email_enabled, push_enabled, updated_at)
            VALUES (p_company_id, p_user_id, p_event_type, v_email, v_push, now())
            ON CONFLICT (company_id, user_id, event_type) DO UPDATE SET
                email_enabled = EXCLUDED.email_enabled,
                push_enabled = EXCLUDED.push_enabled,
                updated_at = now();

            -- Return the updated row
            SELECT np.event_type, np.email_enabled, np.push_enabled, np.updated_at
            INTO out_event_type, v_email, v_push, v_updated
            FROM notification_preferences AS np
            WHERE np.company_id = p_company_id
              AND np.user_id = p_user_id
              AND np.event_type = p_event_type;

            RETURN QUERY SELECT out_event_type, v_email, v_push, v_updated;
        END
        $function$
        """
    )


def downgrade() -> None:
    """Drop the notification_preferences primitives, policy and table."""
    op.execute(
        'DROP FUNCTION IF EXISTS notification_preference_update(uuid, text, text, boolean, boolean)'
    )
    op.execute('DROP FUNCTION IF EXISTS notification_preferences_get(uuid, text, jsonb)')
    op.execute(
        'DROP POLICY IF EXISTS notification_preferences_company_isolation ON notification_preferences'
    )
    op.execute('ALTER TABLE notification_preferences NO FORCE ROW LEVEL SECURITY')
    op.execute('ALTER TABLE notification_preferences DISABLE ROW LEVEL SECURITY')
    op.execute('DROP TABLE IF EXISTS notification_preferences')
