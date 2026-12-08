"""Update users role check constraint to use company_admin instead of system_admin

This migration updates the CHECK constraint on the users.role column to replace
'system_admin' with 'company_admin' (the new role after the system_admin split).

Revision ID: 0015_update_users_role_check
Revises: 0014_add_invitation_code
Create Date: 2026-12-06

"""

from __future__ import annotations

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '0015_update_users_role_check'
down_revision: str = '0014_add_invitation_code'
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    # Drop the old constraint and add the new one
    op.execute('ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check')

    # Add the new constraint with the updated role list
    op.execute("""
        ALTER TABLE users ADD CONSTRAINT users_role_check
        CHECK (role IN (
            'executive_leadership',
            'corporate_finance_planners',
            'audit_compliance',
            'company_admin'
        ))
    """)


def downgrade() -> None:
    # Drop the constraint FIRST (it currently allows company_admin but not system_admin)
    # Then update data, then add the new constraint
    op.execute('ALTER TABLE users DROP CONSTRAINT IF EXISTS users_role_check')

    # Migrate any company_admin roles back to system_admin
    op.execute("""
        UPDATE users SET role = 'system_admin' WHERE role = 'company_admin'
    """)

    # Add the old constraint with system_admin
    op.execute("""
        ALTER TABLE users ADD CONSTRAINT users_role_check
        CHECK (role IN (
            'executive_leadership',
            'corporate_finance_planners',
            'audit_compliance',
            'system_admin'
        ))
    """)
