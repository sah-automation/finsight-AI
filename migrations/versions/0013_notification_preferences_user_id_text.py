"""phase 2.6: notification_preferences user_id TEXT instead of UUID

The ``notification_preferences.user_id`` column was created as UUID in
migration 0010, but the authenticated principal's ``user_id`` is an email /
identity identifier (TEXT), not a UUID. Storing it as UUID causes a cast
error on every read/write. Change the column and the two SQL function
parameters to TEXT so the principal's user id can be passed directly.

Revision ID: 0013_notification_preferences_user_id_text
Revises: 0012_add_profile_fields
Create Date: 2026-11-28
"""

from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0013_notification_preferences_user_id_text'
down_revision: str | None = '0012_add_profile_fields'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Change user_id from UUID to TEXT and recreate the SQL functions."""
    # Alter the column type. USING user_id::text is safe because the column
    # currently holds UUID values that cast cleanly to text.
    op.execute(
        """
        ALTER TABLE notification_preferences
        ALTER COLUMN user_id TYPE TEXT USING user_id::text
        """
    )

    # Recreate the read function with p_user_id as TEXT. Defaults are
    # hardcoded (email_enabled=true, push_enabled=false) to match the
    # config defaults, avoiding any JSON literal with colons that SQLAlchemy
    # would misread as bind parameters.
    op.execute(
        """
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
            FOR v_idx IN 0 .. jsonb_array_length(p_event_types) - 1 LOOP
                v_event_type := p_event_types ->> v_idx;

                SELECT np.email_enabled, np.push_enabled, np.updated_at
                INTO v_email, v_push, v_updated
                FROM notification_preferences AS np
                WHERE np.company_id = p_company_id
                  AND np.user_id = p_user_id
                  AND np.event_type = v_event_type;

                IF NOT FOUND THEN
                    v_email := true;
                    v_push := false;
                    v_updated := NULL;
                END IF;

                RETURN QUERY SELECT v_event_type, v_email, v_push, v_updated;
            END LOOP;
        END
        $function$
        """
    )

    # Recreate the update function with p_user_id as TEXT.
    # Must drop first because return type differs from 0010 (event_type vs out_event_type).
    op.execute(
        'DROP FUNCTION IF EXISTS notification_preference_update(uuid, text, text, boolean, boolean)'
    )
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
            v_event_type TEXT;
            v_email BOOLEAN;
            v_push BOOLEAN;
            v_updated TIMESTAMPTZ;
        BEGIN
            SELECT np.email_enabled, np.push_enabled
            INTO v_email, v_push
            FROM notification_preferences AS np
            WHERE np.company_id = p_company_id
              AND np.user_id = p_user_id
              AND np.event_type = p_event_type;

            IF NOT FOUND THEN
                v_email := true;
                v_push := false;
            END IF;

            IF p_email_enabled IS NOT NULL THEN
                v_email := p_email_enabled;
            END IF;
            IF p_push_enabled IS NOT NULL THEN
                v_push := p_push_enabled;
            END IF;

            INSERT INTO notification_preferences (company_id, user_id, event_type, email_enabled, push_enabled, updated_at)
            VALUES (p_company_id, p_user_id, p_event_type, v_email, v_push, now())
            ON CONFLICT (company_id, user_id, event_type) DO UPDATE SET
                email_enabled = EXCLUDED.email_enabled,
                push_enabled = EXCLUDED.push_enabled,
                updated_at = now();

            SELECT np.event_type, np.email_enabled, np.push_enabled, np.updated_at
            INTO v_event_type, v_email, v_push, v_updated
            FROM notification_preferences AS np
            WHERE np.company_id = p_company_id
              AND np.user_id = p_user_id
              AND np.event_type = p_event_type;

            RETURN QUERY SELECT v_event_type, v_email, v_push, v_updated;
        END
        $function$
        """
    )


def downgrade() -> None:
    """Revert user_id back to UUID and restore UUID function parameters."""
    op.execute(
        """
        ALTER TABLE notification_preferences
        ALTER COLUMN user_id TYPE UUID USING user_id::uuid
        """
    )
    op.execute(
        'DROP FUNCTION IF EXISTS notification_preference_update(uuid, text, text, boolean, boolean)'
    )
    op.execute('DROP FUNCTION IF EXISTS notification_preferences_get(uuid, text, jsonb)')
    op.execute(
        """
        CREATE OR REPLACE FUNCTION notification_preferences_get(
            p_company_id UUID,
            p_user_id UUID,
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
            FOR v_idx IN 0 .. jsonb_array_length(p_event_types) - 1 LOOP
                v_event_type := p_event_types ->> v_idx;

                SELECT np.email_enabled, np.push_enabled, np.updated_at
                INTO v_email, v_push, v_updated
                FROM notification_preferences AS np
                WHERE np.company_id = p_company_id
                  AND np.user_id = p_user_id
                  AND np.event_type = v_event_type;

                IF NOT FOUND THEN
                    v_email := true;
                    v_push := false;
                    v_updated := NULL;
                END IF;

                RETURN QUERY SELECT v_event_type, v_email, v_push, v_updated;
            END LOOP;
        END
        $function$
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION notification_preference_update(
            p_company_id UUID,
            p_user_id UUID,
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
            SELECT np.email_enabled, np.push_enabled
            INTO v_email, v_push
            FROM notification_preferences AS np
            WHERE np.company_id = p_company_id
              AND np.user_id = p_user_id
              AND np.event_type = p_event_type;

            IF NOT FOUND THEN
                v_email := true;
                v_push := false;
            END IF;

            IF p_email_enabled IS NOT NULL THEN
                v_email := p_email_enabled;
            END IF;
            IF p_push_enabled IS NOT NULL THEN
                v_push := p_push_enabled;
            END IF;

            INSERT INTO notification_preferences (company_id, user_id, event_type, email_enabled, push_enabled, updated_at)
            VALUES (p_company_id, p_user_id, p_event_type, v_email, v_push, now())
            ON CONFLICT (company_id, user_id, event_type) DO UPDATE SET
                email_enabled = EXCLUDED.email_enabled,
                push_enabled = EXCLUDED.push_enabled,
                updated_at = now();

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
