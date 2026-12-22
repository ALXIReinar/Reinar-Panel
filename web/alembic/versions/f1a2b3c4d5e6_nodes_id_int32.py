"""Перевод nodes.id и nodes_protocols.node_id из SMALLINT (int16) в INTEGER (int32)."""

from alembic import op

revision = 'f1a2b3c4d5e6'
down_revision = 'e8c1f4a9b2d3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE nodes_protocols DROP CONSTRAINT nodes_protocols_node_id_fkey")
    op.execute("ALTER TABLE nodes ALTER COLUMN id TYPE INTEGER")
    op.execute("ALTER SEQUENCE nodes_id_seq AS integer MAXVALUE 2147483647")
    op.execute("ALTER TABLE nodes_protocols ALTER COLUMN node_id TYPE INTEGER")
    op.execute(
        """
        ALTER TABLE nodes_protocols
        ADD CONSTRAINT nodes_protocols_node_id_fkey
        FOREIGN KEY (node_id) REFERENCES nodes(id) ON DELETE CASCADE
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE nodes_protocols DROP CONSTRAINT nodes_protocols_node_id_fkey")
    op.execute("ALTER TABLE nodes_protocols ALTER COLUMN node_id TYPE SMALLINT")
    op.execute("ALTER TABLE nodes ALTER COLUMN id TYPE SMALLINT")
    op.execute("ALTER SEQUENCE nodes_id_seq AS smallint MAXVALUE 32767")
    op.execute(
        """
        ALTER TABLE nodes_protocols
        ADD CONSTRAINT nodes_protocols_node_id_fkey
        FOREIGN KEY (node_id) REFERENCES nodes(id) ON DELETE CASCADE
        """
    )
