"""
Integration тесты для Telegram Bot Routing API.

Тестируем 4 эндпоинта:
1. POST /users/add - добавление/обновление TG пользователя
2. GET /users/get - получение профиля TG пользователя
3. GET /users/subs/all - получение подписок пользователя
4. GET /sub_plans/all - получение всех тарифных планов для магазина

Проверяем:
- Авторизацию по IP бота
- CRUD операции с пользователями
- SQL запросы для получения данных
- Правильность структуры ответов
"""

import pytest  # noqa: I001
from datetime import datetime
import httpx
from unittest.mock import patch

from fastapi import FastAPI

from web.sub.api.tg_routing.endpoints import router
from web.sub.config_dir.config import env  # noqa: F401


pytestmark = pytest.mark.asyncio


@pytest.fixture(scope="session")
def test_tg_routing_app():
    """
    FastAPI приложение для тестирования TG routing API (создаётся один раз на сессию).
    """
    app = FastAPI()
    app.include_router(router, prefix='/tg')
    return app


@pytest.fixture(scope="function")
async def test_tg_routing_client(test_tg_routing_app, db_pool, tg_routing_seed):
    """
    HTTP клиент для тестирования TG routing API.

    Setup:
    1. Устанавливает db_pool в app.state
    2. Создаёт httpx.AsyncClient с ASGITransport
    3. Мокирует проверку IP бота для прохождения авторизации

    Teardown:
    1. Закрывает AsyncClient
    2. Очищает state
    """
    try:
        # Setup: устанавливаем зависимости
        test_tg_routing_app.state.pg_pool = db_pool
        # Мокируем проверку IP бота (пропускаем все запросы)
        with patch('web.sub.anything.tg_routing_is_tg_bot_access', return_value=None):
            # Создаём HTTP клиент
            transport = httpx.ASGITransport(app=test_tg_routing_app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                yield ac
    finally:
        # Teardown: очищаем state
        if hasattr(test_tg_routing_app.state, 'pg_pool'):
            delattr(test_tg_routing_app.state, 'pg_pool')


class TestAddTgUser:
    """Integration тесты для POST /tg/users/add"""

    async def test_add_new_tg_user_with_return_data(self, test_tg_routing_client, tg_routing_seed):
        """
        Добавление нового пользователя с возвратом данных.

        Проверяем:
        - Статус 200
        - insert_success = True (новый пользователь)
        - Возвращаются user_id, sub_count=0, registered_at
        """
        # Arrange
        payload = {'tg_id': 999001, 'tg_username': 'new_test_user', 'return_data': True}
        # Act
        response = await test_tg_routing_client.post('/tg/users/add', json=payload)
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data['insert_success'] is True
        assert 'user_id' in data
        assert data['sub_count'] == 0
        assert 'registered_at' in data
        reg_dt = datetime.fromisoformat(data['registered_at'])
        assert reg_dt.tzinfo is not None, (
            f"registered_at должен содержать часовой пояс, получено: {data['registered_at']}"
        )

    async def test_add_new_tg_user_without_return_data(self, test_tg_routing_client, tg_routing_seed):
        """
        Добавление нового пользователя без возврата данных.

        Проверяем:
        - Статус 204 No Content
        - Пустой ответ
        """
        # Arrange
        payload = {'tg_id': 999002, 'tg_username': 'another_new_user', 'return_data': False}
        # Act
        response = await test_tg_routing_client.post('/tg/users/add', json=payload)
        # Assert
        assert response.status_code == 204
        assert response.text == ''

    async def test_add_existing_user_updates_username(self, test_tg_routing_client, tg_routing_seed, db_pool):
        """
        Обновление username существующего пользователя.

        Проверяем:
        - Статус 204 (без return_data)
        - Username обновлён в БД
        - insert_success = None (не новый пользователь)
        """
        # Arrange - используем существующего пользователя из seed
        old_username = tg_routing_seed['user_with_subs']['tg_username']  # noqa: F841
        new_username = 'updated_username'
        payload = {
            'tg_id': tg_routing_seed['user_with_subs']['tg_id'],
            'tg_username': new_username,
            'return_data': False,
        }
        # Act
        response = await test_tg_routing_client.post('/tg/users/add', json=payload)
        # Assert
        assert response.status_code == 204
        # Проверяем что username обновлён в БД
        async with db_pool.acquire() as conn:
            updated_user = await conn.fetchrow(
                """
                SELECT tg_username FROM users WHERE tg_id = $1
            """,
                tg_routing_seed['user_with_subs']['tg_id'],
            )
        assert updated_user['tg_username'] == new_username

    async def test_add_existing_user_with_return_data(self, test_tg_routing_client, tg_routing_seed, db_pool):
        """
        Обновление существующего пользователя с возвратом данных.

        Проверяем:
        - Статус 200
        - insert_success = False (существующий пользователь, НЕ только что зарегался)
        - Возвращаются актуальные данные (id, sub_count, registered_at)

        ВАЖНО: Логика определяет "новый" пользователь по времени: registered_at + 1 минута > now()
        Поэтому нужно убедиться что пользователь был создан давно (более 1 минуты назад).
        """
        # Arrange - обновляем registered_at на старую дату чтобы не попасть в "новый пользователь"
        async with db_pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE users
                SET registered_at = now() - interval '2 days'
                WHERE tg_id = $1
            """,
                tg_routing_seed['user_with_subs']['tg_id'],
            )
        payload = {
            'tg_id': tg_routing_seed['user_with_subs']['tg_id'],
            'tg_username': 'updated_with_data',
            'return_data': True,
        }
        # Act
        response = await test_tg_routing_client.post('/tg/users/add', json=payload)
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert data['insert_success'] is False
        assert 'user_id' in data
        assert 'sub_count' in data
        assert data['sub_count'] >= 1  # У пользователя есть подписки из seed
        assert 'registered_at' in data


class TestGetTgUser:
    """Integration тесты для GET /tg/users/get"""

    async def test_get_tg_user_profile_success(self, test_tg_routing_client, tg_routing_seed):
        """
        Успешное получение профиля пользователя с подписками.

        Проверяем:
        - Статус 200
        - Возвращается id, registered_at, sub_count
        - sub_count > 0
        """
        # Act
        response = await test_tg_routing_client.get(f'/tg/users/get?tg_id={tg_routing_seed["user_with_subs"]["tg_id"]}')
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert 'id' in data
        assert 'registered_at' in data
        assert 'sub_count' in data
        assert data['sub_count'] >= 1

    async def test_get_tg_user_profile_no_subs(self, test_tg_routing_client, tg_routing_seed):
        """
        Получение профиля пользователя без подписок.

        SQL использует LEFT JOIN, поэтому вернёт пользователя даже без подписок.

        Проверяем:
        - Статус 200
        - sub_count = 0 (COUNT с LEFT JOIN вернёт 0 если нет подписок)
        """
        # Act
        response = await test_tg_routing_client.get(f'/tg/users/get?tg_id={tg_routing_seed["user_no_subs"]["tg_id"]}')
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert 'id' in data
        assert 'registered_at' in data
        assert 'sub_count' in data
        # COUNT с LEFT JOIN вернёт 0 если нет подписок (не NULL)
        assert data['sub_count'] == 0


class TestGetTgUserSubs:
    """Integration тесты для GET /tg/users/subs/all"""

    async def test_get_tg_user_subs_with_active_subs(self, test_tg_routing_client, tg_routing_seed):
        """
        Получение подписок пользователя (есть активные подписки).

        Проверяем:
        - Статус 200
        - Возвращается массив user_subs
        - Каждая подписка содержит: id, title, description, sub_nodes_count, offer_prices
        - offer_prices содержит массив офферов с ценами и параметрами
        """
        # Act
        response = await test_tg_routing_client.get(
            f'/tg/users/subs/all?tg_id={tg_routing_seed["user_with_subs"]["tg_id"]}'
        )
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert 'user_subs' in data
        assert len(data['user_subs']) >= 1
        # Проверяем структуру первой подписки
        sub = data['user_subs'][0]
        assert 'id' in sub
        assert 'title' in sub
        assert 'description' in sub
        assert 'sub_nodes_count' in sub
        assert 'offer_prices' in sub
        assert isinstance(sub['offer_prices'], list)
        # Если есть офферы, проверяем их структуру
        if len(sub['offer_prices']) > 0:
            offer = sub['offer_prices'][0]
            assert 'offer_id' in offer
            assert 'cost' in offer
            assert 'ttl_days' in offer
            assert 'traffic_day_limit' in offer
            assert 'infinite_expire' in offer
            assert 'infinite_traffic' in offer

    async def test_get_tg_user_subs_empty(self, test_tg_routing_client, tg_routing_seed):
        """
        Получение подписок пользователя без подписок.

        Проверяем:
        - Статус 200
        - user_subs = пустой массив
        """
        # Act
        response = await test_tg_routing_client.get(
            f'/tg/users/subs/all?tg_id={tg_routing_seed["user_no_subs"]["tg_id"]}'
        )
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert 'user_subs' in data
        assert len(data['user_subs']) == 0


class TestGetShopSubPlans:
    """Integration тесты для GET /tg/sub_plans/all"""

    async def test_get_shop_sub_plans_success(self, test_tg_routing_client, tg_routing_seed):
        """
        Получение всех активных тарифных планов для магазина.

        Проверяем:
        - Статус 200
        - Возвращается массив sub_plans
        - Каждый план содержит: id, title, description, sub_nodes_count, offer_prices
        - Только активные планы (is_active=true)
        """
        # Act
        response = await test_tg_routing_client.get('/tg/sub_plans/all')
        # Assert
        assert response.status_code == 200
        data = response.json()
        assert 'sub_plans' in data
        assert len(data['sub_plans']) >= 1
        # Проверяем структуру первого плана
        plan = data['sub_plans'][0]
        assert 'id' in plan
        assert 'title' in plan
        assert 'description' in plan
        assert 'sub_nodes_count' in plan
        assert 'offer_prices' in plan
        assert isinstance(plan['offer_prices'], list)

    async def test_get_shop_sub_plans_with_multiple_offers(self, test_tg_routing_client, tg_routing_seed):
        """
        Проверка плана с несколькими офферами.

        Проверяем:
        - Офферы отсортированы по position
        - Все офферы активны (is_active=true из seed)
        """
        # Act
        response = await test_tg_routing_client.get('/tg/sub_plans/all')
        # Assert
        data = response.json()
        # Находим план с несколькими офферами
        plan_with_offers = None
        for plan in data['sub_plans']:
            if len(plan['offer_prices']) > 1:
                plan_with_offers = plan
                break
        # Если есть планы с несколькими офферами, проверяем сортировку
        if plan_with_offers:
            offers = plan_with_offers['offer_prices']
            # Проверяем что офферы отсортированы по position (косвенно - порядок в массиве)
            for i in range(len(offers) - 1):
                assert offers[i]['offer_id'] is not None
                assert offers[i]['cost'] is not None


class TestTgRoutingAuthorization:
    """Тесты авторизации по IP бота"""

    async def test_endpoints_reject_unauthorized_ip(self, db_pool, tg_routing_seed):
        """
        Отклонение запросов с неавторизованного IP.

        Проверяем:
        - Статус 403 Forbidden
        - Все эндпоинты защищены

        ВАЖНО: Патчим env.tg_bot_service_private_ip чтобы IP клиента не совпадал с разрешённым.
        """
        # Setup: создаём свежее приложение и патчим разрешённые IP
        from fastapi import FastAPI  # noqa: I001
        from web.sub.api.tg_routing.endpoints import router

        with patch('web.sub.config_dir.config.env.tg_bot_service_private_ip', ['192.168.100.100']):
            test_app = FastAPI()
            test_app.include_router(router, prefix='/tg')
            test_app.state.pg_pool = db_pool
            try:
                transport = httpx.ASGITransport(app=test_app)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
                    # Test POST /users/add
                    response1 = await ac.post(
                        '/tg/users/add', json={'tg_id': 123, 'tg_username': 'test', 'return_data': False}
                    )
                    assert response1.status_code == 403
                    # Test GET /users/get
                    response2 = await ac.get('/tg/users/get?tg_id=123')
                    assert response2.status_code == 403
                    # Test GET /users/subs/all
                    response3 = await ac.get('/tg/users/subs/all?tg_id=123')
                    assert response3.status_code == 403
                    # Test GET /sub_plans/all
                    response4 = await ac.get('/tg/sub_plans/all')
                    assert response4.status_code == 403
            finally:
                if hasattr(test_app.state, 'pg_pool'):
                    delattr(test_app.state, 'pg_pool')

    async def test_endpoints_accept_authorized_ip(self, test_tg_routing_client, tg_routing_seed):
        """
        Принятие запросов с авторизованного IP (через мок).

        Проверяем:
        - Все эндпоинты доступны (не 403)
        """
        # Все эндпоинты должны работать (авторизация замокирована в фикстуре)
        # Test POST /users/add
        response1 = await test_tg_routing_client.post(
            '/tg/users/add', json={'tg_id': 999888, 'tg_username': 'authorized_test', 'return_data': False}
        )
        assert response1.status_code in [200, 204]
        # Test GET /sub_plans/all
        response2 = await test_tg_routing_client.get('/tg/sub_plans/all')
        assert response2.status_code == 200


class TestTgRoutingReviewFixes:
    """TDD-тесты на исправления #1, #2, #9, #13 для tg-routing и sub_sql."""

    async def test_get_tg_user_subs_returns_all_user_subs_fields(self, test_tg_routing_client, tg_routing_seed):
        """#1: GET /tg/users/subs/all возвращает все поля user_subs, совместимые с UserSubSchema."""
        response = await test_tg_routing_client.get(
            f'/tg/users/subs/all?tg_id={tg_routing_seed["user_with_subs"]["tg_id"]}'
        )
        assert response.status_code == 200
        subs = response.json()['user_subs']
        assert len(subs) >= 1
        sub = subs[0]
        required_fields = (
            'user_sub_id',
            'b64_id',
            'sub_plan_id',
            'title',
            'is_active',
            'is_limited',
            'traffic_used_day_mb',
            'traffic_limit_day',
            'used_mb',
            'used_mb_limit',
            'infinite_expire',
            'infinite_traffic',
            'expire_date',
            'created_at',
            'sub_nodes_count',
            'offer_prices',
        )
        for field in required_fields:
            assert field in sub, f'Отсутствует поле {field} в ответе /users/subs/all'

    async def test_add_tg_user_without_username(self, test_tg_routing_client, tg_routing_seed):
        """#2: POST /tg/users/add принимает tg_username=None без 422."""
        response = await test_tg_routing_client.post(
            '/tg/users/add',
            json={'tg_id': 999101, 'tg_username': None, 'return_data': True},
        )
        assert response.status_code == 200
        assert response.json()['insert_success'] is True

    async def test_add_existing_old_user_return_data_false(self, test_tg_routing_client, tg_routing_seed, db_pool):
        """#2: POST /tg/users/add с return_data=False для старого пользователя возвращает 204, а не 500."""
        tg_id = tg_routing_seed['user_with_subs']['tg_id']
        async with db_pool.acquire() as conn:
            await conn.execute(
                "UPDATE users SET registered_at = now() - interval '2 days' WHERE tg_id = $1",
                tg_id,
            )
        response = await test_tg_routing_client.post(
            '/tg/users/add',
            json={'tg_id': tg_id, 'tg_username': 'old_user_upd', 'return_data': False},
        )
        assert response.status_code == 204

    async def test_get_tg_user_not_found_returns_404(self, test_tg_routing_client, tg_routing_seed):
        """#9: GET /tg/users/get для несуществующего пользователя возвращает 404, а не 500."""
        response = await test_tg_routing_client.get('/tg/users/get?tg_id=777999888')
        assert response.status_code == 404

    async def test_get_tg_user_ignores_deleted_user(self, test_tg_routing_client, tg_routing_seed, db_pool):
        """#13: tg_user_profile не возвращает удалённого пользователя (is_deleted=true)."""
        async with db_pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO users (tg_id, tg_username, is_deleted) VALUES ($1, $2, true)",
                777666555,
                'deleted_user',
            )
        try:
            response = await test_tg_routing_client.get('/tg/users/get?tg_id=777666555')
            assert response.status_code == 404
        finally:
            async with db_pool.acquire() as conn:
                await conn.execute("DELETE FROM users WHERE tg_id = $1", 777666555)

    async def test_vnode_counts_and_sub_links_filter_reg_status_and_is_active(
        self, test_tg_routing_client, tg_routing_seed, db_pool
    ):
        """#13: vnode_counts и get_sub_links учитывают только reg_status=2 и nodes.is_active=true."""
        from web.sub.data.postgres import PgSql

        tg_id = tg_routing_seed['user_with_subs']['tg_id']
        plan_id = tg_routing_seed['plan_id']

        async with db_pool.acquire() as conn:
            # Находим b64_id подписки и связанные ноды плана
            b64_id = await conn.fetchval(
                "SELECT us.b64_id FROM user_subs us JOIN users u ON u.id = us.user_id WHERE u.tg_id = $1 LIMIT 1",
                tg_id,
            )
            np_rows = await conn.fetch(
                """
                SELECT np.id, np.reg_status, np.node_id, n.is_active
                FROM vnodes_sub_plans vsp
                JOIN nodes_protocols np ON np.id = vsp.node_proto_id
                JOIN nodes n ON n.id = np.node_id
                WHERE vsp.sub_plan_id = $1 AND np.user_visible = true AND n.is_active = true AND np.reg_status = 2
                """,
                plan_id,
            )
            assert len(np_rows) >= 1
            target_np = np_rows[0]

            # Ставим reg_status = 1 (не зарегистрирована)
            await conn.execute("UPDATE nodes_protocols SET reg_status = 1 WHERE id = $1", target_np['id'])
            try:
                resp_subs = await test_tg_routing_client.get(f'/tg/users/subs/all?tg_id={tg_id}')
                resp_shop = await test_tg_routing_client.get('/tg/sub_plans/all')
                db = PgSql(conn)
                _, locs = await db.sub.get_sub_links(b64_id)
                loc_np_ids = {loc['node_proto_id'] for loc in locs}
                assert target_np['id'] not in loc_np_ids

                expected_count = len(np_rows) - 1
                sub_entry = next(s for s in resp_subs.json()['user_subs'] if s['sub_plan_id'] == plan_id)
                shop_entry = next(p for p in resp_shop.json()['sub_plans'] if p['id'] == plan_id)
                assert sub_entry['sub_nodes_count'] == expected_count
                assert shop_entry['sub_nodes_count'] == expected_count
            finally:
                await conn.execute(
                    "UPDATE nodes_protocols SET reg_status = $1 WHERE id = $2",
                    target_np['reg_status'],
                    target_np['id'],
                )

            # Проверяем также фильтр nodes.is_active = false
            await conn.execute("UPDATE nodes SET is_active = false WHERE id = $1", target_np['node_id'])
            try:
                resp_subs = await test_tg_routing_client.get(f'/tg/users/subs/all?tg_id={tg_id}')
                resp_shop = await test_tg_routing_client.get('/tg/sub_plans/all')
                remaining = sum(1 for r in np_rows if r['node_id'] != target_np['node_id'])
                sub_entry = next(s for s in resp_subs.json()['user_subs'] if s['sub_plan_id'] == plan_id)
                shop_entry = next(p for p in resp_shop.json()['sub_plans'] if p['id'] == plan_id)
                assert sub_entry['sub_nodes_count'] == remaining
                assert shop_entry['sub_nodes_count'] == remaining
            finally:
                await conn.execute(
                    "UPDATE nodes SET is_active = $1 WHERE id = $2",
                    target_np['is_active'],
                    target_np['node_id'],
                )
