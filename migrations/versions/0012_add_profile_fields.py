"""add identity linkage and profile fields to users

Revision ID: 0012_add_profile_fields
Revises: 0011_add_user_fields
Create Date: 2026-11-27

"""

from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0012_add_profile_fields'
down_revision: str = '0011_add_user_fields'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add identity_id, name and photo_key, with per-company identity uniqueness."""
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS identity_id text
        """
    )
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS name text NOT NULL DEFAULT ''
        """
    )
    op.execute(
        """
        ALTER TABLE users
        ADD COLUMN IF NOT EXISTS photo_key text
        """
    )
    op.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS uq_users_company_identity
        ON users (company_id, identity_id) WHERE identity_id IS NOT NULL
        """
    )


def downgrade() -> None:
    """Remove the profile fields and their identity index."""
    op.execute('DROP INDEX IF EXISTS uq_users_company_identity')
    op.execute('ALTER TABLE users DROP COLUMN IF EXISTS photo_key')
    op.execute('ALTER TABLE users DROP COLUMN IF EXISTS name')
    op.execute('ALTER TABLE users DROP COLUMN IF EXISTS identity_id')
