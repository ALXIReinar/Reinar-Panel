import os
import subprocess
import sys
from uuid import uuid4

import asyncpg
import pytest

from web.config_dir.config import env


@pytest.mark.asyncio
@pytest.mark.parametrize('upgrade', [False, True])
async def test_review_migration(upgrade):
    assert env.pg_db.startswith('test_')
    name = 'test_upgrade_' + uuid4().hex
    params = dict(user=env.pg_admin, password=env.pg_admin_password, host=env.pg_host, port=env.pg_port)
    admin = await asyncpg.connect(**params, database=env.pg_db)

    def migrate(revision):
        subprocess.run(
            [sys.executable, '-m', 'alembic', '-c', 'web/alembic.ini', 'upgrade', revision],
            env=dict(
                os.environ,
                PG_DB=name,
                PG_ADMIN=env.pg_admin,
                PG_ADMIN_PASSWORD=env.pg_admin_password,
                PG_PORT=str(env.pg_port),
                PG_HOST=env.pg_host,
            ),
            check=True,
        )

    await admin.execute(f'CREATE DATABASE {name}')
    try:
        db = await asyncpg.connect(**params, database=name)
        try:
            if upgrade:
                migrate('0d7a8f423c15')
                await db.execute("INSERT INTO online_statuses (title) VALUES ('offline')")
                await db.execute("INSERT INTO users (tg_id) VALUES (1001)")
                await db.execute("""INSERT INTO pay_orders(user_id,status,cost,infinite_expire,infinite_traffic)
                                   SELECT id,NULL,555,false,false FROM users""")
                with pytest.raises(subprocess.CalledProcessError):
                    migrate('head')
                assert await db.fetchval('SELECT cost FROM pay_orders') == 555
                migrate('73a08e55c204')
                # Сверенные идентификаторы известны только в этой фикстуре.
                await db.execute('UPDATE pay_orders SET sub_plan_id=24, offer_id=42')
            migrate('head')
            assert await db.fetchval('SELECT version_num FROM alembic_version') == 'a9e3b5c7d1f2'
            # Проверка колонок и индекса sub_nodes_outbox (retry_count, next_retry_at, last_error)
            outbox_cols = await db.fetch("""
                SELECT column_name, data_type, is_nullable, column_default
                FROM information_schema.columns
                WHERE table_name = 'sub_nodes_outbox'
                  AND column_name IN ('retry_count', 'next_retry_at', 'last_error')
            """)
            assert {r['column_name']: (r['data_type'], r['is_nullable'], r['column_default']) for r in outbox_cols} == {
                'retry_count': ('smallint', 'NO', '0'),
                'next_retry_at': ('timestamp with time zone', 'YES', None),
                'last_error': ('text', 'YES', None),
            }
            assert (
                await db.fetchval(
                    "SELECT 1 FROM pg_indexes WHERE tablename = 'sub_nodes_outbox' AND indexname = 'sub_nodes_outbox_retry_idx'"
                )
                == 1
            )
            # Проверка удаления полных UNIQUE на users(tg_id, tg_username) и сохранения частичных индексов
            dropped_user_uqs = await db.fetch("""
                SELECT conname FROM pg_constraint
                WHERE conrelid = 'users'::regclass
                  AND conname IN ('users_tg_id_key', 'users_tg_username_key')
            """)
            assert dropped_user_uqs == []
            # Проверка nodes.updated_at -> timestamptz и дефолтов sub_plans
            nodes_updated_type = await db.fetchval("""
                SELECT data_type FROM information_schema.columns
                WHERE table_name = 'nodes' AND column_name = 'updated_at'
            """)
            assert nodes_updated_type == 'timestamp with time zone'
            sub_plans_defaults = await db.fetch("""
                SELECT column_name, column_default FROM information_schema.columns
                WHERE table_name = 'sub_plans' AND column_name IN ('is_active', 'description')
            """)
            assert dict(sub_plans_defaults) == {
                'is_active': 'false',
                'description': "''::character varying",
            }
            node_id_types = await db.fetch("""
                SELECT table_name, data_type
                FROM information_schema.columns
                WHERE (table_name = 'nodes' AND column_name = 'id')
                   OR (table_name = 'nodes_protocols' AND column_name = 'node_id')
            """)
            assert dict(node_id_types) == {'nodes': 'integer', 'nodes_protocols': 'integer'}
            cores = await db.fetch('SELECT slug, is_system FROM nodes_cores ORDER BY id')
            assert [(r['slug'], r['is_system']) for r in cores] == [
                ('xray', True),
                ('singbox', True),
                ('amneziawg', True),
                ('hysteria', True),
            ]
            jsonb_cols = await db.fetch("""
                SELECT table_name, column_name, is_nullable, column_default
                FROM information_schema.columns
                WHERE (table_name = 'proto_templates' AND column_name IN ('required_user_data_obj', 'constant_user_data_obj', 'probe_data'))
                   OR (table_name = 'nodes_protocols' AND column_name = 'constant_node_data_obj')
            """)
            assert {
                (r['table_name'], r['column_name']): (r['is_nullable'], r['column_default']) for r in jsonb_cols
            } == {
                ('proto_templates', 'required_user_data_obj'): ('NO', "'{}'::jsonb"),
                ('proto_templates', 'constant_user_data_obj'): ('NO', "'{}'::jsonb"),
                ('proto_templates', 'probe_data'): ('NO', "'{}'::jsonb"),
                ('nodes_protocols', 'constant_node_data_obj'): ('NO', "'{}'::jsonb"),
            }
            assert not await db.fetch('SELECT metrics_ack FROM nodes_protocols')
            fields = await db.fetch("""SELECT column_name, is_nullable FROM information_schema.columns
                WHERE table_name='pay_orders' AND column_name IN ('sub_plan_id','offer_id','payment_token_hash')""")
            assert dict(fields) == {'sub_plan_id': 'NO', 'offer_id': 'NO'}
            keys = await db.fetch("""SELECT conname, confdeltype::text FROM pg_constraint
                WHERE conname IN ('user_subs_order_id_fkey','user_subs_sub_plan_id_fkey')""")
            assert dict(keys) == {'user_subs_order_id_fkey': 'r', 'user_subs_sub_plan_id_fkey': 'r'}
            assert not await db.fetchval("""SELECT count(*) FROM pg_constraint
                WHERE conrelid='pay_orders'::regclass AND confrelid IN ('sub_plans'::regclass, 'sub_plan_offers'::regclass)""")
            if upgrade:
                assert tuple(await db.fetchrow('SELECT cost,sub_plan_id,offer_id FROM pay_orders')) == (555, 24, 42)
            # Проверка: удалённый и активный пользователь могут иметь одинаковые tg_id и tg_username
            if not upgrade:
                await db.execute("INSERT INTO online_statuses (title) VALUES ('offline')")
            await db.execute("INSERT INTO users (tg_id, tg_username, is_deleted) VALUES (777001, 'reused_name', true)")
            await db.execute("INSERT INTO users (tg_id, tg_username, is_deleted) VALUES (777001, 'reused_name', false)")
            with pytest.raises(asyncpg.UniqueViolationError):
                await db.execute(
                    "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES (777001, 'other_name', false)"
                )
            # Проверка триггера record_sub_node_operation_revisions: старый event_id не откатывает новый
            node_id = await db.fetchval("INSERT INTO nodes (ip, api_port) VALUES ('10.1.1.1', 8000) RETURNING id")
            vnode_id = await db.fetchval(
                "INSERT INTO nodes_protocols (node_id, title) VALUES ($1, 'v1') RETURNING id", node_id
            )
            await db.execute(
                """
                INSERT INTO sub_nodes_outbox (id, user_uuid, operation, user_sub_id, node_proto_id)
                OVERRIDING SYSTEM VALUE VALUES (100, 'u1', 1, 9001, $1)
                """,
                vnode_id,
            )
            await db.execute(
                """
                INSERT INTO sub_nodes_outbox (id, user_uuid, operation, user_sub_id, node_proto_id)
                OVERRIDING SYSTEM VALUE VALUES (50, 'u1', 2, 9001, $1)
                """,
                vnode_id,
            )
            rev_row = await db.fetchrow(
                "SELECT event_id, revision FROM sub_node_operation_revisions WHERE node_proto_id = $1 AND user_sub_id = 9001",
                vnode_id,
            )
            assert (rev_row['event_id'], rev_row['revision']) == (100, 1)
        finally:
            await db.close()
    finally:
        await admin.execute(f'DROP DATABASE {name}')
        await admin.close()
