"""Волна 4: справочник ядер nodes_cores, country_code, заметки подписок, категории whitelist, device_id, B-18 и B-19."""

import sqlalchemy as sa
from alembic import op

revision = 'e8c1f4a9b2d3'
down_revision = 'a7c9e2f1b4d8'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE nodes_cores (
            id SMALLINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            slug VARCHAR(32) NOT NULL UNIQUE,
            title VARCHAR(64) NOT NULL,
            is_system BOOLEAN NOT NULL DEFAULT false
        )
    """)
    op.execute("""
        INSERT INTO nodes_cores (id, slug, title, is_system)
        OVERRIDING SYSTEM VALUE
        VALUES
            (1, 'xray', 'Xray', true),
            (2, 'singbox', 'Sing-box', true),
            (3, 'amneziawg', 'AmneziaWG', true),
            (4, 'hysteria', 'Hysteria2', true)
        ON CONFLICT (slug) DO NOTHING
    """)
    op.execute("""
        SELECT setval(
            pg_get_serial_sequence('nodes_cores', 'id'),
            COALESCE((SELECT MAX(id) FROM nodes_cores), 1),
            true
        )
    """)

    op.add_column('proto_templates', sa.Column('core_id', sa.SmallInteger(), nullable=True))
    op.execute("""
        UPDATE proto_templates pt
        SET core_id = COALESCE(
            (SELECT nc.id FROM nodes_cores nc WHERE nc.slug = lower(split_part(pt.title, '-', 1))),
            (SELECT nc.id FROM nodes_cores nc WHERE nc.slug = 'xray'),
            (SELECT nc.id FROM nodes_cores nc ORDER BY nc.id LIMIT 1)
        )
        WHERE pt.core_id IS NULL
    """)
    op.execute("""
        ALTER TABLE proto_templates
            ALTER COLUMN core_id SET DEFAULT 1,
            ALTER COLUMN core_id SET NOT NULL,
            ADD CONSTRAINT proto_templates_core_id_fkey
                FOREIGN KEY (core_id) REFERENCES nodes_cores(id) ON DELETE RESTRICT
    """)
    op.execute("CREATE INDEX proto_templates_core_id_idx ON proto_templates USING btree (core_id)")

    op.add_column('nodes', sa.Column('country_code', sa.String(length=2), nullable=True))
    op.add_column('user_subs', sa.Column('note', sa.String(length=255), nullable=True))
    op.add_column(
        'whitelist_commands',
        sa.Column(
            'category', sa.String(length=32), nullable=False, server_default=sa.text("'general'::character varying")
        ),
    )
    op.execute("""
        UPDATE whitelist_commands SET category = CASE command
            WHEN 'systemctl' THEN 'services'
            WHEN 'journalctl' THEN 'services'
            WHEN 'xray' THEN 'core'
            WHEN 'netstat' THEN 'network'
            WHEN 'ss' THEN 'network'
            WHEN 'ip' THEN 'network'
            WHEN 'ping' THEN 'network'
            WHEN 'ps' THEN 'diagnostics'
            WHEN 'df' THEN 'diagnostics'
            WHEN 'hostname' THEN 'diagnostics'
            ELSE category
        END
        WHERE category = 'general';
    """)

    op.add_column('sessions_admins', sa.Column('device_id', sa.String(length=64), nullable=True))
    op.add_column('sessions_admins', sa.Column('device_label', sa.String(length=128), nullable=True))
    op.execute("""
        CREATE INDEX sessions_admins_admin_device_idx
        ON sessions_admins (admin_id, device_id)
        WHERE device_id IS NOT NULL;
    """)

    op.add_column(
        'sub_plans',
        sa.Column('hide_config_settings', sa.Boolean(), nullable=False, server_default=sa.text('false')),
    )

    op.add_column(
        'nodes_protocols',
        sa.Column('is_verified', sa.Boolean(), nullable=False, server_default=sa.text('false')),
    )
    op.add_column(
        'nodes_protocols',
        sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column('nodes_protocols', 'verified_at')
    op.drop_column('nodes_protocols', 'is_verified')
    op.drop_column('sub_plans', 'hide_config_settings')
    op.execute('DROP INDEX IF EXISTS sessions_admins_admin_device_idx')
    op.drop_column('sessions_admins', 'device_label')
    op.drop_column('sessions_admins', 'device_id')
    op.drop_column('whitelist_commands', 'category')
    op.drop_column('user_subs', 'note')
    op.drop_column('nodes', 'country_code')
    op.execute('DROP INDEX IF EXISTS proto_templates_core_id_idx')
    op.drop_constraint('proto_templates_core_id_fkey', 'proto_templates', type_='foreignkey')
    op.drop_column('proto_templates', 'core_id')
    op.drop_table('nodes_cores')
