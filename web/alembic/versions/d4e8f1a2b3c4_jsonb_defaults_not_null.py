"""Задать NOT NULL DEFAULT '{}'::jsonb для JSONB-полей суперобъекта пользователя и констант ноды."""

from alembic import op

revision = 'd4e8f1a2b3c4'
down_revision = 'cf5410ae9281'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE proto_templates SET required_user_data_obj = '{}'::jsonb WHERE required_user_data_obj IS NULL")
    op.execute("UPDATE proto_templates SET constant_user_data_obj = '{}'::jsonb WHERE constant_user_data_obj IS NULL")
    op.execute("UPDATE nodes_protocols SET constant_node_data_obj = '{}'::jsonb WHERE constant_node_data_obj IS NULL")
    op.execute("""
        ALTER TABLE proto_templates
            ALTER COLUMN required_user_data_obj SET DEFAULT '{}'::jsonb,
            ALTER COLUMN required_user_data_obj SET NOT NULL,
            ALTER COLUMN constant_user_data_obj SET DEFAULT '{}'::jsonb,
            ALTER COLUMN constant_user_data_obj SET NOT NULL
    """)
    op.execute("""
        ALTER TABLE nodes_protocols
            ALTER COLUMN constant_node_data_obj SET DEFAULT '{}'::jsonb,
            ALTER COLUMN constant_node_data_obj SET NOT NULL
    """)


def downgrade() -> None:
    op.execute("ALTER TABLE nodes_protocols ALTER COLUMN constant_node_data_obj DROP NOT NULL")
    op.execute("""
        ALTER TABLE proto_templates
            ALTER COLUMN constant_user_data_obj DROP NOT NULL,
            ALTER COLUMN required_user_data_obj DROP NOT NULL,
            ALTER COLUMN required_user_data_obj DROP DEFAULT
    """)
