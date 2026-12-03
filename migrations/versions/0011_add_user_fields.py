"""add user fields for MFA, status, last_active

Revision ID: 0011_add_user_fields
Revises: 0010_notification_preferences
Create Date: 2026-11-26

"""

from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0011_add_user_fields'
down_revision: str = '0010_notification_preferences'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add mfa_status, status, last_active columns to users table."""
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS mfa_status text NOT NULL DEFAULT 'not_set_up'
            CHECK (mfa_status IN ('enabled', 'required_not_setup', 'not_set_up'))
        """
    )
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS status text NOT NULL DEFAULT 'invited'
            CHECK (status IN ('active', 'invited', 'inactive'))
        """
    )
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS last_active timestamptz
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS ix_users_company_status ON users (company_id, status)
        """
    )


def downgrade() -> None:
    """Remove mfa_status, status, last_active columns from users table."""
    op.execute('DROP INDEX IF EXISTS ix_users_company_status')
    op.execute('ALTER TABLE users DROP COLUMN IF EXISTS last_active')
    op.execute('ALTER TABLE users DROP COLUMN IF EXISTS status')
    op.execute('ALTER TABLE users DROP COLUMN IF EXISTS mfa_status')
