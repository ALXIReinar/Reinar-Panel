"""Интеграционные TDD-тесты правок Stream 1 в sub_plans_sql.py и users_sql.py."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from web.data.sql_queries.sub_plans_sql import SubPlansQueries
from web.data.sql_queries.users_sql import UsersQueries
from web.schemas.user_schema import UserSubAddItem

pytestmark = pytest.mark.asyncio


async def _create_vnode(conn, suffix: str, *, active: bool = True, reg_status: int = 2) -> int:
    tpl_id = await conn.fetchval("SELECT id FROM proto_templates ORDER BY id LIMIT 1")
    node_id = await conn.fetchval(
        """
        INSERT INTO nodes (ip, private_ip, api_port, is_active, title)
        VALUES ($1, $1, 8100, $2, $3)
        RETURNING id
        """,
        f'10.99.0.{suffix}',
        active,
        f'node-s1-{suffix}',
    )
    return await conn.fetchval(
        """
        INSERT INTO nodes_protocols (node_id, title, tmp_id, reg_status, user_visible, metrics_port, proto_port)
        VALUES ($1, $2, $3, $4, true, 9100, 443)
        RETURNING id
        """,
        node_id,
        f'vnode-s1-{suffix}',
        tpl_id,
        reg_status,
    )


async def _create_plan(conn, title: str) -> int:
    return await conn.fetchval(
        """
        INSERT INTO sub_plans (title, is_active, is_deleted, position)
        VALUES ($1, true, false, COALESCE((SELECT MAX(position) FROM sub_plans), 0) + 1)
        RETURNING id
        """,
        title,
    )


async def _create_user(conn, tg_id: int, username: str, *, is_deleted: bool = False) -> int:
    return await conn.fetchval(
        "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES ($1, $2, $3) RETURNING id",
        tg_id,
        username,
        is_deleted,
    )


async def _create_sub(
    conn,
    user_id: int,
    plan_id: int,
    *,
    is_active: bool = True,
    is_limited: bool = False,
    infinite_expire: bool = False,
    expire_date: datetime | None = None,
) -> int:
    if expire_date is None and not infinite_expire:
        expire_date = datetime.now(UTC) + timedelta(days=30)
    return await conn.fetchval(
        """
        INSERT INTO user_subs (
            user_id, sub_plan_id, is_active, is_limited, infinite_traffic,
            uuid, b64_id, infinite_expire, expire_date
        )
        VALUES ($1, $2, $3, $4, true, $5, $6, $7, $8)
        RETURNING id
        """,
        user_id,
        plan_id,
        is_active,
        is_limited,
        str(uuid4()),
        uuid4().hex,
        infinite_expire,
        expire_date,
    )


async def test_bulk_create_allows_recreating_soft_deleted_user(db_pool, db_seed):
    """После удаления полных UNIQUE bulk_create создаёт активного пользователя с tg_id/tg_username удалённого."""
    async with db_pool.acquire() as conn:
        await _create_user(conn, 880001, 'soft_del_user', is_deleted=True)
        q = UsersQueries(conn)
        created = await q.bulk_create(
            [
                {'tg_id': 880001, 'tg_username': 'soft_del_user'},
                {'tg_id': 880002, 'tg_username': 'fresh_user'},
            ]
        )
        assert {r['tg_username'] for r in created} == {'soft_del_user', 'fresh_user'}
        # Повторная вставка активного дубликата пропускается ON CONFLICT DO NOTHING
        dup = await q.bulk_create([{'tg_id': 880001, 'tg_username': 'soft_del_user'}])
        assert dup == []


async def test_edit_vnodes_set_filters_ineligible_subs(db_pool, db_seed):
    """edit_vnodes_set создаёт outbox только для активных, не ограниченных, не истёкших и не удалённых подписок."""
    async with db_pool.acquire() as conn:
        plan_id = await _create_plan(conn, 'plan-edit-vnodes')
        vnode_active = await _create_vnode(conn, '11', active=True, reg_status=2)
        vnode_inactive = await _create_vnode(conn, '12', active=False, reg_status=2)
        vnode_pending = await _create_vnode(conn, '13', active=True, reg_status=1)

        u_ok = await _create_user(conn, 881001, 'u_ok')
        u_inf = await _create_user(conn, 881002, 'u_inf')
        u_inactive = await _create_user(conn, 881003, 'u_inactive')
        u_limited = await _create_user(conn, 881004, 'u_limited')
        u_expired = await _create_user(conn, 881005, 'u_expired')
        u_deleted = await _create_user(conn, 881006, 'u_deleted', is_deleted=True)

        sub_ok = await _create_sub(conn, u_ok, plan_id)
        sub_inf = await _create_sub(conn, u_inf, plan_id, infinite_expire=True, expire_date=None)
        await _create_sub(conn, u_inactive, plan_id, is_active=False)
        await _create_sub(conn, u_limited, plan_id, is_limited=True)
        await _create_sub(conn, u_expired, plan_id, expire_date=datetime.now(UTC) - timedelta(hours=1))
        await _create_sub(conn, u_deleted, plan_id)

        add_ids, _ = await SubPlansQueries(conn).edit_vnodes_set(
            plan_id, [vnode_active, vnode_inactive, vnode_pending], []
        )
        rows = await conn.fetch(
            "SELECT user_sub_id, node_proto_id FROM sub_nodes_outbox WHERE id = ANY($1::bigint[])",
            add_ids,
        )
        assert {(r['user_sub_id'], r['node_proto_id']) for r in rows} == {
            (sub_ok, vnode_active),
            (sub_inf, vnode_active),
        }


async def test_bulk_delete_no_cartesian_for_multiple_subs(db_pool, db_seed):
    """bulk_delete для пользователя с 2 подписками на разных тарифах создаёт ровно по 1 событию на свою ноду."""
    async with db_pool.acquire() as conn:
        plan_a = await _create_plan(conn, 'plan-del-a')
        plan_b = await _create_plan(conn, 'plan-del-b')
        vnode_a = await _create_vnode(conn, '21')
        vnode_b = await _create_vnode(conn, '22')
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($3, $4)",
            plan_a,
            vnode_a,
            plan_b,
            vnode_b,
        )

        uid = await _create_user(conn, 882001, 'u_two_subs')
        sub_a = await _create_sub(conn, uid, plan_a)
        sub_b = await _create_sub(conn, uid, plan_b)

        deleted_count, event_ids = await UsersQueries(conn).bulk_delete([uid])
        assert deleted_count == 1
        rows = await conn.fetch(
            "SELECT user_sub_id, node_proto_id FROM sub_nodes_outbox WHERE id = ANY($1::bigint[])",
            event_ids,
        )
        assert sorted((r['user_sub_id'], r['node_proto_id']) for r in rows) == sorted(
            [(sub_a, vnode_a), (sub_b, vnode_b)]
        )


async def test_edit_user_subs_add_filters_ineligible_outbox(db_pool, db_seed):
    """edit_user_subs при add_subs не кладёт в outbox неактивные/ограниченные/истёкшие подписки и удалённого юзера."""
    async with db_pool.acquire() as conn:
        plan_ok = await _create_plan(conn, 'plan-eus-ok')
        plan_inact = await _create_plan(conn, 'plan-eus-inact')
        plan_lim = await _create_plan(conn, 'plan-eus-lim')
        plan_exp = await _create_plan(conn, 'plan-eus-exp')
        vnode = await _create_vnode(conn, '31')
        for pid in (plan_ok, plan_inact, plan_lim, plan_exp):
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2)",
                pid,
                vnode,
            )

        u_active = await _create_user(conn, 883001, 'u_eus_active')
        u_deleted = await _create_user(conn, 883002, 'u_eus_deleted', is_deleted=True)

        future = datetime.now(UTC) + timedelta(days=10)
        past = datetime.now(UTC) - timedelta(hours=1)

        items = [
            UserSubAddItem(
                sub_plan_id=plan_ok,
                is_active=True,
                is_limited=False,
                expire_date=future,
                infinite_expire=False,
                infinite_traffic=True,
                b64_id=uuid4().hex,
                uuid=str(uuid4()),
            ),
            UserSubAddItem(
                sub_plan_id=plan_inact,
                is_active=False,
                is_limited=False,
                expire_date=future,
                infinite_expire=False,
                infinite_traffic=True,
                b64_id=uuid4().hex,
                uuid=str(uuid4()),
            ),
            UserSubAddItem(
                sub_plan_id=plan_lim,
                is_active=True,
                is_limited=True,
                expire_date=future,
                infinite_expire=False,
                infinite_traffic=True,
                b64_id=uuid4().hex,
                uuid=str(uuid4()),
            ),
            UserSubAddItem(
                sub_plan_id=plan_exp,
                is_active=True,
                is_limited=False,
                expire_date=past,
                infinite_expire=False,
                infinite_traffic=True,
                b64_id=uuid4().hex,
                uuid=str(uuid4()),
            ),
        ]
        _, add_nodes, _ = await UsersQueries(conn).edit_user_subs(u_active, None, None, items)
        assert len(add_nodes) == 1
        assert len(add_nodes[0]['users']) == 1
        assert add_nodes[0]['users'][0]['sub_plan_id'] == plan_ok

        # Для удалённого пользователя outbox пуст
        _, add_nodes_del, _ = await UsersQueries(conn).edit_user_subs(
            u_deleted,
            None,
            None,
            [
                UserSubAddItem(
                    sub_plan_id=plan_ok,
                    is_active=True,
                    is_limited=False,
                    expire_date=future,
                    infinite_expire=False,
                    infinite_traffic=True,
                    b64_id=uuid4().hex,
                    uuid=str(uuid4()),
                )
            ],
        )
        assert add_nodes_del == []
