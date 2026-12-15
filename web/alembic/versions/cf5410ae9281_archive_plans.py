"""Архив тарифов и обязательные реквизиты заказа."""

from alembic import op

revision = 'cf5410ae9281'
down_revision = '73a08e55c204'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (SELECT FROM pay_orders WHERE sub_plan_id IS NULL OR offer_id IS NULL) THEN
                RAISE EXCEPTION 'До обновления сверьте sub_plan_id и offer_id старых заказов с источником платежей';
            END IF;
        ALTER TABLE pay_orders ALTER COLUMN sub_plan_id SET NOT NULL,
            ALTER COLUMN offer_id SET NOT NULL, DROP COLUMN payment_token_hash;
        ALTER TABLE sub_plans ADD COLUMN is_deleted boolean NOT NULL DEFAULT false,
            DROP CONSTRAINT sub_plans_title_key;
        DROP INDEX sub_plans_position_idx;
        CREATE UNIQUE INDEX sub_plans_title_key ON sub_plans(title) WHERE NOT is_deleted;
        CREATE UNIQUE INDEX sub_plans_position_idx ON sub_plans(position) WHERE is_active AND NOT is_deleted;
        ALTER TABLE user_subs DROP CONSTRAINT user_subs_order_id_fkey,
            ADD CONSTRAINT user_subs_order_id_fkey FOREIGN KEY(order_id) REFERENCES pay_orders(id) ON DELETE RESTRICT;
        END $$;
    """)


def downgrade() -> None:
    op.execute("""
        DO $$ BEGIN
        ALTER TABLE user_subs DROP CONSTRAINT user_subs_order_id_fkey,
            ADD CONSTRAINT user_subs_order_id_fkey FOREIGN KEY(order_id) REFERENCES pay_orders(id) ON DELETE CASCADE;
        DROP INDEX sub_plans_title_key;
        DROP INDEX sub_plans_position_idx;
        ALTER TABLE sub_plans ADD CONSTRAINT sub_plans_title_key UNIQUE(title), DROP COLUMN is_deleted;
        CREATE UNIQUE INDEX sub_plans_position_idx ON sub_plans(position) WHERE is_active;
        ALTER TABLE pay_orders ALTER COLUMN sub_plan_id DROP NOT NULL,
            ALTER COLUMN offer_id DROP NOT NULL, ADD COLUMN payment_token_hash varchar(64);
        END $$;
    """)
