"""
Integration тесты для collect_traffic_metrics — функции сбора метрик трафика с нод.

collect_traffic_metrics выполняет:
1. Параллельный сбор метрик с нод (с батчингом через semaphore)
2. Парсинг stdout через parse_node_output
3. Обновление трафика в БД через accept_batch
4. Запуск bulk_delete_by_traffic_limit для пользователей, превысивших лимит

КРИТИЧЕСКАЯ ПРОВЕРКА SQL ФИЛЬТРОВ:
Блокируются ТОЛЬКО пользователи со ВСЕМИ условиями:
- Превысили лимит трафика (traffic_used_day_mb > traffic_limit_day)
- Подписка активна (is_active = true)
- Пользователь не удалён (is_deleted = false)
- Пользователь не был ограничен ранее (is_limited = false)
"""

import pytest  # noqa: I001

from web.arq_worker.funcs.metrics_collector import collect_traffic_metrics


pytestmark = pytest.mark.asyncio


async def test_only_metered_owner_online(db_pool, metrics_collector_seed):
    from web.arq_worker.data.sql_queries.metrics_collect_sql import MetricsQueries

    ids = metrics_collector_seed['should_block']
    first, second = (ids[key]['order_id'] for key in ('user_a', 'user_b'))
    async with db_pool.acquire() as conn:
        query = """SELECT u.online_status, u.updated_at, s.used_mb, s.traffic_used_day_mb
                   FROM users u JOIN user_subs s ON u.id=s.user_id WHERE s.id=$1"""
        before = await conn.fetchrow(query, second)
        metrics = MetricsQueries(conn)
        node = metrics_collector_seed['vnode_id']
        await metrics.accept_batch(node, None, 'a' * 32, [])
        assert await metrics.last_ack(node) == 'a' * 32
        await metrics.accept_batch(node, 'a' * 32, 'b' * 32, [dict(user_sub_id=-1, total_mb_used=7)])
        await metrics.accept_batch(
            node,
            'b' * 32,
            'c' * 32,
            [dict(user_sub_id=first, total_mb_used=3), dict(user_sub_id=first, total_mb_used=4)],
        )
        assert await conn.fetchrow(query, second) == before
        assert (await conn.fetchrow(query, first))['traffic_used_day_mb'] == 507


async def test_two_nodes_one_subscription(db_pool, arq_test_seed, metrics_collector_seed):
    import asyncio

    from web.arq_worker.data.sql_queries.metrics_collect_sql import MetricsQueries

    sub = metrics_collector_seed['should_block']['user_a']['order_id']
    await db_pool.execute('UPDATE user_subs SET used_mb=100, traffic_limit_day=507 WHERE id=$1', sub)

    async def charge(node, batch):
        async with db_pool.acquire() as conn:
            return await MetricsQueries(conn).accept_batch(node, None, batch, [dict(user_sub_id=sub, total_mb_used=7)])

    results = await asyncio.gather(
        charge(arq_test_seed['vnode_id_10'], 'a' * 32), charge(arq_test_seed['vnode_id_11'], 'b' * 32)
    )
    assert sum(bool(rows) for rows in results) == 1
    assert tuple(
        await db_pool.fetchrow('SELECT used_mb,traffic_used_day_mb,is_limited FROM user_subs WHERE id=$1', sub)
    ) == (114, 514, True)


async def test_committed_batch_replay(db_pool, arq_ctx, metrics_collector_seed):
    import asyncio

    seed = metrics_collector_seed
    sub = seed['should_block']['user_a']['order_id']
    node = dict(id=seed['vnode_id'], private_ip='10.0.0.100', api_port=8100, metrics_port=9090)
    await db_pool.execute('UPDATE user_subs SET used_mb=100, traffic_limit_day=518 WHERE id=$1', sub)

    async def deliver(batch, delta):
        arq_ctx['aio_http'] = FakeAiohttpSession(
            json_data=dict(
                batch_id=batch,
                previous_ack=None if delta == 7 else 'a' * 32,
                users_traffic=[{'user_sub_id': sub, 'total_mb_used': delta}],
            )
        )
        return await collect_traffic_metrics(arq_ctx, [node])

    await asyncio.gather(deliver('a' * 32, 7), deliver('a' * 32, 7))
    assert await db_pool.fetchval('SELECT used_mb FROM user_subs WHERE id=$1', sub) == 107
    await db_pool.execute('ALTER TABLE sub_nodes_outbox ADD CONSTRAINT reject_metrics CHECK(false) NOT VALID')
    try:
        assert (await deliver('b' * 32, 11))['error_count'] == 1
    finally:
        await db_pool.execute('ALTER TABLE sub_nodes_outbox DROP CONSTRAINT reject_metrics')
    assert await db_pool.fetchval('SELECT used_mb FROM user_subs WHERE id=$1', sub) == 107
    await deliver('b' * 32, 11)
    assert (await deliver('b' * 32, 11))['error_count'] == 0
    assert tuple(
        await db_pool.fetchrow('SELECT used_mb, traffic_used_day_mb, is_limited FROM user_subs WHERE id=$1', sub)
    ) == (118, 518, True)
    rows = await db_pool.fetch('SELECT node_proto_id FROM sub_nodes_outbox WHERE user_sub_id=$1', sub)
    assert len(rows) == len(set(rows)) > 0


class TestCollectTrafficMetrics:
    """Integration тесты для collect_traffic_metrics"""

    async def test_collect_metrics_success_no_limits(self, db_pool, arq_ctx, metrics_collector_seed):
        """
        Успешный сбор метрик, никто не превышает лимит.

        Добавляем трафик пользователям, но они остаются в пределах лимита.
        """
        # Arrange
        seed = metrics_collector_seed
        # Fake aiohttp возвращает метрики с небольшим трафиком (не превышает лимит)
        # Используем user_sub_id вместо tg_username
        user_a_sub_id = seed['should_block']['user_a']['order_id']
        user_b_sub_id = seed['should_block']['user_b']['order_id']
        fake_stdout = {  # noqa: F841
            'stat': [
                {'name': f'user>>>{user_a_sub_id}>>>traffic>>>downlink', 'value': 52428800},  # 50MB
                {'name': f'user>>>{user_b_sub_id}>>>traffic>>>downlink', 'value': 31457280},  # 30MB
            ]
        }
        # Мокаем ответ от ноды в новом формате (теперь парсинг на ноде, возвращает готовый users_traffic)
        arq_ctx['aio_http'] = FakeAiohttpSession(
            json_data={
                'batch_id': 'a' * 32,
                'previous_ack': None,
                'users_traffic': [
                    {'user_sub_id': user_a_sub_id, 'total_mb_used': 50},
                    {'user_sub_id': user_b_sub_id, 'total_mb_used': 30},
                ],
            },
            status=200,
        )
        # Получаем данные ноды из БД
        async with db_pool.acquire() as conn:
            node = await conn.fetchrow(
                """
                SELECT np.id, n.private_ip, n.api_port, np.metrics_port, pt.proto_python_lib,
                       pt.metrics_parser_code, pt.metrics_command, pt.api_metrics_script
                FROM nodes_protocols np
                JOIN nodes n ON np.node_id = n.id
                JOIN proto_templates pt ON np.tmp_id = pt.id
                WHERE np.id = $1
            """,
                seed['vnode_id'],
            )
            nodes = [dict(node)]
        # Act
        result = await collect_traffic_metrics(arq_ctx, nodes)
        # Assert
        assert result['success'] is True
        assert result['success_count'] == 1
        assert result['error_count'] == 0
        # Проверяем что трафик обновился
        async with db_pool.acquire() as conn:
            user_a_sub = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_a_should_block",
            )
            user_b_sub = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_b_should_block",
            )
            # 500 (начальный) + 50 (добавленный) = 550MB
            assert user_a_sub['traffic_used_day_mb'] == 550
            # 800 (начальный) + 30 (добавленный) = 830MB
            assert user_b_sub['traffic_used_day_mb'] == 830
            # Проверяем что user_a и user_b НЕ были ограничены (все в пределах лимита 1000MB)
            user_a_limited = await conn.fetchval(
                "SELECT is_limited FROM user_subs WHERE id = $1", seed['should_block']['user_a']['order_id']
            )
            user_b_limited = await conn.fetchval(
                "SELECT is_limited FROM user_subs WHERE id = $1", seed['should_block']['user_b']['order_id']
            )
            assert user_a_limited is False
            assert user_b_limited is False
            # Проверяем что outbox пуст (никто не превысил лимит)
            outbox = await conn.fetch("SELECT * FROM sub_nodes_outbox WHERE operation = 2")
            assert len(outbox) == 0

    async def test_collect_metrics_with_traffic_limit_exceeded(
        self, db_pool, arq_ctx, arq_pool, metrics_collector_seed
    ):
        """
        КРИТИЧЕСКИЙ ТЕСТ: Проверяем что блокируются ТОЛЬКО валидные пользователи.

        Добавляем трафик всем пользователям так, чтобы они превысили лимит.
        Проверяем что блокируются ТОЛЬКО user_a и user_b (остальные фильтруются).
        """
        # Arrange
        seed = metrics_collector_seed
        arq_ctx['arq_redis'] = arq_pool
        # Получаем user_sub_id для каждого пользователя
        user_a_sub_id = seed['should_block']['user_a']['order_id']
        user_b_sub_id = seed['should_block']['user_b']['order_id']
        user_c_sub_id = seed['should_not_block']['user_c']['order_id']
        user_d_sub_id = seed['should_not_block']['user_d']['order_id']
        user_e_sub_id = seed['should_not_block']['user_e']['order_id']
        user_f_sub_id = seed['should_not_block']['user_f']['order_id']
        user_g_sub_id = seed['should_not_block']['user_g']['order_id']
        # Fake aiohttp возвращает большой трафик (все превышают лимит 1000MB)
        # Мокаем ответ от ноды в новом формате (парсинг на ноде)
        arq_ctx['aio_http'] = FakeAiohttpSession(
            json_data={
                'batch_id': 'a' * 32,
                'previous_ack': None,
                'users_traffic': [
                    {'user_sub_id': user_a_sub_id, 'total_mb_used': 600},  # 500 + 600 = 1100MB
                    {'user_sub_id': user_b_sub_id, 'total_mb_used': 300},  # 800 + 300 = 1100MB
                    {'user_sub_id': user_c_sub_id, 'total_mb_used': 600},  # неактивная подписка
                    {'user_sub_id': user_d_sub_id, 'total_mb_used': 600},  # удалённый пользователь
                    {'user_sub_id': user_e_sub_id, 'total_mb_used': 600},  # уже ограничен
                    {'user_sub_id': user_f_sub_id, 'total_mb_used': 400},  # 500 + 400 = 900MB (не превышает)
                    {'user_sub_id': user_g_sub_id, 'total_mb_used': 600},  # истёкшая подписка
                ],
            },
            status=200,
        )
        # Получаем ноду
        async with db_pool.acquire() as conn:
            node = await conn.fetchrow(
                """
                SELECT np.id, n.private_ip, n.api_port, np.metrics_port, pt.proto_python_lib,
                       pt.metrics_parser_code, pt.metrics_command, pt.api_metrics_script
                FROM nodes_protocols np
                JOIN nodes n ON np.node_id = n.id
                JOIN proto_templates pt ON np.tmp_id = pt.id
                WHERE np.id = $1
            """,
                seed['vnode_id'],
            )
            nodes = [dict(node)]
        # Act
        result = await collect_traffic_metrics(arq_ctx, nodes)
        # Assert
        assert result['success'] is True
        assert result['success_count'] == 1
        # КРИТИЧЕСКАЯ ПРОВЕРКА: В outbox должны быть ТОЛЬКО user_a и user_b
        async with db_pool.acquire() as conn:
            outbox_records = await conn.fetch("""
                SELECT user_sub_id, user_uuid 
                FROM sub_nodes_outbox 
                WHERE operation = 2
                ORDER BY user_uuid
            """)  # noqa: W291
            assert len(outbox_records) == 2, f"Expected 2 records in outbox, got {len(outbox_records)}"
            outbox_order_ids = {r['user_sub_id'] for r in outbox_records}
            expected_order_ids = {
                seed['should_block']['user_a']['order_id'],
                seed['should_block']['user_b']['order_id'],
            }
            assert outbox_order_ids == expected_order_ids, (
                f"Outbox order_ids mismatch: {outbox_order_ids} != {expected_order_ids}"
            )
            # Проверяем что is_limited установлен для user_a и user_b
            # (user_e уже был limited, поэтому его не учитываем в expected)
            limited_subs = await conn.fetch("""
                SELECT id FROM user_subs 
                WHERE is_limited = true 
                  AND user_id IN (SELECT id FROM users WHERE tg_id BETWEEN 200001 AND 200002)
            """)  # noqa: W291
            limited_ids = {r['id'] for r in limited_subs}
            assert limited_ids == expected_order_ids, f"is_limited mismatch: {limited_ids} != {expected_order_ids}"
            # Проверяем что трафик обновился для ВСЕХ пользователей
            user_a = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_a_should_block",
            )
            user_b = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_b_should_block",
            )
            user_f = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_f_within_limit",
            )
            assert user_a['traffic_used_day_mb'] == 1100  # 500 + 600
            assert user_b['traffic_used_day_mb'] == 1100  # 800 + 300
            assert user_f['traffic_used_day_mb'] == 900  # 500 + 400 (НЕ превышает лимит)
            # Проверяем что bulk_delete_by_traffic_limit был вызван
            # (через проверку jobs в arq - это сложно, поэтому проверяем outbox)
            # В реальном тесте можно проверить через arq_pool.enqueue_job mock

    async def test_collect_metrics_sql_filters_verification(self, db_pool, arq_ctx, metrics_collector_seed):
        """
        Углублённая проверка всех SQL фильтров в accept_batch.

        Проверяем каждый фильтр отдельно:
        1. is_deleted = false
        2. is_active = true
        3. is_limited = false
        4. traffic_used_day_mb > traffic_limit_day
        """
        # Arrange
        seed = metrics_collector_seed
        # Получаем user_sub_id
        user_a_sub_id = seed['should_block']['user_a']['order_id']
        user_c_sub_id = seed['should_not_block']['user_c']['order_id']
        user_d_sub_id = seed['should_not_block']['user_d']['order_id']
        user_e_sub_id = seed['should_not_block']['user_e']['order_id']
        # Добавляем трафик так, чтобы ВСЕ превысили лимит
        # Готовые распарсенные метрики (парсинг теперь на node_client)
        arq_ctx['aio_http'] = FakeAiohttpSession(
            json_data={
                'batch_id': 'a' * 32,
                'previous_ack': None,
                'users_traffic': [
                    {'user_sub_id': user_a_sub_id, 'total_mb_used': 600},
                    {'user_sub_id': user_c_sub_id, 'total_mb_used': 600},
                    {'user_sub_id': user_d_sub_id, 'total_mb_used': 600},
                    {'user_sub_id': user_e_sub_id, 'total_mb_used': 600},
                ],
            },
            status=200,
        )
        async with db_pool.acquire() as conn:
            node = await conn.fetchrow(
                """
                SELECT np.id, n.private_ip, n.api_port, np.metrics_port, pt.proto_python_lib,
                       pt.metrics_parser_code, pt.metrics_command, pt.api_metrics_script
                FROM nodes_protocols np
                JOIN nodes n ON np.node_id = n.id
                JOIN proto_templates pt ON np.tmp_id = pt.id
                WHERE np.id = $1
            """,
                seed['vnode_id'],
            )
            nodes = [dict(node)]
        # Act
        await collect_traffic_metrics(arq_ctx, nodes)
        # Assert: Проверяем каждый фильтр
        async with db_pool.acquire() as conn:
            # 1. Фильтр is_deleted = false
            user_d_limited = await conn.fetchval(
                "SELECT is_limited FROM user_subs WHERE id = $1", seed['should_not_block']['user_d']['order_id']
            )
            assert user_d_limited is False, "User D (deleted) should NOT be limited"
            # 2. Фильтр is_active = true
            user_c_limited = await conn.fetchval(
                "SELECT is_limited FROM user_subs WHERE id = $1", seed['should_not_block']['user_c']['order_id']
            )
            assert user_c_limited is False, "User C (inactive sub) should NOT be limited"
            # 3. Фильтр is_limited = false
            user_e_outbox = await conn.fetchval(
                "SELECT COUNT(*) FROM sub_nodes_outbox WHERE user_sub_id = $1",
                seed['should_not_block']['user_e']['order_id'],
            )
            assert user_e_outbox == 0, "User E (already limited) should NOT be in outbox"
            # 4. Только user_a должен быть ограничен
            outbox_count = await conn.fetchval("SELECT COUNT(*) FROM sub_nodes_outbox WHERE operation = 2")
            assert outbox_count == 1, f"Expected 1 record in outbox, got {outbox_count}"

    async def test_collect_metrics_node_returns_error(self, db_pool, arq_ctx, metrics_collector_seed):
        """
        Одна нода возвращает ошибку 500, но не ломает весь процесс.
        """
        # Arrange
        seed = metrics_collector_seed
        arq_ctx['aio_http'] = FakeAiohttpSession(json_data={'error': 'Internal error'}, status=500)
        async with db_pool.acquire() as conn:
            node = await conn.fetchrow(
                """
                SELECT np.id, n.private_ip, n.api_port, np.metrics_port, pt.proto_python_lib,
                       pt.metrics_parser_code, pt.metrics_command, pt.api_metrics_script
                FROM nodes_protocols np
                JOIN nodes n ON np.node_id = n.id
                JOIN proto_templates pt ON np.tmp_id = pt.id
                WHERE np.id = $1
            """,
                seed['vnode_id'],
            )
            nodes = [dict(node)]
        # Act
        result = await collect_traffic_metrics(arq_ctx, nodes)
        # Assert
        assert result['success'] is True
        assert result['success_count'] == 0
        assert result['error_count'] == 1
        # Трафик НЕ обновился
        async with db_pool.acquire() as conn:
            user_a = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_a_should_block",
            )
            assert user_a['traffic_used_day_mb'] == 500  # Начальное значение не изменилось

    async def test_collect_metrics_empty_stdout(self, db_pool, arq_ctx, metrics_collector_seed):
        """
        Нода возвращает пустые метрики (нет данных).
        """
        # Arrange
        seed = metrics_collector_seed
        fake_stdout = {'stat': []}  # Пустой список  # noqa: F841
        arq_ctx['aio_http'] = FakeAiohttpSession(
            json_data={
                'batch_id': 'a' * 32,
                'previous_ack': None,
                'users_traffic': [],
            },  # Пустой массив в новом формате
            status=200,
        )
        async with db_pool.acquire() as conn:
            node = await conn.fetchrow(
                """
                SELECT np.id, n.private_ip, n.api_port, np.metrics_port, pt.proto_python_lib,
                       pt.metrics_parser_code, pt.metrics_command, pt.api_metrics_script
                FROM nodes_protocols np
                JOIN nodes n ON np.node_id = n.id
                JOIN proto_templates pt ON np.tmp_id = pt.id
                WHERE np.id = $1
            """,
                seed['vnode_id'],
            )
            nodes = [dict(node)]
        # Act
        result = await collect_traffic_metrics(arq_ctx, nodes)
        # Assert
        assert result['success'] is True
        assert result['success_count'] == 0  # Нет данных для обновления
        assert (
            await db_pool.fetchval('SELECT metrics_ack FROM nodes_protocols WHERE id=$1', seed['vnode_id']) == 'a' * 32
        )
        # Трафик НЕ обновился (нет данных)
        async with db_pool.acquire() as conn:
            user_a = await conn.fetchrow(
                """
                SELECT us.traffic_used_day_mb 
                FROM user_subs us 
                JOIN users u ON u.id = us.user_id 
                WHERE u.tg_username = $1
            """,
                "user_a_should_block",
            )
            assert user_a['traffic_used_day_mb'] == 500

    async def test_collect_metrics_no_nodes(self, arq_ctx):
        """
        Edge case: пустой список нод.
        """
        # Act
        result = await collect_traffic_metrics(arq_ctx, [])
        # Assert
        assert result['success'] is True
        assert result['nodes_total'] == 0
        assert result['success_count'] == 0
        assert result['error_count'] == 0


# Импортируем FakeAiohttpSession из conftest
from web.arq_worker.tests.conftest import FakeAiohttpSession  # noqa: E402
