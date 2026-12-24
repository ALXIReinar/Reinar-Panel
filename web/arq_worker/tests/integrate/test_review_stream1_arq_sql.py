"""TDD-тесты Stream 1: traffic_reset, expire_stale_pending_orders, expired_subs, accept_batch, online_status."""

from uuid import uuid4

import pytest

from web.arq_worker.data.sql_queries.action_core_proto_sql import BulkActionsQueries
from web.arq_worker.data.sql_queries.metrics_collect_sql import MetricsQueries
from web.arq_worker.data.sql_queries.traffic_reset_sql import TrafficResetQueries
from web.arq_worker.funcs.metrics_collector import collect_traffic_metrics
from web.arq_worker.tests.conftest import FakeAiohttpSession
from web.arq_worker.utils.anything import PayStatuses, UserStatuses

pytestmark = pytest.mark.asyncio


async def _add_inactive_and_pending_vnodes(conn, plan_id: int, active_node_id: int, tpl_id: int) -> tuple[int, int]:
    inactive_node_id = await conn.fetchval(
        """
        INSERT INTO nodes (ip, private_ip, api_port, is_active, title)
        VALUES ($1, $1, 8100, false, $2)
        RETURNING id
        """,
        f'10.77.0.{uuid4().int % 200 + 1}',
        f'inact-{uuid4().hex[:8]}',
    )
    vn_inact = await conn.fetchval(
        "INSERT INTO nodes_protocols (node_id, title, tmp_id, reg_status) VALUES ($1, $2, $3, 2) RETURNING id",
        inactive_node_id,
        f'vn-in-{uuid4().hex[:6]}',
        tpl_id,
    )
    vn_pend = await conn.fetchval(
        "INSERT INTO nodes_protocols (node_id, title, tmp_id, reg_status) VALUES ($1, $2, $3, 1) RETURNING id",
        active_node_id,
        f'vn-pd-{uuid4().hex[:6]}',
        tpl_id,
    )
    await conn.execute(
        "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($1, $3)",
        plan_id,
        vn_inact,
        vn_pend,
    )
    return vn_inact, vn_pend


async def test_traffic_reset_only_restores_eligible_limited_subs_and_skips_inactive_nodes(db_pool, arq_test_seed):
    """reset_user_traffic_per_day не снимает is_limited при исчерпанном общем лимите/истёкшем сроке и не пишет сироты."""
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM sub_nodes_outbox")
        plan_id = arq_test_seed['plan_id']
        vnode_ok = arq_test_seed['vnode_id_10']
        active_node = await conn.fetchval("SELECT node_id FROM nodes_protocols WHERE id = $1", vnode_ok)
        tpl_id = await conn.fetchval("SELECT tmp_id FROM nodes_protocols WHERE id = $1", vnode_ok)
        vn_inact, vn_pend = await _add_inactive_and_pending_vnodes(conn, plan_id, active_node, tpl_id)

        async def mk_sub(tg_id, *, is_limited, used_mb, used_mb_limit, infinite_traffic, expired):
            uid = await conn.fetchval(
                "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES ($1, $2, false) RETURNING id",
                tg_id,
                f'u_{tg_id}',
            )
            return await conn.fetchval(
                """
                INSERT INTO user_subs (
                    user_id, sub_plan_id, is_active, is_limited,
                    traffic_used_day_mb, used_mb, used_mb_limit, infinite_traffic,
                    infinite_expire, expire_date, uuid, b64_id
                )
                VALUES (
                    $1, $2, true, $3,
                    500, $4, $5, $6,
                    false,
                    CASE WHEN $7 THEN now() - interval '1 hour' ELSE now() + interval '10 days' END,
                    $8, $9
                )
                RETURNING id
                """,
                uid,
                plan_id,
                is_limited,
                used_mb,
                used_mb_limit,
                infinite_traffic,
                expired,
                str(uuid4()),
                uuid4().hex,
            )

        sub_restore = await mk_sub(
            910001, is_limited=True, used_mb=100, used_mb_limit=1000, infinite_traffic=False, expired=False
        )
        sub_not_limited = await mk_sub(
            910002, is_limited=False, used_mb=100, used_mb_limit=1000, infinite_traffic=False, expired=False
        )
        sub_total_exhausted = await mk_sub(
            910003, is_limited=True, used_mb=1000, used_mb_limit=1000, infinite_traffic=False, expired=False
        )
        sub_expired = await mk_sub(
            910004, is_limited=True, used_mb=100, used_mb_limit=1000, infinite_traffic=False, expired=True
        )

        await TrafficResetQueries(conn).reset_user_traffic_per_day()

        rows = {
            r['id']: (r['traffic_used_day_mb'], r['is_limited'])
            for r in await conn.fetch(
                "SELECT id, traffic_used_day_mb, is_limited FROM user_subs WHERE id = ANY($1::bigint[])",
                [sub_restore, sub_not_limited, sub_total_exhausted, sub_expired],
            )
        }
        assert rows[sub_restore] == (0, False)
        assert rows[sub_not_limited] == (0, False)
        assert rows[sub_total_exhausted] == (0, True)
        assert rows[sub_expired] == (0, True)

        outbox = await conn.fetch("SELECT user_sub_id, node_proto_id FROM sub_nodes_outbox")
        assert {r['user_sub_id'] for r in outbox} == {sub_restore}
        assert {r['node_proto_id'] for r in outbox}.isdisjoint({vn_inact, vn_pend})


async def test_expire_stale_pending_orders_uses_24h_threshold(db_pool, arq_test_seed):
    """pending-заказы моложе 24ч не истекают, старше 24ч переводятся в expired."""
    async with db_pool.acquire() as conn:
        uid = await conn.fetchval(
            "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES (920001, 'u_ord', false) RETURNING id"
        )
        ord_2h = await conn.fetchval(
            """
            INSERT INTO pay_orders (user_id, sub_plan_id, offer_id, status, cost, infinite_expire, infinite_traffic, timestamp)
            VALUES ($1, $2, $3, $4, 100, false, false, now() - interval '2 hours')
            RETURNING id
            """,
            uid,
            arq_test_seed['plan_id'],
            arq_test_seed['offer_id'],
            PayStatuses.pending,
        )
        ord_25h = await conn.fetchval(
            """
            INSERT INTO pay_orders (user_id, sub_plan_id, offer_id, status, cost, infinite_expire, infinite_traffic, timestamp)
            VALUES ($1, $2, $3, $4, 100, false, false, now() - interval '25 hours')
            RETURNING id
            """,
            uid,
            arq_test_seed['plan_id'],
            arq_test_seed['offer_id'],
            PayStatuses.pending,
        )
        expired_cnt = await BulkActionsQueries(conn).expire_stale_pending_orders()
        assert expired_cnt == 1
        st_2h = await conn.fetchval("SELECT status FROM pay_orders WHERE id = $1", ord_2h)
        st_25h = await conn.fetchval("SELECT status FROM pay_orders WHERE id = $1", ord_25h)
        assert st_2h == PayStatuses.pending
        assert st_25h == PayStatuses.expired


async def test_expired_subs_and_metrics_accept_batch_skip_inactive_nodes(db_pool, arq_test_seed):
    """get_and_lock_expired_subs_grouped_by_node и accept_batch не пишут в outbox для неактивных/pending нод."""
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM sub_nodes_outbox")
        plan_id = arq_test_seed['plan_id']
        vnode_ok = arq_test_seed['vnode_id_10']
        active_node = await conn.fetchval("SELECT node_id FROM nodes_protocols WHERE id = $1", vnode_ok)
        tpl_id = await conn.fetchval("SELECT tmp_id FROM nodes_protocols WHERE id = $1", vnode_ok)
        vn_inact, vn_pend = await _add_inactive_and_pending_vnodes(conn, plan_id, active_node, tpl_id)

        uid = await conn.fetchval(
            "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES (930001, 'u_exp_m', false) RETURNING id"
        )
        sub_exp = await conn.fetchval(
            """
            INSERT INTO user_subs (
                user_id, sub_plan_id, is_active, is_limited, infinite_traffic,
                infinite_expire, expire_date, uuid, b64_id
            )
            VALUES ($1, $2, true, false, true, false, now() - interval '1 hour', $3, $4)
            RETURNING id
            """,
            uid,
            plan_id,
            str(uuid4()),
            uuid4().hex,
        )
        await BulkActionsQueries(conn).get_and_lock_expired_subs_grouped_by_node()
        exp_outbox = await conn.fetch("SELECT node_proto_id FROM sub_nodes_outbox WHERE user_sub_id = $1", sub_exp)
        assert len(exp_outbox) >= 1
        assert {r['node_proto_id'] for r in exp_outbox}.isdisjoint({vn_inact, vn_pend})

        # Теперь проверяем accept_batch
        uid2 = await conn.fetchval(
            "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES (930002, 'u_lim_m', false) RETURNING id"
        )
        sub_lim = await conn.fetchval(
            """
            INSERT INTO user_subs (
                user_id, sub_plan_id, is_active, is_limited, infinite_traffic,
                infinite_expire, expire_date, traffic_limit_day, uuid, b64_id
            )
            VALUES ($1, $2, true, false, false, true, NULL, 100, $3, $4)
            RETURNING id
            """,
            uid2,
            plan_id,
            str(uuid4()),
            uuid4().hex,
        )
        await MetricsQueries(conn).accept_batch(
            vnode_ok, None, 'd' * 32, [{'user_sub_id': sub_lim, 'total_mb_used': 150}]
        )
        lim_outbox = await conn.fetch("SELECT node_proto_id FROM sub_nodes_outbox WHERE user_sub_id = $1", sub_lim)
        assert len(lim_outbox) >= 1
        assert {r['node_proto_id'] for r in lim_outbox}.isdisjoint({vn_inact, vn_pend})


async def test_collect_metrics_marks_stale_online_users_offline_only_when_node_polled(db_pool, arq_ctx, arq_test_seed):
    """В конце тика collect_traffic_metrics переводит устаревших online -> offline, только если >=1 нода опрошена."""
    vnode_id = arq_test_seed['vnode_id_10']
    node = {'id': vnode_id, 'private_ip': '10.0.0.10', 'api_port': 8100, 'metrics_port': 9090}

    async with db_pool.acquire() as conn:
        u_stale = await conn.fetchval(
            """
            INSERT INTO users (tg_id, tg_username, online_status, updated_at, is_deleted)
            VALUES (940001, 'u_stale', $1, now() - interval '10 minutes', false)
            RETURNING id
            """,
            UserStatuses.online,
        )
        u_fresh = await conn.fetchval(
            """
            INSERT INTO users (tg_id, tg_username, online_status, updated_at, is_deleted)
            VALUES (940002, 'u_fresh', $1, now() - interval '1 minute', false)
            RETURNING id
            """,
            UserStatuses.online,
        )

    # 1. Все ноды упали -> online_status не меняется
    arq_ctx['aio_http'] = FakeAiohttpSession(status=500, json_data={'error': 'down'})
    await collect_traffic_metrics(arq_ctx, [node])
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT online_status FROM users WHERE id = $1", u_stale) == UserStatuses.online

    # 2. Нода ответила 200 (даже с пустым трафиком) -> u_stale стал offline, u_fresh остался online
    arq_ctx['aio_http'] = FakeAiohttpSession(
        status=200,
        json_data={'batch_id': 'e' * 32, 'previous_ack': None, 'users_traffic': []},
    )
    await collect_traffic_metrics(arq_ctx, [node])
    async with db_pool.acquire() as conn:
        assert await conn.fetchval("SELECT online_status FROM users WHERE id = $1", u_stale) == UserStatuses.offline
        assert await conn.fetchval("SELECT online_status FROM users WHERE id = $1", u_fresh) == UserStatuses.online
