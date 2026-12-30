"""
Integration тесты для Robokassa Payment API.

Тестируем 2 эндпоинта:
1. POST /api/v1/tg-bot/robokassa/get_pay_link - генерация ссылки на оплату
2. POST /api/v1/robokassa/webhook - обработка постбэка от Robokassa

Используем имитацию webhook с правильной сигнатурой вместо реального взаимодействия.
"""

import pytest  # noqa: I001
from datetime import UTC, datetime
from urllib.parse import urlparse, parse_qs
import httpx

from fastapi import FastAPI

from web.sub.api.robo_payment.payment_api import router
from web.sub.api.robo_payment.handlers import create_signature, payment_meta4signature_string, crypt_strategy
from web.sub.config_dir.config import env
from web.sub.config_dir.env_modes import PayMode


pytestmark = pytest.mark.asyncio


@pytest.fixture(scope="session")
def test_payment_app():
    """
    FastAPI приложение для тестирования payment API (создаётся один раз на сессию).
    """
    app = FastAPI()
    app.include_router(router)
    return app


@pytest.fixture(scope="function")
async def test_payment_client(test_payment_app, db_pool, redis_pool, payment_seed, monkeypatch):
    """
    HTTP клиент для тестирования payment API.

    Setup:
    1. Устанавливает db_pool, redis, mock arq_pool в app.state
    2. Создаёт httpx.AsyncClient с ASGITransport

    Teardown:
    1. Закрывает AsyncClient
    2. Очищает state
    """
    from unittest.mock import AsyncMock, MagicMock

    monkeypatch.setattr(env, 'tg_bot_service_private_ip', {'10.0.0.2'})
    # Mock arq_pool
    mock_arq = AsyncMock()
    mock_job = MagicMock()
    mock_job.job_id = "test-payment-job-id"
    mock_arq.enqueue_job = AsyncMock(return_value=mock_job)
    try:
        # Setup: устанавливаем зависимости
        test_payment_app.state.pg_pool = db_pool
        test_payment_app.state.redis = redis_pool
        test_payment_app.state.arq_pool = mock_arq
        # Создаём HTTP клиент
        transport = httpx.ASGITransport(app=test_payment_app, client=('10.0.0.2', 1234))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            ac.mock_arq = mock_arq  # Добавляем mock для доступа в тестах
            yield ac
    finally:
        # Teardown: очищаем state
        for attr in ['pg_pool', 'redis', 'arq_pool']:
            if hasattr(test_payment_app.state, attr):
                delattr(test_payment_app.state, attr)


def create_valid_webhook_payload_dict(
    order_id: int,
    user_id: int,
    sub_plan_id: int,
    offer_id: int,
    amount: str = "500.00",
    sub_days: int = 30,
    is_test: int | None = None,
):
    """
    Генерирует валидный webhook payload с правильной сигнатурой.

    Использует те же алгоритмы что и продакшн код для генерации валидной подписи.
    Возвращает dict для form data (не Pydantic модель).

    ВАЖНО: Shp_offer_id - обязательное поле в схеме WebhookRoboPayload.
    """
    # Формируем payment_meta для подписи
    payment_meta_for_signature = {
        'Shp_offer_id': offer_id,
        'Shp_sub_plan_id': sub_plan_id,
        'Shp_user_id': user_id,
    }
    # Создаём сигнатуру (используем robo_passw_2 для webhook)
    meta_str = payment_meta4signature_string(payment_meta_for_signature)
    signature_string = create_signature(env.robo_passw_2, amount, order_id, meta_str, merchant_login='')
    signature_hash = crypt_strategy[env.robo_crypt_algorithm](signature_string.encode('utf-8')).hexdigest()
    resolved_is_test = (0 if env.pay_mode == PayMode.PROD else 1) if is_test is None else is_test
    # Возвращаем dict для form data
    return {
        'OutSum': amount,
        'InvId': order_id,
        'SignatureValue': signature_hash,
        'Shp_user_id': user_id,
        'Shp_sub_plan_id': sub_plan_id,
        'Shp_offer_id': offer_id,
        'IsTest': resolved_is_test,
    }


def purchase(seed):
    return dict(tg_id=700001, sub_plan_id=seed['plan_id'], offer_id=seed['offer_id'], description='Тест')


async def test_bot_link_contract(test_payment_client, payment_seed):
    """Прямой HTTP-контракт маршрута /api/v1/tg-bot/robokassa/get_pay_link без импорта пакета bot."""
    response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed))
    assert response.status_code == 200
    body = response.json()
    assert body['success'] is True
    assert parse_qs(urlparse(body['payment_url']).query)['Shp_user_id'] == [str(payment_seed['user_id'])]


async def test_expired_sub_revoke_preserves_paid_order_webhook_and_revenue(test_payment_client, payment_seed, db_pool):
    """После оплаты и отзыва истёкшей подписки pay_orders.status остаётся success, повтор webhook -> 200 OK, дашборд сохраняет выручку."""
    from web.arq_worker.data.sql_queries.action_core_proto_sql import BulkActionsQueries

    # 1. Создаём заказ и оплачиваем его подписанным webhook
    create_resp = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed))
    assert create_resp.status_code == 200
    query_params = parse_qs(urlparse(create_resp.json()['payment_url']).query)
    order_id = int(query_params['InvId'][0])
    out_sum = query_params['OutSum'][0]
    webhook_data = create_valid_webhook_payload_dict(
        order_id=order_id,
        user_id=payment_seed['user_id'],
        sub_plan_id=payment_seed['plan_id'],
        offer_id=payment_seed['offer_id'],
        amount=out_sum,
    )

    first_webhook = await test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data)
    assert first_webhook.status_code == 200
    assert first_webhook.text == f'OK{order_id}'

    # 2. Истекаем подписку и запускаем SQL-отзыв (revoke_sub_plan_by_expire)
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE user_subs SET expire_date = now() - interval '1 hour', infinite_expire = false WHERE order_id = $1",
            order_id,
        )
        await BulkActionsQueries(conn).get_and_lock_expired_subs_grouped_by_node()

        status_after = await conn.fetchval('SELECT status FROM pay_orders WHERE id = $1', order_id)
        is_active_after = await conn.fetchval('SELECT is_active FROM user_subs WHERE order_id = $1', order_id)
        revenue_row = await conn.fetchrow(
            "SELECT count(*) AS paid_24h, coalesce(sum(cost), 0) AS revenue_24h_kopecks "
            "FROM pay_orders WHERE status = 2 AND timestamp BETWEEN now() - interval '24 hours' AND now()"
        )

    assert is_active_after is False
    assert status_after == 2  # PayStatuses.success
    assert revenue_row['paid_24h'] >= 1
    assert revenue_row['revenue_24h_kopecks'] >= 500

    # 3. Повтор подписанного webhook возвращает 200 OK{InvId}, а не 409
    repeat_webhook = await test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data)
    assert repeat_webhook.status_code == 200
    assert repeat_webhook.text == f'OK{order_id}'


async def test_untrusted_order(test_payment_app, test_payment_client, payment_seed, db_pool, redis_pool):
    transport = httpx.ASGITransport(app=test_payment_app, client=('192.0.2.4', 443))
    before = await redis_pool.dbsize()
    async with httpx.AsyncClient(transport=transport, base_url='http://test') as ac:
        assert (await ac.post('/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed))).status_code == 403
        response = await ac.post(
            '/api/v1/tg-bot/robokassa/get_pay_link',
            json=purchase(payment_seed),
            headers={'X-Forwarded-For': '127.0.0.1'},
        )
        assert response.status_code == 403
        assert not await db_pool.fetchval('SELECT id FROM pay_orders WHERE user_id=$1', payment_seed['user_id'])
        assert await redis_pool.dbsize() == before


async def test_bot_requires_telegram_identity(test_payment_client, payment_seed, db_pool, redis_pool):
    client = test_payment_client
    path = '/api/v1/tg-bot/robokassa/get_pay_link'
    data = purchase(payment_seed)
    before = await redis_pool.dbsize()
    assert (await client.post(path, json={**data, 'user_id': payment_seed['user_id']})).status_code == 422
    assert (await client.post(path, json=data, headers={'x-forwarded-for': '10.0.0.2'})).status_code == 403
    assert (await client.post('/api/v1/robokassa/get_pay_link', json=data)).status_code == 404
    await db_pool.execute('UPDATE users SET is_deleted=true WHERE id=$1', payment_seed['user_id'])
    assert (await client.post(path, json=data)).status_code == 404
    assert not await db_pool.fetchval('SELECT id FROM pay_orders WHERE user_id=$1', payment_seed['user_id'])
    assert await redis_pool.dbsize() == before


async def test_archive_waits_for_order(db_pool, payment_seed):
    import asyncpg

    from web.sub.data.sql_queries.payment_sql import PaymentQueries

    plan, offer = payment_seed['plan_id'], payment_seed['offer_id']
    archive = 'UPDATE sub_plans SET is_deleted=true WHERE id=$1'
    async with db_pool.acquire() as buyer, db_pool.acquire() as admin:
        orders = PaymentQueries(buyer)
        async with buyer.transaction():
            assert await orders.order_subscription(700001, plan, offer)
            with pytest.raises(asyncpg.LockNotAvailableError):
                async with admin.transaction():
                    await admin.execute("SET LOCAL lock_timeout='100ms'")
                    await admin.execute(archive, plan)
        await admin.execute(archive, plan)
        assert await orders.order_subscription(700001, plan, offer) is None


async def test_wrong_payment_fields(test_payment_client, payment_seed, db_pool, redis_pool):
    seed = payment_seed
    response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(seed))
    params = parse_qs(urlparse(response.json()['payment_url']).query)
    order = int(params['InvId'][0])
    valid = dict(
        order_id=order,
        user_id=seed['user_id'],
        sub_plan_id=seed['plan_id'],
        offer_id=seed['offer_id'],
        amount='5.00',
    )
    for wrong in [
        dict(amount='0.01'),
        dict(user_id=999999),
        dict(offer_id=999999),
        dict(sub_plan_id=999999),
        dict(order_id=999999),
        {},
    ]:
        form = create_valid_webhook_payload_dict(**(valid | wrong))
        if not wrong:
            form['SignatureValue'] = 'bad'
        result = await test_payment_client.post('/api/v1/robokassa/webhook', data=form)
        assert result.status_code == 400
    assert await db_pool.fetchval('SELECT status FROM pay_orders WHERE id=$1', order) == 1
    assert not await db_pool.fetchval('SELECT id FROM user_subs WHERE order_id=$1', order)


@pytest.mark.parametrize('failure', ['ttl', 'rollback', 'parallel', 'delete', 'change', 'queue', 'archive'])
async def test_payment_retry(test_payment_client, payment_seed, db_pool, redis_pool, failure):
    import asyncio

    import asyncpg

    client, seed = test_payment_client, payment_seed
    await db_pool.execute('UPDATE sub_plan_offers SET traffic_limit_mb=50000 WHERE id=$1', seed['offer_id'])
    response = await client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(seed))
    params = parse_qs(urlparse(response.json()['payment_url']).query)
    order = int(params['InvId'][0])
    payload = create_valid_webhook_payload_dict(order, seed['user_id'], seed['plan_id'], seed['offer_id'], '5.00')

    async def send():
        return await client.post('/api/v1/robokassa/webhook', data=payload)

    if failure == 'ttl':
        await db_pool.execute("UPDATE pay_orders SET timestamp=now()-interval '2 hours' WHERE id=$1", order)
    elif failure == 'rollback':
        await db_pool.execute('ALTER TABLE sub_nodes_outbox ADD CONSTRAINT test_reject_event CHECK (false) NOT VALID')
        try:
            with pytest.raises(asyncpg.CheckViolationError):
                await send()
        finally:
            await db_pool.execute('ALTER TABLE sub_nodes_outbox DROP CONSTRAINT test_reject_event')
        assert await db_pool.fetchval('SELECT status FROM pay_orders WHERE id=$1', order) == 1
        assert not await db_pool.fetchval('SELECT id FROM user_subs WHERE order_id=$1', order)
    elif failure == 'archive':
        await db_pool.execute('UPDATE sub_plans SET is_deleted=true WHERE id=$1', seed['plan_id'])
        assert (await client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(seed))).status_code >= 400
        assert await db_pool.fetchval('SELECT count(*) FROM pay_orders WHERE user_id=$1', seed['user_id']) == 1
    elif failure == 'delete':
        await db_pool.execute('DELETE FROM sub_plan_offers WHERE id=$1', seed['offer_id'])
    elif failure == 'change':
        await db_pool.execute(
            'UPDATE sub_plan_offers SET cost=999, ttl_days=99, is_active=false WHERE id=$1', seed['offer_id']
        )
    elif failure == 'parallel':
        assert [r.status_code for r in await asyncio.gather(send(), send())] == [200, 200]
    elif failure == 'queue':
        client.mock_arq.enqueue_job.side_effect = ConnectionError()
    assert (await send()).status_code == 200
    query = """SELECT s.id, s.used_mb_limit, s.expire_date FROM user_subs s JOIN pay_orders p ON p.id=s.order_id
               WHERE p.id=$1 AND p.status=2 AND s.used_mb_limit=50000
               AND s.expire_date BETWEEN now() + interval '30 days' - interval '1 minute'
               AND now() + interval '30 days' + interval '1 minute'"""
    sub = await db_pool.fetchrow(query, order)
    assert sub is not None
    if failure == 'archive':
        from web.sub.data.sql_queries.tg_routing_sql import TgRoutingQueries

        async with db_pool.acquire() as conn:
            catalog = TgRoutingQueries(conn)
            assert not any(p['id'] == seed['plan_id'] for p in await catalog.get_shop_sub_plans())
            plans = await catalog.get_tg_user_subs(700001)
            assert len(plans) == 1
            assert plans[0]['offer_prices'] in ([], '[]')
    with pytest.raises(asyncpg.ForeignKeyViolationError):
        await db_pool.execute('DELETE FROM pay_orders WHERE id=$1', order)
    assert (await send()).status_code == 200
    assert await db_pool.fetchrow(query, order) == sub
    events = await db_pool.fetch('SELECT node_proto_id FROM sub_nodes_outbox WHERE user_sub_id=$1', sub['id'])
    assert len(events) == len({e['node_proto_id'] for e in events}) == 3
    from web.data.sql_queries.dashboard_sql import DashboardQueries

    async with db_pool.acquire() as conn:
        assert (await DashboardQueries(conn).summary())['orders'] == {'paid_24h': 1, 'revenue_24h_kopecks': 500}
    if failure == 'queue':
        from web.arq_worker.funcs.bulk_action_on_core_proto import bulk_action_users_by_node
        from web.arq_worker.funcs.outbox_cleaner import retry_stuck_core_proto_actions
        from web.arq_worker.tests.conftest import FakeAiohttpSession

        await db_pool.execute(
            "UPDATE sub_nodes_outbox SET created_at=now()-interval '2 hours' WHERE user_sub_id=$1", sub['id']
        )
        client.mock_arq.enqueue_job.reset_mock(side_effect=True)
        ctx = dict(pg_pool=db_pool, arq_redis=client.mock_arq, aio_http=FakeAiohttpSession())
        assert (await retry_stuck_core_proto_actions(ctx))['stuck_len'] == 3
        for call in client.mock_arq.enqueue_job.await_args_list:
            await bulk_action_users_by_node(ctx, *call.args[1:])
        assert not await db_pool.fetchval('SELECT id FROM sub_nodes_outbox WHERE user_sub_id=$1', sub['id'])
        assert len(ctx['aio_http'].put_calls) == 3


class TestCreatePaymentLink:
    """Integration тесты для POST /api/v1/tg-bot/robokassa/get_pay_link"""

    async def test_create_pay_link_success(self, test_payment_client, payment_seed, redis_pool):
        """
        Успешное создание ссылки на оплату.

        Проверяем:
        - Статус 200
        - Формат ответа (success, message, payment_url)
        - Структуру payment_url
        - Создание записи в payed_subs
        """
        # Arrange
        payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Тестовая подписка Premium',
        }
        # Act
        response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=payload)
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data['success'] is True
        assert 'payment_url' in data
        assert 'message' in data
        # Проверяем URL
        payment_url = data['payment_url']
        parsed_url = urlparse(payment_url)
        query_params = parse_qs(parsed_url.query)
        # Проверяем параметры в URL
        assert 'MerchantLogin' in query_params
        # OutSum может быть '5' или '5.00' (зависит от форматирования Decimal)
        assert query_params['OutSum'][0] in ['5', '5.00']  # 500 копеек = 5.00 рублей
        assert 'InvId' in query_params
        assert 'SignatureValue' in query_params
        assert 'Shp_user_id' in query_params
        assert set(k for k in query_params if k.startswith('Shp_')) == {
            'Shp_user_id',
            'Shp_offer_id',
            'Shp_sub_plan_id',
        }

    async def test_create_pay_link_invalid_user(self, test_payment_client, payment_seed):
        """
        Несуществующий tg_id → 404.
        """
        # Arrange
        payload = {
            'tg_id': 999999,  # Несуществующий
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Тест',
        }
        # Act
        response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=payload)
        # Assert
        assert response.status_code == 404
        data = response.json()
        assert 'detail' in data
        assert data['detail']['success'] is False

    async def test_create_pay_link_invalid_plan(self, test_payment_client, payment_seed):
        """
        Несуществующий offer_id → 404.
        API валидирует существование оффера при создании ссылки через order_subscription.
        """
        # Arrange
        payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': 999999,  # Несуществующий
            'description': 'Тест',
        }
        # Act
        response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=payload)
        # Assert - 404 так как оффер не найден
        assert response.status_code == 404
        data = response.json()
        assert data['detail']['success'] is False

    async def test_create_pay_link_signature_valid(self, test_payment_client, payment_seed):
        """
        Проверяем что сигнатура в URL валидна.

        Пересчитываем сигнатуру и сравниваем с той что в URL.
        """
        # Arrange
        payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Premium план',
        }
        # Act
        response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=payload)
        # Assert
        data = response.json()
        parsed_url = urlparse(data['payment_url'])
        query_params = parse_qs(parsed_url.query)
        # Извлекаем данные из URL
        out_sum = query_params['OutSum'][0]
        inv_id = int(query_params['InvId'][0])
        signature_from_url = query_params['SignatureValue'][0]
        # Собираем Shp_ параметры
        shp_params = {k: v[0] for k, v in query_params.items() if k.startswith('Shp_')}
        # Пересчитываем сигнатуру
        meta_str = payment_meta4signature_string(shp_params)
        signature_string = create_signature(
            env.robo_passw_1, out_sum, inv_id, meta_str, merchant_login=env.robo_shop_login
        )
        expected_signature = crypt_strategy[env.robo_crypt_algorithm](signature_string.encode('utf-8')).hexdigest()
        # Сравниваем
        assert signature_from_url.lower() == expected_signature.lower()

    async def test_create_pay_link_expiration_date_iso_utc(self, test_payment_client, payment_seed):
        """
        ExpirationDate должен быть в формате ISO 8601 с явным UTC (суффикс Z)
        и указывать время ~+15 минут от текущего UTC.
        """
        payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Проверка ExpirationDate',
        }
        before = datetime.now(UTC)
        response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=payload)
        after = datetime.now(UTC)

        assert response.status_code == 200
        parsed_url = urlparse(response.json()['payment_url'])
        query_params = parse_qs(parsed_url.query)
        assert 'ExpirationDate' in query_params

        exp_raw = query_params['ExpirationDate'][0]
        assert exp_raw.endswith('Z'), f"Ожидался ISO 8601 UTC с суффиксом Z, получено: {exp_raw}"
        assert 'T' in exp_raw, f"Ожидался разделитель T (ISO 8601), получено: {exp_raw}"
        exp_dt = datetime.fromisoformat(exp_raw)
        assert exp_dt.tzinfo == UTC
        # С учётом округления до секунд: 899..901 сек от момента запроса
        assert 898 <= (exp_dt - before).total_seconds() <= 902 + (after - before).total_seconds()

    async def test_create_pay_link_creates_order_in_db(self, test_payment_client, payment_seed, db_pool):
        """
        Проверяем что создаётся запись в pay_orders со статусом pending.
        user_subs создаётся только при обработке webhook, а не при создании ссылки.
        """
        # Arrange
        payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'VIP план',
        }
        # Act
        response = await test_payment_client.post('/api/v1/tg-bot/robokassa/get_pay_link', json=payload)
        # Assert
        data = response.json()
        parsed_url = urlparse(data['payment_url'])
        query_params = parse_qs(parsed_url.query)
        order_id = int(query_params['InvId'][0])
        # Проверяем запись в БД (только pay_orders, user_subs ещё нет)
        async with db_pool.acquire() as conn:
            order = await conn.fetchrow(
                """
                SELECT po.id, po.user_id, po.status
                FROM pay_orders po
                WHERE po.id = $1
            """,
                order_id,
            )
        assert order is not None
        assert order['user_id'] == payment_seed['user_id']
        assert order['status'] == 1  # PayStatuses.pending


class TestWebhookProcessing:
    """Integration тесты для POST /api/v1/robokassa/webhook"""

    async def test_webhook_success(self, test_payment_client, payment_seed, redis_pool, db_pool):
        """
        Успешная обработка webhook с валидной сигнатурой.

        Проверяем:
        - Статус 200
        - Ответ OK{InvId}
        - Активация подписки
        """
        # Arrange - создаём order
        create_link_payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Test',
        }
        link_response = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=create_link_payload
        )
        link_data = link_response.json()
        parsed_url = urlparse(link_data['payment_url'])
        query_params = parse_qs(parsed_url.query)
        order_id = int(query_params['InvId'][0])
        # Создаём валидный webhook payload
        webhook_data = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount='5.00',  # 500 копеек = 5.00 рублей
        )
        # Act
        response = await test_payment_client.post(
            '/api/v1/robokassa/webhook',
            data=webhook_data,  # Form data
        )
        # Assert
        assert response.status_code == 200
        # FastAPI может вернуть либо plain text либо JSON-encoded
        assert response.text in [f"OK{order_id}", f'"OK{order_id}"']
        # Проверяем что подписка активирована
        async with db_pool.acquire() as conn:
            order = await conn.fetchrow(
                """
                SELECT us.is_active, us.expire_date, po.status
                FROM user_subs us
                JOIN pay_orders po ON po.id = us.order_id
                WHERE us.order_id = $1
            """,
                order_id,
            )
        assert order['is_active'] is True
        assert order['status'] == 2  # success
        assert order['expire_date'] is not None

    async def test_webhook_invalid_signature(self, test_payment_client, payment_seed):
        """
        Невалидная сигнатура → 400.
        """
        # Arrange
        webhook_data = {
            'OutSum': '5.00',  # 500 копеек = 5.00 рублей
            'InvId': 999,
            'SignatureValue': 'invalid_signature_hash_12345',
            'Shp_user_id': payment_seed['user_id'],
            'Shp_sub_plan_id': payment_seed['plan_id'],
            'Shp_offer_id': payment_seed['offer_id'],
        }
        # Act
        response = await test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data)
        # Assert
        assert response.status_code == 400
        data = response.json()
        assert 'Signature verification failed' in data['detail']

    async def test_webhook_idempotency(self, test_payment_client, payment_seed, redis_pool):
        """
        Идемпотентность: повторный webhook с тем же заказом не обрабатывается.

        Проверяем:
        - Первый запрос: OK{InvId}
        - Второй запрос: OK{InvId} (но без обработки)
        - Токен удалён после первого запроса
        """
        # Arrange - создаём order
        create_link_payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Test idempotency',
        }
        link_response = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=create_link_payload
        )
        link_data = link_response.json()
        parsed_url = urlparse(link_data['payment_url'])
        query_params = parse_qs(parsed_url.query)
        order_id = int(query_params['InvId'][0])
        webhook_data = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount='5.00',  # 500 копеек = 5.00 рублей
        )
        # Act - первый запрос
        response1 = await test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data)
        # Act - второй запрос (повторный)
        response2 = await test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data)
        # Assert
        assert response1.status_code == 200
        assert response2.status_code == 200
        # FastAPI может вернуть либо plain text либо JSON-encoded
        assert response1.text in [f"OK{order_id}", f'"OK{order_id}"']
        assert response2.text in [f"OK{order_id}", f'"OK{order_id}"']

    async def test_webhook_deactivates_old_subscription(self, test_payment_client, payment_seed, db_pool):
        """
        При активации новой подписки с тем же планом старая ОБНОВЛЯЕТСЯ (продлевается) через UPSERT.
        CONSTRAINT: (user_id, sub_plan_id) UNIQUE - у пользователя может быть только одна подписка на план.
        """
        # Arrange - создаём старую активную подписку
        async with db_pool.acquire() as conn:
            # Создаём pay_order с полными данными
            old_pay_order = await conn.fetchval(
                """
                INSERT INTO pay_orders (
                    sub_plan_id, offer_id, user_id, status,
                    infinite_expire, infinite_traffic,
                    traffic_limit_mb, traffic_limit_day_mb,
                    ttl_days, cost
                )
                SELECT sub_plan_id, id, $1, 2,
                    infinite_expire, infinite_traffic,
                    traffic_limit_mb, traffic_limit_day_mb,
                    ttl_days, cost
                FROM sub_plan_offers
                WHERE id = $2
                RETURNING id
            """,
                payment_seed['user_id'],
                payment_seed['offer_id'],
            )
            old_order_id = await conn.fetchval(
                """
                INSERT INTO user_subs (user_id, sub_plan_id, order_id, is_active, expire_date,
                                       uuid, b64_id, infinite_traffic, infinite_expire,
                                       traffic_limit_day, used_mb_limit, used_mb, traffic_used_day_mb, is_limited)
                VALUES ($1, $2, $3, true, now() + interval '10 days', $4, $5, false, false, 10240, 3000, 13, 0, false)
                RETURNING id
            """,
                payment_seed['user_id'],
                payment_seed['plan_id'],
                old_pay_order,
                'uuid-old-sub',
                'b64-old-sub',
            )
        await db_pool.execute('UPDATE sub_plan_offers SET traffic_limit_mb=5000 WHERE id=$1', payment_seed['offer_id'])
        before = await db_pool.fetchval('SELECT expire_date FROM user_subs WHERE id=$1', old_order_id)
        # Создаём новый order через API
        create_link_payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'New subscription',
        }
        link_response = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=create_link_payload
        )
        link_data = link_response.json()
        parsed_url = urlparse(link_data['payment_url'])
        query_params = parse_qs(parsed_url.query)
        new_order_id = int(query_params['InvId'][0])
        webhook_data = create_valid_webhook_payload_dict(
            order_id=new_order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount='5.00',  # 500 копеек = 5.00 рублей
        )
        # Act
        import asyncio
        from datetime import timedelta

        await db_pool.execute('DELETE FROM sub_plan_offers WHERE id=$1', payment_seed['offer_id'])
        await db_pool.execute('UPDATE sub_plans SET is_deleted=true WHERE id=$1', payment_seed['plan_id'])
        responses = await asyncio.gather(
            *(test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data) for _ in range(2))
        )
        assert [r.text for r in responses] == [f'OK{new_order_id}'] * 2
        # Assert - старая подписка ОБНОВЛЕНА (не создана новая запись)
        async with db_pool.acquire() as conn:
            updated_sub = await conn.fetchrow(
                """
                SELECT id, is_active, order_id, expire_date, used_mb_limit, used_mb FROM user_subs WHERE id = $1
            """,
                old_order_id,
            )
        # Подписка осталась с тем же ID, но обновлён order_id и is_active=true
        assert updated_sub is not None
        assert updated_sub['id'] == old_order_id
        assert updated_sub['is_active'] is True
        assert updated_sub['order_id'] == new_order_id  # Обновлён на новый заказ
        assert updated_sub['expire_date'] == before + timedelta(days=30)
        assert (updated_sub['used_mb_limit'], updated_sub['used_mb']) == (8000, 13)

    async def test_webhook_enqueues_arq_job(self, test_payment_client, payment_seed, db_pool):
        """
        Webhook ставит задачу action_on_core_proto_by_sub_plan в Arq с корректными параметрами.

        Проверяет:
        1. Задача вызвана с правильным именем
        2. Параметры содержат корректные данные пользователя (uuid, sub_id)
        3. sub_nodes содержит все необходимые поля из proto_templates
        4. sub_nodes_outbox создан для всех нод из vnodes_sub_plans
        5. Структура данных соответствует ожиданиям ARQ воркера
        """
        pending = payment_seed["vnode_id_10"]
        hidden = payment_seed["vnode_id_11"]
        async with db_pool.acquire() as conn:
            await conn.execute("UPDATE nodes_protocols SET reg_status = 1 WHERE id = $1", pending)
            await conn.execute("UPDATE nodes_protocols SET user_visible = false WHERE id = $1", hidden)

        # Arrange
        create_link_payload = {
            'tg_id': 700001,
            'sub_plan_id': payment_seed['plan_id'],
            'offer_id': payment_seed['offer_id'],
            'description': 'Test ARQ',
        }
        link_response = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=create_link_payload
        )
        link_data = link_response.json()
        parsed_url = urlparse(link_data['payment_url'])
        query_params = parse_qs(parsed_url.query)
        order_id = int(query_params['InvId'][0])
        webhook_data = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount='5.00',  # 500 копеек = 5.00 рублей
        )
        # Act
        response = await test_payment_client.post('/api/v1/robokassa/webhook', data=webhook_data)
        assert response.status_code == 200
        # Assert 1: Задача поставлена в очередь
        test_payment_client.mock_arq.enqueue_job.assert_called_once()
        call_args = test_payment_client.mock_arq.enqueue_job.call_args
        # Assert 2: Название задачи корректно
        task_name = call_args[0][0]
        assert task_name == 'action_on_core_proto_by_sub_plan', (
            f"Ожидалось название задачи 'action_on_core_proto_by_sub_plan', получено: {task_name}"
        )
        # Assert 3: Структура параметров (user_uuid, user_sub_id, sub_nodes, operation)
        assert len(call_args[0]) == 5, (
            f"Ожидалось 5 параметров (task_name, user_uuid, user_sub_id, sub_nodes, "
            f"operation), получено: {len(call_args[0])}"
        )
        user_uuid = call_args[0][1]
        user_sub_id = call_args[0][2]
        sub_nodes = call_args[0][3]
        operation = call_args[0][4]
        # Assert 4: user_uuid - валидный UUID
        import uuid as uuid_lib

        try:
            uuid_lib.UUID(user_uuid)
        except ValueError:
            pytest.fail(f"user_uuid не является валидным UUID: {user_uuid}")
        # Assert 5: user_sub_id - положительное целое число
        assert isinstance(user_sub_id, int) and user_sub_id > 0, (
            f"user_sub_id должен быть положительным int, получено: {user_sub_id} ({type(user_sub_id)})"
        )
        # Assert 6: operation - ADD (1 или 'add')
        assert operation in (1, 'add'), f"operation должна быть ADD (1 или 'add'), получено: {operation}"
        # Assert 7: sub_nodes - непустой список
        assert isinstance(sub_nodes, list) and len(sub_nodes) > 0, (
            f"sub_nodes должен быть непустым списком, получено: {type(sub_nodes)} "
            f"с длиной {len(sub_nodes) if isinstance(sub_nodes, list) else 'N/A'}"
        )
        # Assert 8: Каждая нода содержит все обязательные поля
        required_fields = {
            'node_proto_id',
            'private_ip',
            'api_port',
            'metrics_port',
            'proto_python_lib',
            'api_bulk_add_user_script',
            'api_bulk_delete_user_script',
            'bulk_add_script_custom_params',
            'bulk_delete_script_custom_params',
            'reload_core_command',
            'config_path',
            'constant_user_data_obj',
            'required_user_data_obj',
            'user_injectors',
            'event_id',
        }
        for idx, node in enumerate(sub_nodes):
            missing_fields = required_fields - set(node.keys())
            assert not missing_fields, (
                f"Нода #{idx} ({node.get('node_proto_id', '?')}) не содержит обязательные поля: {missing_fields}"
            )
            # Проверяем типы критичных полей
            assert isinstance(node['node_proto_id'], int), (
                f"node_proto_id должен быть int, получено: {type(node['node_proto_id'])}"
            )
            assert isinstance(node['private_ip'], str) and len(node['private_ip']) > 0, (
                "private_ip должен быть непустой строкой"
            )
            assert isinstance(node['api_port'], int) and node['api_port'] > 0, f"api_port должен быть положительным int"  # noqa: F541
            assert isinstance(node['proto_python_lib'], str), f"proto_python_lib должен быть строкой"  # noqa: F541
            assert isinstance(node['user_injectors'], list), f"user_injectors должен быть списком (может быть пустым)"  # noqa: F541
            assert isinstance(node['event_id'], int) and node['event_id'] > 0, (
                "event_id должен быть положительным int (outbox record id)"
            )
        # Assert 9: Проверяем outbox для локаций на активных нод-клиентах, включая скрытые
        async with db_pool.acquire() as conn:
            expected_node_ids = await conn.fetch(
                """
                SELECT vsp.node_proto_id
                FROM vnodes_sub_plans vsp
                JOIN nodes_protocols np ON np.id = vsp.node_proto_id AND np.reg_status = 2
                JOIN nodes n ON n.id = np.node_id AND n.is_active = true
                WHERE vsp.sub_plan_id = $1
                ORDER BY vsp.node_proto_id
            """,
                payment_seed['plan_id'],
            )
            expected_node_ids_set = {row['node_proto_id'] for row in expected_node_ids}
            actual_node_ids_set = {node['node_proto_id'] for node in sub_nodes}
            assert pending not in actual_node_ids_set
            assert hidden in actual_node_ids_set
            assert expected_node_ids_set == actual_node_ids_set, (
                f"sub_nodes содержит не те ноды. Ожидалось: {expected_node_ids_set}, получено: {actual_node_ids_set}"
            )
            # Проверяем что outbox записи действительно созданы
            outbox_records = await conn.fetch(
                """
                SELECT id, user_uuid, user_sub_id, operation, node_proto_id
                FROM sub_nodes_outbox
                WHERE user_sub_id = $1
                ORDER BY node_proto_id
            """,
                user_sub_id,
            )
            assert len(outbox_records) == len(sub_nodes), (
                f"Количество outbox записей ({len(outbox_records)}) не совпадает с количеством нод ({len(sub_nodes)})"
            )
            outbox_node_ids = {rec['node_proto_id'] for rec in outbox_records}
            assert outbox_node_ids == expected_node_ids_set, (
                f"outbox записи созданы не для всех нод. "
                f"Ожидалось: {expected_node_ids_set}, получено: {outbox_node_ids}"
            )
            # Проверяем что outbox записи содержат корректные данные
            for rec in outbox_records:
                assert rec['user_uuid'] == user_uuid, f"outbox.user_uuid не совпадает с переданным в ARQ"  # noqa: F541
                assert rec['user_sub_id'] == user_sub_id, f"outbox.user_sub_id не совпадает с переданным в ARQ"  # noqa: F541
                assert rec['operation'] == 1, f"outbox.operation должна быть ADD (1), получено: {rec['operation']}"


class TestPaymentReviewFixes:
    """TDD-тесты на исправления #3, #5, #6, #7 для Robokassa и активации подписок."""

    async def test_late_webhook_activates_expired_order(self, test_payment_client, payment_seed, db_pool):
        """#3: опоздавший валидный вебхук активирует заказ со статусом expired -> success."""
        from web.sub.anything import PayStatuses

        create_resp = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        assert create_resp.status_code == 200
        qp = parse_qs(urlparse(create_resp.json()['payment_url']).query)
        order_id = int(qp['InvId'][0])
        out_sum = qp['OutSum'][0]

        async with db_pool.acquire() as conn:
            await conn.execute('UPDATE pay_orders SET status = $1 WHERE id = $2', PayStatuses.expired, order_id)

        payload = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum,
        )
        resp = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload)
        assert resp.status_code == 200
        assert resp.text == f'OK{order_id}'

        async with db_pool.acquire() as conn:
            status_after = await conn.fetchval('SELECT status FROM pay_orders WHERE id = $1', order_id)
            sub_active = await conn.fetchval('SELECT is_active FROM user_subs WHERE order_id = $1', order_id)
        assert status_after == PayStatuses.success
        assert sub_active is True

    @pytest.mark.parametrize('bad_pass', ['', '   ', 'your_password_2_here'])
    async def test_webhook_rejects_unconfigured_password(
        self, test_payment_client, payment_seed, monkeypatch, bad_pass
    ):
        """#5: вебхук отклоняет пустой или дефолтный robo_passw_2 со статусом 503."""
        create_resp = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        qp = parse_qs(urlparse(create_resp.json()['payment_url']).query)
        order_id = int(qp['InvId'][0])
        out_sum = qp['OutSum'][0]

        monkeypatch.setattr(env, 'robo_passw_2', bad_pass)
        payload = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum,
        )
        resp = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload)
        assert resp.status_code == 503

    async def test_webhook_rejects_mismatched_is_test(self, test_payment_client, payment_seed, monkeypatch):
        """#5: в PROD отклоняется IsTest=1 (400), в TEST отклоняется IsTest=0 (400)."""
        create_resp = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        qp = parse_qs(urlparse(create_resp.json()['payment_url']).query)
        order_id = int(qp['InvId'][0])
        out_sum = qp['OutSum'][0]

        # В TEST режиме IsTest=0 -> 400
        monkeypatch.setattr(env, 'pay_mode', PayMode.TEST)
        payload_prod_in_test = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum,
            is_test=0,
        )
        resp1 = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload_prod_in_test)
        assert resp1.status_code == 400

        # В PROD режиме IsTest=1 -> 400
        monkeypatch.setattr(env, 'pay_mode', PayMode.PROD)
        payload_test_in_prod = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum,
            is_test=1,
        )
        resp2 = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload_test_in_prod)
        assert resp2.status_code == 400

    async def test_send_sub_link_enqueued_when_core_job_none_or_raises(
        self, test_payment_client, payment_seed, monkeypatch
    ):
        """#6: send_sub_link_tg_user ставится даже если action_on_core_proto_by_sub_plan вернула None или упала."""
        from unittest.mock import AsyncMock, MagicMock

        monkeypatch.setattr(env, 'tg_bot_token', '123456:TEST_TOKEN')

        # Случай 1: первая задача вернула None
        create_resp = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        qp = parse_qs(urlparse(create_resp.json()['payment_url']).query)
        order_id = int(qp['InvId'][0])
        out_sum = qp['OutSum'][0]

        tg_job = MagicMock(job_id='tg-job-1')
        test_payment_client.mock_arq.enqueue_job = AsyncMock(side_effect=[None, tg_job])

        payload = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum,
        )
        resp = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload)
        assert resp.status_code == 200
        called_names = [call.args[0] for call in test_payment_client.mock_arq.enqueue_job.call_args_list]
        assert 'send_sub_link_tg_user' in called_names

        # Случай 2: первая задача бросила исключение
        create_resp2 = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        qp2 = parse_qs(urlparse(create_resp2.json()['payment_url']).query)
        order_id2 = int(qp2['InvId'][0])
        out_sum2 = qp2['OutSum'][0]

        test_payment_client.mock_arq.enqueue_job = AsyncMock(side_effect=[RuntimeError('redis down'), tg_job])
        payload2 = create_valid_webhook_payload_dict(
            order_id=order_id2,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum2,
        )
        resp2 = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload2)
        assert resp2.status_code == 200
        called_names2 = [call.args[0] for call in test_payment_client.mock_arq.enqueue_job.call_args_list]
        assert 'send_sub_link_tg_user' in called_names2

    async def test_unlimited_to_limited_resets_used_mb(self, test_payment_client, payment_seed, db_pool):
        """#7: переход с безлимита на лимитный оффер обнуляет used_mb и traffic_used_day_mb."""
        create_resp = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        qp = parse_qs(urlparse(create_resp.json()['payment_url']).query)
        order_id = int(qp['InvId'][0])
        out_sum = qp['OutSum'][0]

        # Первая активация
        payload1 = create_valid_webhook_payload_dict(
            order_id=order_id,
            user_id=payment_seed['user_id'],
            sub_plan_id=payment_seed['plan_id'],
            offer_id=payment_seed['offer_id'],
            amount=out_sum,
        )
        assert (await test_payment_client.post('/api/v1/robokassa/webhook', data=payload1)).status_code == 200

        # Делаем текущую подписку безлимитной с большим накопленным трафиком
        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE user_subs
                SET infinite_traffic = true, used_mb_limit = NULL, used_mb = 500000, traffic_used_day_mb = 25000
                WHERE user_id = $1 AND sub_plan_id = $2
                """,
                payment_seed['user_id'],
                payment_seed['plan_id'],
            )
            # Создаём лимитный оффер
            limited_offer_id = await conn.fetchval(
                """
                INSERT INTO sub_plan_offers (
                    sub_plan_id, cost, ttl_days, traffic_limit_mb, traffic_limit_day_mb,
                    infinite_expire, infinite_traffic, is_active, position
                )
                VALUES ($1, 30000, 30, 10240, 1024, false, false, true, 99)
                RETURNING id
                """,
                payment_seed['plan_id'],
            )

        try:
            create_resp2 = await test_payment_client.post(
                '/api/v1/tg-bot/robokassa/get_pay_link',
                json=dict(
                    tg_id=700001,
                    sub_plan_id=payment_seed['plan_id'],
                    offer_id=limited_offer_id,
                    description='Лимитный',
                ),
            )
            assert create_resp2.status_code == 200
            qp2 = parse_qs(urlparse(create_resp2.json()['payment_url']).query)
            order_id2 = int(qp2['InvId'][0])
            out_sum2 = qp2['OutSum'][0]

            payload2 = create_valid_webhook_payload_dict(
                order_id=order_id2,
                user_id=payment_seed['user_id'],
                sub_plan_id=payment_seed['plan_id'],
                offer_id=limited_offer_id,
                amount=out_sum2,
            )
            resp2 = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload2)
            assert resp2.status_code == 200

            async with db_pool.acquire() as conn:
                row = await conn.fetchrow(
                    'SELECT infinite_traffic, used_mb, traffic_used_day_mb, used_mb_limit '
                    'FROM user_subs WHERE user_id = $1 AND sub_plan_id = $2',
                    payment_seed['user_id'],
                    payment_seed['plan_id'],
                )
            assert row['infinite_traffic'] is False
            assert row['used_mb'] == 0
            assert row['traffic_used_day_mb'] == 0
            assert row['used_mb_limit'] == 10240
        finally:
            async with db_pool.acquire() as conn:
                await conn.execute(
                    'DELETE FROM user_subs WHERE user_id = $1 AND sub_plan_id = $2',
                    payment_seed['user_id'],
                    payment_seed['plan_id'],
                )
                await conn.execute('DELETE FROM pay_orders WHERE offer_id = $1', limited_offer_id)
                await conn.execute('DELETE FROM sub_plan_offers WHERE id = $1', limited_offer_id)

    async def test_activate_subscription_rejects_deleted_user(self, test_payment_client, payment_seed, db_pool):
        """#7: activate_subscription не активирует подписку для удалённого пользователя (is_deleted=true)."""
        create_resp = await test_payment_client.post(
            '/api/v1/tg-bot/robokassa/get_pay_link', json=purchase(payment_seed)
        )
        qp = parse_qs(urlparse(create_resp.json()['payment_url']).query)
        order_id = int(qp['InvId'][0])
        out_sum = qp['OutSum'][0]

        async with db_pool.acquire() as conn:
            await conn.execute('UPDATE users SET is_deleted = true WHERE id = $1', payment_seed['user_id'])
        try:
            payload = create_valid_webhook_payload_dict(
                order_id=order_id,
                user_id=payment_seed['user_id'],
                sub_plan_id=payment_seed['plan_id'],
                offer_id=payment_seed['offer_id'],
                amount=out_sum,
            )
            resp = await test_payment_client.post('/api/v1/robokassa/webhook', data=payload)
            assert resp.status_code == 409
        finally:
            async with db_pool.acquire() as conn:
                await conn.execute('UPDATE users SET is_deleted = false WHERE id = $1', payment_seed['user_id'])
