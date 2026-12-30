"""Ревью Stream 1: ретраи outbox, частичные UNIQUE users, триггер ревизий, nodes.updated_at, дефолты sub_plans."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a9e3b5c7d1f2'
down_revision: str | Sequence[str] | None = 'f1a2b3c4d5e6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. sub_nodes_outbox: колонки backoff-ретраев и индекс для кроны
    op.add_column(
        'sub_nodes_outbox',
        sa.Column('retry_count', sa.SmallInteger(), nullable=False, server_default=sa.text('0')),
    )
    op.add_column(
        'sub_nodes_outbox',
        sa.Column('next_retry_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'sub_nodes_outbox',
        sa.Column('last_error', sa.Text(), nullable=True),
    )
    op.create_index(
        'sub_nodes_outbox_retry_idx',
        'sub_nodes_outbox',
        ['is_retried', 'next_retry_at'],
    )

    # 2. users: удаляем полные UNIQUE на tg_id и tg_username (оставляем частичные индексы WHERE is_deleted = false)
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_tg_id_key")
    op.execute("ALTER TABLE users DROP CONSTRAINT IF EXISTS users_tg_username_key")

    # 3. Триггер ревизий outbox: не допускаем откат event_id на более старое событие
    op.execute(
        """
        CREATE OR REPLACE FUNCTION record_sub_node_operation_revisions() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO sub_node_operation_revisions AS current (node_proto_id, user_sub_id, event_id, revision)
            SELECT DISTINCT ON (node_proto_id, user_sub_id) node_proto_id, user_sub_id, id, 1
            FROM inserted_events
            ORDER BY node_proto_id, user_sub_id, id DESC
            ON CONFLICT (node_proto_id, user_sub_id) DO UPDATE
            SET event_id = EXCLUDED.event_id, revision = current.revision + 1
            WHERE EXCLUDED.event_id > current.event_id;
            RETURN NULL;
        END;
        $$
        """
    )

    # 4. nodes.updated_at: timetz -> timestamptz
    op.execute("ALTER TABLE nodes ALTER COLUMN updated_at DROP DEFAULT")
    op.execute("ALTER TABLE nodes ALTER COLUMN updated_at TYPE TIMESTAMPTZ USING (CURRENT_DATE + updated_at)")
    op.execute("ALTER TABLE nodes ALTER COLUMN updated_at SET DEFAULT now()")

    # 5. sub_plans: дефолты is_active и description в соответствии с models.py
    op.execute("ALTER TABLE sub_plans ALTER COLUMN is_active SET DEFAULT false")
    op.execute("ALTER TABLE sub_plans ALTER COLUMN description SET DEFAULT ''::character varying")


def downgrade() -> None:
    op.execute("ALTER TABLE sub_plans ALTER COLUMN description DROP DEFAULT")
    op.execute("ALTER TABLE sub_plans ALTER COLUMN is_active DROP DEFAULT")

    op.execute("ALTER TABLE nodes ALTER COLUMN updated_at DROP DEFAULT")
    op.execute("ALTER TABLE nodes ALTER COLUMN updated_at TYPE TIMETZ USING (updated_at::timetz)")
    op.execute("ALTER TABLE nodes ALTER COLUMN updated_at SET DEFAULT now()")

    op.execute(
        """
        CREATE OR REPLACE FUNCTION record_sub_node_operation_revisions() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            INSERT INTO sub_node_operation_revisions AS current (node_proto_id, user_sub_id, event_id, revision)
            SELECT DISTINCT ON (node_proto_id, user_sub_id) node_proto_id, user_sub_id, id, 1
            FROM inserted_events
            ORDER BY node_proto_id, user_sub_id, id DESC
            ON CONFLICT (node_proto_id, user_sub_id) DO UPDATE
            SET event_id = EXCLUDED.event_id, revision = current.revision + 1;
            RETURN NULL;
        END;
        $$
        """
    )

    op.create_unique_constraint('users_tg_username_key', 'users', ['tg_username'])
    op.create_unique_constraint('users_tg_id_key', 'users', ['tg_id'])

    op.drop_index('sub_nodes_outbox_retry_idx', table_name='sub_nodes_outbox')
    op.drop_column('sub_nodes_outbox', 'last_error')
    op.drop_column('sub_nodes_outbox', 'next_retry_at')
    op.drop_column('sub_nodes_outbox', 'retry_count')
