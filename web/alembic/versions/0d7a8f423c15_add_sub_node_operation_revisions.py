"""Хранение последней ревизии операции для пары нода–подписка."""

import sqlalchemy as sa
from alembic import op

revision = '0d7a8f423c15'
down_revision = '124b4d493d15'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Удаление подписки создаёт событие delete в том же запросе. Оно должно дожить до ACK.
    op.drop_constraint('sub_nodes_outbox_user_sub_id_fkey', 'sub_nodes_outbox', type_='foreignkey')
    op.create_table(
        'sub_node_operation_revisions',
        sa.Column(
            'node_proto_id', sa.Integer(), sa.ForeignKey('nodes_protocols.id', ondelete='CASCADE'), primary_key=True
        ),
        sa.Column('user_sub_id', sa.BigInteger(), primary_key=True),
        sa.Column('event_id', sa.BigInteger(), nullable=False),
        sa.Column('revision', sa.BigInteger(), nullable=False),
    )
    op.execute("""
        INSERT INTO sub_node_operation_revisions (node_proto_id, user_sub_id, event_id, revision)
        SELECT DISTINCT ON (node_proto_id, user_sub_id) node_proto_id, user_sub_id, id, 1
        FROM sub_nodes_outbox
        ORDER BY node_proto_id, user_sub_id, id DESC
    """)
    op.execute("""
        CREATE FUNCTION record_sub_node_operation_revisions() RETURNS trigger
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
    """)
    op.execute("""
        CREATE TRIGGER remember_sub_node_operation_revisions
        AFTER INSERT ON sub_nodes_outbox
        REFERENCING NEW TABLE AS inserted_events
        FOR EACH STATEMENT EXECUTE FUNCTION record_sub_node_operation_revisions()
    """)


def downgrade() -> None:
    op.create_foreign_key(
        'sub_nodes_outbox_user_sub_id_fkey',
        'sub_nodes_outbox',
        'user_subs',
        ['user_sub_id'],
        ['id'],
        ondelete='CASCADE',
    )
    op.execute("DROP TRIGGER remember_sub_node_operation_revisions ON sub_nodes_outbox")
    op.execute("DROP FUNCTION record_sub_node_operation_revisions()")
    op.drop_table('sub_node_operation_revisions')
