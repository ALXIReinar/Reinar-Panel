"""Идентификаторы заказа без привязки к жизненному циклу оффера и подтверждение метрик."""

import sqlalchemy as sa
from alembic import op

revision = '73a08e55c204'
down_revision = '0d7a8f423c15'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pay_orders', sa.Column('sub_plan_id', sa.Integer()))
    op.add_column('pay_orders', sa.Column('offer_id', sa.BigInteger()))
    op.add_column('pay_orders', sa.Column('payment_token_hash', sa.String(64)))
    op.add_column('nodes_protocols', sa.Column('metrics_ack', sa.String(32)))


def downgrade() -> None:
    op.drop_column('nodes_protocols', 'metrics_ack')
    op.drop_column('pay_orders', 'payment_token_hash')
    op.drop_column('pay_orders', 'offer_id')
    op.drop_column('pay_orders', 'sub_plan_id')
