"""Добавить JSONB-столбец proto_templates.probe_data (NOT NULL DEFAULT '{}'::jsonb) для пробинга шаблонов."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = 'a7c9e2f1b4d8'
down_revision = 'd4e8f1a2b3c4'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'proto_templates',
        sa.Column('probe_data', JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False),
    )


def downgrade() -> None:
    op.drop_column('proto_templates', 'probe_data')
