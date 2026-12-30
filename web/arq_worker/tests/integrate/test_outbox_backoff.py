"""TDD-тесты backoff-ретраев, фильтра активных нод и DLQ в outbox_cleaner и bulk_action_users_by_node."""

from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from web.arq_worker.funcs.bulk_action_on_core_proto import bulk_action_users_by_node
from web.arq_worker.funcs.outbox_cleaner import retry_stuck_core_proto_actions
from web.arq_worker.tests.conftest import FakeAiohttpSession

pytestmark = pytest.mark.asyncio


async def _insert_outbox(
    conn,
    *,
    vnode_id: int,
    user_sub_id: int,
    uuid: str = 'u-backoff',
    operation: int = 1,
    created_hours_ago: float = 2.0,
    retry_count: int = 0,
    next_retry_at: datetime | None = None,
    is_retried: bool = False,
) -> int:
    return await conn.fetchval(
        """
        INSERT INTO sub_nodes_outbox (
            user_uuid, user_sub_id, operation, node_proto_id,
            is_retried, retry_count, next_retry_at, created_at
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, now() - make_interval(secs => $8))
        RETURNING id
        """,
        uuid,
        user_sub_id,
        operation,
        vnode_id,
        is_retried,
        retry_count,
        next_retry_at,
        created_hours_ago * 3600.0,
    )


async def test_outbox_cleaner_skips_inactive_and_unregistered_nodes(arq_ctx, arq_pool, db_pool, arq_test_seed):
    """События для неактивных нод и недорегистрированных vnode не выбираются и не меняют retry_count/is_retried."""
    arq_ctx['arq_redis'] = arq_pool
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM sub_nodes_outbox")
        tpl_id = await conn.fetchval("SELECT id FROM proto_templates ORDER BY id LIMIT 1")
        inactive_node = await conn.fetchval(
            "INSERT INTO nodes (ip, private_ip, api_port, is_active, title) VALUES ('10.88.0.1', '10.88.0.1', 8100, false, 'inact-ob') RETURNING id"
        )
        vnode_inactive = await conn.fetchval(
            "INSERT INTO nodes_protocols (node_id, title, tmp_id, reg_status) VALUES ($1, 'vn-inact', $2, 2) RETURNING id",
            inactive_node,
            tpl_id,
        )
        active_node = await conn.fetchval(
            "SELECT node_id FROM nodes_protocols WHERE id = $1", arq_test_seed['vnode_id_10']
        )
        vnode_pending = await conn.fetchval(
            "INSERT INTO nodes_protocols (node_id, title, tmp_id, reg_status) VALUES ($1, 'vn-pend', $2, 1) RETURNING id",
            active_node,
            tpl_id,
        )
        ev_inact = await _insert_outbox(conn, vnode_id=vnode_inactive, user_sub_id=7001)
        ev_pend = await _insert_outbox(conn, vnode_id=vnode_pending, user_sub_id=7002)

    res = await retry_stuck_core_proto_actions(arq_ctx)
    assert res['stuck_len'] == 0

    async with db_pool.acquire() as conn:
        for ev_id in (ev_inact, ev_pend):
            row = await conn.fetchrow(
                "SELECT is_retried, retry_count, next_retry_at FROM sub_nodes_outbox WHERE id = $1", ev_id
            )
            assert row['is_retried'] is False
            assert row['retry_count'] == 0
            assert row['next_retry_at'] is None


async def test_outbox_cleaner_exponential_backoff_and_dlq(arq_ctx, arq_pool, db_pool, arq_test_seed, monkeypatch):
    """Крона инкрементирует retry_count, сдвигает next_retry_at и переводит в DLQ только при исчерпании max_retries."""
    from web.arq_worker.config import env

    monkeypatch.setattr(env, 'outbox_max_retries', 3)
    arq_ctx['arq_redis'] = arq_pool
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM sub_nodes_outbox")
        ev_id = await _insert_outbox(conn, vnode_id=arq_test_seed['vnode_id_10'], user_sub_id=7010)

    # Попытка 1: retry_count -> 1, is_retried=false, next_retry_at ~ +5m
    res1 = await retry_stuck_core_proto_actions(arq_ctx)
    assert res1['stuck_len'] == 1
    async with db_pool.acquire() as conn:
        r1 = await conn.fetchrow(
            "SELECT is_retried, retry_count, next_retry_at, last_error FROM sub_nodes_outbox WHERE id = $1", ev_id
        )
    assert r1['is_retried'] is False
    assert r1['retry_count'] == 1
    assert r1['next_retry_at'] is not None
    assert r1['next_retry_at'] > datetime.now(UTC) + timedelta(minutes=4)

    # Повторный немедленный запуск не подхватывает событие (next_retry_at в будущем)
    res_skip = await retry_stuck_core_proto_actions(arq_ctx)
    assert res_skip['stuck_len'] == 0

    # Сдвигаем next_retry_at в прошлое -> попытка 2: retry_count -> 2, is_retried=false, next_retry_at ~ +15m
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE sub_nodes_outbox SET next_retry_at = now() - interval '1 minute' WHERE id = $1", ev_id
        )
    res2 = await retry_stuck_core_proto_actions(arq_ctx)
    assert res2['stuck_len'] == 1
    async with db_pool.acquire() as conn:
        r2 = await conn.fetchrow(
            "SELECT is_retried, retry_count, next_retry_at FROM sub_nodes_outbox WHERE id = $1", ev_id
        )
    assert r2['is_retried'] is False
    assert r2['retry_count'] == 2
    assert r2['next_retry_at'] > datetime.now(UTC) + timedelta(minutes=14)

    # Попытка 3 (= max_retries) -> DLQ (is_retried=true, last_error записан)
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE sub_nodes_outbox SET next_retry_at = now() - interval '1 minute' WHERE id = $1", ev_id
        )
    res3 = await retry_stuck_core_proto_actions(arq_ctx)
    assert res3['stuck_len'] == 1
    async with db_pool.acquire() as conn:
        r3 = await conn.fetchrow(
            "SELECT is_retried, retry_count, last_error FROM sub_nodes_outbox WHERE id = $1", ev_id
        )
    assert r3['is_retried'] is True
    assert r3['retry_count'] == 3
    assert r3['last_error']


async def test_outbox_cleaner_does_not_bury_on_enqueue_failure(arq_ctx, db_pool, arq_test_seed, monkeypatch):
    """При ошибке arq.enqueue_job событие не хоронится в DLQ, retry_count откатывается."""
    from web.arq_worker.config import env

    monkeypatch.setattr(env, 'outbox_max_retries', 1)
    broken_arq = AsyncMock()
    broken_arq.enqueue_job.side_effect = RuntimeError("redis down")
    arq_ctx['arq_redis'] = broken_arq

    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM sub_nodes_outbox")
        ev_id = await _insert_outbox(conn, vnode_id=arq_test_seed['vnode_id_10'], user_sub_id=7020)

    await retry_stuck_core_proto_actions(arq_ctx)

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT is_retried, retry_count, last_error FROM sub_nodes_outbox WHERE id = $1", ev_id
        )
    assert row['is_retried'] is False
    assert row['retry_count'] == 0
    assert 'redis down' in (row['last_error'] or '')


async def test_bulk_action_4xx_marks_dlq_but_428_retries(arq_ctx, db_pool, arq_test_seed):
    """4xx (кроме 428) переводит событие в DLQ без ретрая; 428 не хоронит и планирует retry."""
    mock_arq = AsyncMock()
    arq_ctx['arq_redis'] = mock_arq
    vnode_id = arq_test_seed['vnode_id_10']

    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM sub_nodes_outbox")
        ev_400 = await _insert_outbox(conn, vnode_id=vnode_id, user_sub_id=7030, uuid='uuid-400')
        ev_428 = await _insert_outbox(conn, vnode_id=vnode_id, user_sub_id=7031, uuid='uuid-428')

    # 1. HTTP 400 -> DLQ, без enqueue_job
    arq_ctx['aio_http'] = FakeAiohttpSession(status=400, json_data={'detail': 'bad payload'})
    res_400 = await bulk_action_users_by_node(
        arq_ctx,
        vnode_id,
        '10.0.0.1',
        8100,
        9090,
        1,
        [{'event_id': ev_400, 'uuid': 'uuid-400', 'user_sub_id': 7030}],
        required_user_data_obj={'id': '{{user_uuid}}'},
    )
    assert res_400['success'] is False
    assert mock_arq.enqueue_job.call_count == 0
    async with db_pool.acquire() as conn:
        r_400 = await conn.fetchrow("SELECT is_retried, last_error FROM sub_nodes_outbox WHERE id = $1", ev_400)
    assert r_400['is_retried'] is True
    assert '400' in (r_400['last_error'] or '')

    # 2. HTTP 428 -> НЕ DLQ, планируется retry и фиксируется last_error для диагностики в админке
    arq_ctx['aio_http'] = FakeAiohttpSession(status=428, json_data={'detail': 'reinit required'})
    await bulk_action_users_by_node(
        arq_ctx,
        vnode_id,
        '10.0.0.1',
        8100,
        9090,
        1,
        [{'event_id': ev_428, 'uuid': 'uuid-428', 'user_sub_id': 7031}],
        required_user_data_obj={'id': '{{user_uuid}}'},
    )
    assert mock_arq.enqueue_job.call_count == 1
    async with db_pool.acquire() as conn:
        r_428 = await conn.fetchrow("SELECT is_retried, last_error FROM sub_nodes_outbox WHERE id = $1", ev_428)
    assert r_428['is_retried'] is False
    assert '428' in (r_428['last_error'] or '')
