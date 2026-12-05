"""Add invitation_code and invitation_expires_at to users table

Adds secure one-time invitation code for company_admin onboarding.
The code is a 32-char hex string (256-bit entropy) with 7-day expiry.

Revision ID: 0014_add_invitation_code
Revises: 0013_notification_preferences_user_id_text
Create Date: 2026-12-05
"""

from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0014_add_invitation_code'
down_revision: str | None = '0013_notification_preferences_user_id_text'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add invitation_code and invitation_expires_at columns with index."""
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN invitation_code VARCHAR(64),
        ADD COLUMN invitation_expires_at TIMESTAMPTZ
        """
    )
    op.execute(
        """
        CREATE INDEX ix_users_invitation_code ON users (invitation_code)
        WHERE invitation_code IS NOT NULL
        """
    )


def downgrade() -> None:
    """Remove invitation_code and invitation_expires_at columns."""
    op.execute('DROP INDEX IF EXISTS ix_users_invitation_code')
    op.execute(
        """
        ALTER TABLE users
        DROP COLUMN IF EXISTS invitation_code,
        DROP COLUMN IF EXISTS invitation_expires_at
        """
    )
