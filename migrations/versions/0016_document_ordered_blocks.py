"""Ordered document blocks with chunk-to-block link (release 1 of Group 2).

Revision ID: 0016_document_ordered_blocks
Revises: 0015_update_users_role_check
Create Date: 2026-12-24 00:00:00.000000

Blocks are stored in the same transaction as the document version. The table is
partitioned by company_id with RLS as the second lock, matching D1 rules.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from alembic import op

if TYPE_CHECKING:
    from collections.abc import Sequence

revision: str = '0016_document_ordered_blocks'
down_revision: str | None = '0015_update_users_role_check'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = 'document_ordered_blocks'
_POLICY = 'document_ordered_blocks_company_isolation'


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE IF NOT EXISTS {_TABLE} (
            id uuid NOT NULL DEFAULT gen_random_uuid(),
            company_id uuid NOT NULL REFERENCES companies (id) ON DELETE CASCADE,
            document_id uuid,
            version_id uuid,
            block_order integer NOT NULL,
            block_type text NOT NULL CHECK (block_type IN ('paragraph', 'heading', 'table')),
            text text,
            heading_level integer CHECK (heading_level BETWEEN 1 AND 3),
            start_char integer NOT NULL,
            end_char integer NOT NULL,
            table_id text,
            table_row_start integer,
            table_row_end integer,
            page_number integer,
            chunk_id text,
            chunk_body_start integer,
            chunk_body_end integer,
            first_block_order integer,
            last_block_order integer,
            section_heading text,
            is_active boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            FOREIGN KEY (document_id, company_id)
                REFERENCES documents (id, company_id) ON DELETE CASCADE,
            FOREIGN KEY (version_id, company_id)
                REFERENCES document_versions (id, company_id) ON DELETE CASCADE,
            CONSTRAINT uq_document_ordered_blocks_order
                UNIQUE (company_id, version_id, block_order),
            CONSTRAINT ck_document_ordered_blocks_offsets
                CHECK (start_char >= 0 AND end_char >= start_char),
            CONSTRAINT ck_document_ordered_blocks_table_ref CHECK (
                (block_type = 'table' AND table_id IS NOT NULL AND start_char = end_char)
                OR (block_type <> 'table' AND table_id IS NULL)
            ),
            PRIMARY KEY (id, company_id)
        ) PARTITION BY LIST (company_id)
        """
    )
    op.execute(
        f'CREATE INDEX IF NOT EXISTS ix_{_TABLE}_company_version_order '
        f'ON {_TABLE} (company_id, version_id, block_order)'
    )
    op.execute(
        f'CREATE INDEX IF NOT EXISTS ix_{_TABLE}_company_version_chunk '
        f'ON {_TABLE} (company_id, version_id, chunk_id)'
    )
    op.execute(
        f'CREATE INDEX IF NOT EXISTS ix_{_TABLE}_company_document '
        f'ON {_TABLE} (company_id, document_id)'
    )
    op.execute(f'ALTER TABLE {_TABLE} ENABLE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE {_TABLE} FORCE ROW LEVEL SECURITY')
    op.execute(f'DROP POLICY IF EXISTS {_POLICY} ON {_TABLE}')
    op.execute(
        f'CREATE POLICY {_POLICY} ON {_TABLE} '
        "USING (company_id = current_setting('app.company_id', true)::uuid) "
        "WITH CHECK (company_id = current_setting('app.company_id', true)::uuid)"
    )
    op.execute(
        f"""
        DO $$
        DECLARE
            company_uuid uuid;
            partition_name text;
            app_role text := current_user;
        BEGIN
            EXECUTE format(
                'GRANT SELECT, INSERT, UPDATE, DELETE ON {_TABLE} TO %I', app_role
            );
            FOR company_uuid IN SELECT id FROM companies LOOP
                partition_name := '{_TABLE}_company_' || replace(company_uuid::text, '-', '');
                EXECUTE format(
                    'CREATE TABLE IF NOT EXISTS %I PARTITION OF {_TABLE} '
                    'FOR VALUES IN (%L)', partition_name, company_uuid::text
                );
                EXECUTE format(
                    'CREATE INDEX IF NOT EXISTS ix_%I_company_version_order '
                    'ON %I (company_id, version_id, block_order)',
                    partition_name, partition_name
                );
                EXECUTE format(
                    'CREATE INDEX IF NOT EXISTS ix_%I_company_version_chunk '
                    'ON %I (company_id, version_id, chunk_id)',
                    partition_name, partition_name
                );
                EXECUTE format(
                    'GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO %I', partition_name, app_role
                );
            END LOOP;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute(f'DROP POLICY IF EXISTS {_POLICY} ON {_TABLE}')
    op.execute(f'ALTER TABLE {_TABLE} NO FORCE ROW LEVEL SECURITY')
    op.execute(f'ALTER TABLE {_TABLE} DISABLE ROW LEVEL SECURITY')
    op.execute(f'DROP TABLE IF EXISTS {_TABLE} CASCADE')
