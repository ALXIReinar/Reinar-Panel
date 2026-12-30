"""
Интеграционные тесты для GET /private/users/all и GET /private/users/{user_id}
Тестируют получение списка пользователей с пагинацией и получение одного пользователя

КРИТИЧНЫЕ ПРОВЕРКИ:
1. Пагинация работает корректно (курсор last_id)
2. Сортировка asc/desc
3. Формат ответа: пользователь + массив subscriptions
4. Все поля корректны и агрегированы через JSON
"""

import pytest


@pytest.fixture
async def users_for_get(db_pool, sub_plan_seed):
    """
    Создаём тестовых пользователей с подписками для GET endpoints:
    - 5 пользователей
    - У некоторых будет несколько подписок (проверка агрегации)
    """
    async with db_pool.acquire() as conn:
        plan_id_1 = sub_plan_seed["plan_id_1"]
        plan_id_2 = sub_plan_seed["plan_id_2"]

        user_ids = []

        # Создаём 5 пользователей
        for i in range(5):
            user_id = await conn.fetchval(
                """
                INSERT INTO users (tg_id, tg_username)
                VALUES ($1, $2)
                RETURNING id
                """,
                5000000 + i,
                f"get_user_{i}",
            )
            user_ids.append(user_id)

            # Создаём pay_order для пользователя
            order_id = await conn.fetchval(
                """
                INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost)
                VALUES (1, 1, $1, 2, NOW(), false, false, 0)
                RETURNING id
                """,
                user_id,
            )

            # Создаём активную подписку
            await conn.execute(
                """
                INSERT INTO user_subs (
                    user_id, order_id, sub_plan_id, is_active, is_limited, 
                    expire_date, uuid, b64_id, infinite_traffic, infinite_expire
                )
                VALUES ($1, $2, $3, true, false, NOW() + INTERVAL '30 days', $4, $5, false, false)
                """,  # noqa: W291
                user_id,
                order_id,
                plan_id_1,
                f"uuid-get-{i:04d}-1111-2222-33333333",
                f"b64_get_user_{i}_token",
            )

        # Пользователь 0: добавляем вторую подписку (inactive)
        order_id_inactive = await conn.fetchval(
            """
            INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost)
            VALUES (1, 1, $1, 3, NOW(), false, false, 0)
            RETURNING id
            """,
            user_ids[0],
        )
        await conn.execute(
            """
            INSERT INTO user_subs (
                user_id, order_id, sub_plan_id, is_active, is_limited,
                expire_date, uuid, b64_id, infinite_traffic, infinite_expire
            )
            VALUES ($1, $2, $3, false, false, NOW() + INTERVAL '60 days', $4, $5, false, false)
            """,
            user_ids[0],
            order_id_inactive,
            plan_id_2,
            "uuid-get-0000-2222-3333-44444444",
            "b64_get_user_0_inactive",
        )

        # Пользователь 1: добавляем вторую активную подписку (newer)
        order_id_new = await conn.fetchval(
            """
            INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost)
            VALUES (1, 1, $1, 2, NOW(), false, false, 0)
            RETURNING id
            """,
            user_ids[1],
        )
        await conn.execute(
            """
            INSERT INTO user_subs (
                user_id, order_id, sub_plan_id, is_active, is_limited,
                expire_date, uuid, b64_id, infinite_traffic, infinite_expire
            )
            VALUES ($1, $2, $3, true, false, NOW() + INTERVAL '90 days', $4, $5, false, false)
            """,
            user_ids[1],
            order_id_new,
            plan_id_2,
            "uuid-get-0001-2222-3333-55555555",
            "b64_get_user_1_new",
        )

        return {
            "user_ids": user_ids,
            "plan_id_1": plan_id_1,
            "plan_id_2": plan_id_2,
        }


@pytest.mark.asyncio
async def test_filtered_users(client, users_for_get):
    url = "/api/v1/private/users/all"
    ids = users_for_get["user_ids"]
    plan = users_for_get["plan_id_2"]
    data = (await client.get(url, params={"search": "GET_USER", "limit": 1, "last_id": ids[3]})).json()
    assert data.get("total") == 5
    assert [u["user_id"] for u in data["users"]] == [ids[2]]
    for filters, expected in [
        ({"search": "5000001"}, [ids[1]]),
        ({"sub_plan_id": plan, "is_active": True}, [ids[1]]),
        ({"is_active": False, "is_limited": False}, [ids[0]]),
        ({"online_status": 3}, []),
        ({"is_limited": True}, []),
    ]:
        data = (await client.get(url, params=filters)).json()
        assert [u["user_id"] for u in data["users"]] == expected
        assert data["total"] == len(expected)
    data = (await client.get(url, params={"last_id": ids[0]})).json()
    assert data["users"] == [] and data["total"] == 5


@pytest.mark.asyncio
async def test_user_patch_fields(client, users_for_get, db_pool):
    uid = users_for_get["user_ids"][0]
    url = f"/api/v1/private/users/meta/{uid}"
    assert (await client.put(url, json={"online_status": 3, "tg_username": "patched_user"})).status_code == 200
    assert await db_pool.fetchval("SELECT online_status FROM users WHERE id=$1", uid) == 3
    assert (await client.put(url, json={})).status_code == 400


@pytest.mark.asyncio
async def test_short_subscription_token(client, users_for_get, mock_arq):
    uid = users_for_get["user_ids"][0]
    sub = {
        "uuid": "short-test",
        "b64_id": "123456789012345",
        "sub_plan_id": users_for_get["plan_id_1"],
        "infinite_traffic": True,
        "infinite_expire": True,
    }
    response = await client.put(f"/api/v1/private/users/subs/{uid}", json={"user_subs_to_add": [sub]})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_subscription_action(client, users_for_get, db_pool, mock_arq):
    uid = users_for_get["user_ids"][1]
    ids = await db_pool.fetch("SELECT id FROM user_subs WHERE user_id=$1 ORDER BY id", uid)
    for action, active in [("deactivate", False), ("activate", True)]:
        result = await client.put(
            "/api/v1/private/users/subs/bulk/action", json={"action": action, "user_sub_ids": [ids[0]["id"]]}
        )
        assert result.status_code == 200
        assert result.json()["affected_count"] == 1
        assert await db_pool.fetchval(
            "SELECT array_agg(is_active ORDER BY id) FROM user_subs WHERE user_id=$1", uid
        ) == [active, True]


@pytest.mark.asyncio
@pytest.mark.parametrize('limit', ['day', 'total'])
async def test_metered_users_summary(client, users_for_get, virtual_node_seed, db_pool, limit):
    from web.arq_worker.data.sql_queries.metrics_collect_sql import MetricsQueries

    other, owner = users_for_get['user_ids'][:2]
    async with db_pool.acquire() as conn:
        inactive = await conn.fetchval('SELECT id FROM user_subs WHERE user_id=$1 AND NOT is_active', other)
        ids = await conn.fetch('SELECT id FROM user_subs WHERE user_id=$1 ORDER BY id', owner)
        metered, untouched = (row['id'] for row in ids)
        await conn.execute(
            'UPDATE user_subs SET traffic_limit_day=$2, used_mb_limit=$3 WHERE id=$1',
            metered,
            7 if limit == 'day' else 100,
            7 if limit == 'total' else 100,
        )
        await conn.execute(
            'INSERT INTO vnodes_sub_plans (node_proto_id,sub_plan_id) VALUES ($1,$2) ON CONFLICT DO NOTHING',
            virtual_node_seed['vnode_id_1'],
            users_for_get['plan_id_1'],
        )
        events = await MetricsQueries(conn).accept_batch(
            virtual_node_seed['vnode_id_1'],
            None,
            'a' * 32,
            [dict(user_sub_id=inactive, total_mb_used=11), dict(user_sub_id=metered, total_mb_used=7)],
        )
        assert len(events) == 1
        assert await conn.fetchval('SELECT used_mb FROM user_subs WHERE id=$1', untouched) == 0
    summary = (await client.get('/api/v1/private/dashboard/summary')).json()
    assert summary['users'] == {'total': 5, 'online': 1, 'active_subs': 6, 'limited_subs': 1}
    assert summary['traffic'] == {'total_used_mb': 7, 'day_used_mb': 7}
    online = (await client.get('/api/v1/private/users/all?online_status=3')).json()
    assert [row['user_id'] for row in online['users']] == [owner]


@pytest.mark.asyncio
async def test_dashboard(client, users_for_get, virtual_node_seed, db_pool):
    await db_pool.execute("UPDATE pay_orders SET cost=150")
    await db_pool.execute("UPDATE user_subs SET used_mb=7, traffic_used_day_mb=2")
    await db_pool.execute("UPDATE users SET online_status=3 WHERE id=$1", users_for_get["user_ids"][0])
    await db_pool.execute(
        """INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
                             SELECT uuid, id, 1, $1 FROM user_subs LIMIT 1""",
        virtual_node_seed["vnode_id_1"],
    )
    response = await client.get("/api/v1/private/dashboard/summary")
    assert response.status_code == 200
    data = response.json()
    assert data["nodes"] == {"total": 3, "active": 2}
    assert data["vnodes"] == {"total": 3, "registered": 1, "pending": 1, "failed": 1}
    assert data["users"] == {"total": 5, "online": 1, "active_subs": 6, "limited_subs": 0}
    assert data["traffic"] == {"total_used_mb": 49, "day_used_mb": 14}
    assert data["orders"] == {"paid_24h": 6, "revenue_24h_kopecks": 900}
    assert data["outbox"]["pending_count"] == 1 and data["outbox"]["oldest_pending_at"]
    orders = (await client.get("/api/v1/private/orders/all?limit=2")).json()["orders"]
    assert len(orders) == 2 and orders[0]["id"] > orders[1]["id"]
    events = (await client.get("/api/v1/private/outbox/all")).json()["events"]
    assert len(events) == 1 and "user_uuid" not in events[0]


@pytest.mark.asyncio
async def test_subscription_reset_limits(client, users_for_get, virtual_node_seed, db_pool, mock_arq):
    """Сброс дневного счётчика снимает только дневную блокировку выбранных подписок."""
    uid = users_for_get["user_ids"][1]
    await db_pool.execute(
        """INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id)
           SELECT $1, id FROM sub_plans""",
        virtual_node_seed["vnode_id_1"],
    )
    await db_pool.execute(
        """UPDATE user_subs SET traffic_used_day_mb=50, traffic_limit_day=50, is_limited=true,
           used_mb=100, used_mb_limit=CASE WHEN sub_plan_id=$1 THEN 100 ELSE NULL END""",
        users_for_get["plan_id_2"],
    )
    ids = await db_pool.fetchval("SELECT array_agg(id ORDER BY id) FROM user_subs WHERE user_id=$1", uid)
    result = await client.put(
        "/api/v1/private/users/subs/bulk/action", json={"user_sub_ids": ids, "action": "reset_traffic"}
    )
    assert result.status_code == 200
    assert result.json()["affected_count"] == 2
    assert result.json()["events_count"] == 1
    assert await db_pool.fetchval("SELECT array_agg(user_sub_id) FROM sub_nodes_outbox") == [ids[0]]
    rows = await db_pool.fetch(
        "SELECT traffic_used_day_mb, is_limited FROM user_subs WHERE user_id=$1 ORDER BY id", uid
    )
    assert [tuple(row) for row in rows] == [(0, False), (0, True)]
    assert await db_pool.fetchval("SELECT count(*) FROM user_subs WHERE traffic_used_day_mb=50") == 5


@pytest.mark.asyncio
async def test_dashboard_empty_and_old_orders(client, db_pool):
    response = await client.get("/api/v1/private/dashboard/summary")
    assert response.status_code == 200
    data = response.json()
    assert data["outbox"] == {"pending_count": 0, "oldest_pending_at": None}
    assert data["traffic"] == {"total_used_mb": 0, "day_used_mb": 0}
    uid = await db_pool.fetchval("INSERT INTO users (tg_username) VALUES ('old_orders') RETURNING id")
    await db_pool.execute(
        """INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, cost, timestamp, infinite_traffic, infinite_expire)
                          VALUES (1, 1, $1, 2, 150, now() - interval '25 hours', false, false),
                                 (1, 1, $1, 1, 300, now(), false, false)""",
        uid,
    )
    assert (await client.get("/api/v1/private/dashboard/summary")).json()["orders"] == {
        "paid_24h": 0,
        "revenue_24h_kopecks": 0,
    }
    newest = (await client.get("/api/v1/private/orders/all?limit=1")).json()["orders"][0]
    older = (await client.get("/api/v1/private/orders/all", params={"last_id": newest["id"]})).json()["orders"]
    assert [row["cost"] for row in older] == [150]


class TestGetUsers:
    """Тесты GET /private/users/all (список пользователей с пагинацией)"""

    @pytest.mark.asyncio
    async def test_get_users_default(self, client, users_for_get):
        """Получить список пользователей с параметрами по умолчанию"""
        response = await client.get("/api/v1/private/users/all")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "users" in data

        users = data["users"]
        assert len(users) == 5  # Все 5 пользователей

        # Проверяем формат записи
        first_user = users[0]
        assert "user_id" in first_user
        assert "tg_username" in first_user
        assert "online_status" in first_user
        assert "last_activity" in first_user
        assert "registered_at" in first_user
        assert "subscriptions" in first_user
        assert isinstance(first_user["subscriptions"], list)

    @pytest.mark.asyncio
    async def test_get_users_subscriptions_aggregated(self, client, users_for_get):
        """Проверка что subscriptions агрегированы в JSON массив"""
        response = await client.get("/api/v1/private/users/all")

        assert response.status_code == 200
        data = response.json()
        users = data["users"]

        # Находим пользователя 0 (у него 2 подписки)
        user_0 = next(u for u in users if u["user_id"] == users_for_get["user_ids"][0])
        assert len(user_0["subscriptions"]) == 2

        # Проверяем структуру подписки
        first_sub = user_0["subscriptions"][0]
        assert "sub_id" in first_sub
        assert "sub_plan_title" in first_sub
        assert "is_active" in first_sub
        assert "is_limited" in first_sub
        assert "expire_date" in first_sub
        assert "traffic_used_total" in first_sub
        assert "traffic_used_today" in first_sub
        assert "infinite_traffic" in first_sub
        assert "infinite_expire" in first_sub

        # Пользователь 1 (2 подписки)
        user_1 = next(u for u in users if u["user_id"] == users_for_get["user_ids"][1])
        assert len(user_1["subscriptions"]) == 2

        # Остальные пользователи (по 1 подписке)
        for i in range(2, 5):
            user = next(u for u in users if u["user_id"] == users_for_get["user_ids"][i])
            assert len(user["subscriptions"]) == 1

    @pytest.mark.asyncio
    async def test_get_users_pagination_desc(self, client, users_for_get):
        """Пагинация работает корректно (desc сортировка)"""
        # Первая страница: limit=2, sort=desc
        response1 = await client.get("/api/v1/private/users/all?limit=2&sort_by=desc")

        assert response1.status_code == 200
        data1 = response1.json()
        users1 = data1["users"]
        assert len(users1) == 2

        # Проверяем что сортировка desc (больший user_id первым)
        assert users1[0]["user_id"] > users1[1]["user_id"]

        # Вторая страница: используем last_id из первой страницы
        last_id = users1[-1]["user_id"]
        response2 = await client.get(f"/api/v1/private/users/all?limit=2&sort_by=desc&last_id={last_id}")

        assert response2.status_code == 200
        data2 = response2.json()
        users2 = data2["users"]
        assert len(users2) == 2

        # Проверяем что нет дубликатов
        user_ids_page1 = {u["user_id"] for u in users1}
        user_ids_page2 = {u["user_id"] for u in users2}
        assert len(user_ids_page1 & user_ids_page2) == 0

        # Проверяем что user_id на второй странице меньше
        assert all(u["user_id"] < last_id for u in users2)

    @pytest.mark.asyncio
    async def test_get_users_pagination_asc(self, client, users_for_get):
        """Пагинация работает корректно (asc сортировка)"""
        # Первая страница: limit=2, sort=asc
        response1 = await client.get("/api/v1/private/users/all?limit=2&sort_by=asc")

        assert response1.status_code == 200
        data1 = response1.json()
        users1 = data1["users"]
        assert len(users1) == 2

        # Проверяем что сортировка asc (меньший user_id первым)
        assert users1[0]["user_id"] < users1[1]["user_id"]

        # Вторая страница
        last_id = users1[-1]["user_id"]
        response2 = await client.get(f"/api/v1/private/users/all?limit=2&sort_by=asc&last_id={last_id}")

        assert response2.status_code == 200
        data2 = response2.json()
        users2 = data2["users"]
        assert len(users2) == 2

        # Проверяем что user_id на второй странице больше
        assert all(u["user_id"] > last_id for u in users2)

    @pytest.mark.asyncio
    async def test_get_users_limit(self, client, users_for_get):
        """Лимит работает корректно"""
        response = await client.get("/api/v1/private/users/all?limit=3")

        assert response.status_code == 200
        data = response.json()
        users = data["users"]
        assert len(users) == 3

    @pytest.mark.asyncio
    async def test_get_users_empty_list(self, client, db_pool):
        """Пустой список если нет пользователей"""
        # Очищаем пользователей
        async with db_pool.acquire() as conn:
            await conn.execute("TRUNCATE TABLE users RESTART IDENTITY CASCADE")

        response = await client.get("/api/v1/private/users/all")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["users"] == []


class TestGetUserById:
    """Тесты GET /private/users/{user_id} (получить одного пользователя)"""

    @pytest.mark.asyncio
    async def test_get_user_by_id_success(self, client, users_for_get):
        """Успешное получение пользователя по user_id"""
        user_id = users_for_get["user_ids"][0]

        response = await client.get(f"/api/v1/private/users/{user_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "user" in data
        assert "subscriptions" in data

        user = data["user"]
        assert user["user_id"] == user_id
        assert user["tg_username"] == "get_user_0"

        # Проверяем полноту данных пользователя
        assert "tg_id" in user
        assert "online_status" in user
        assert "last_activity" in user
        assert "registered_at" in user

        # Проверяем массив подписок
        subscriptions = data["subscriptions"]
        assert isinstance(subscriptions, list)
        assert len(subscriptions) == 2  # У пользователя 0 две подписки

        # Проверяем структуру подписки
        first_sub = subscriptions[0]
        assert "user_sub_id" in first_sub
        assert "order_id" in first_sub
        assert "b64_id" in first_sub
        assert "uuid" in first_sub
        assert "traffic_used_day_mb" in first_sub
        assert "traffic_limit_day" in first_sub
        assert "infinite_traffic" in first_sub
        assert "expire_date" in first_sub
        assert "infinite_expire" in first_sub
        assert "is_active" in first_sub
        assert "is_limited" in first_sub
        assert "sub_bought_at" in first_sub
        assert "sub_plan_id" in first_sub
        assert "sub_plan_title" in first_sub
        assert "sub_plan_active" in first_sub

    @pytest.mark.asyncio
    async def test_get_user_by_id_not_found(self, client):
        """404 для несуществующего user_id"""
        response = await client.get("/api/v1/private/users/99999")

        assert response.status_code == 404
        data = response.json()
        assert "success" in data["detail"]
        assert data["detail"]["success"] is False
        assert "message" in data["detail"]

    @pytest.mark.asyncio
    async def test_get_user_by_id_all_fields(self, client, users_for_get):
        """Проверка корректности всех полей"""
        user_id = users_for_get["user_ids"][2]

        response = await client.get(f"/api/v1/private/users/{user_id}")

        assert response.status_code == 200
        data = response.json()
        user = data["user"]
        subscriptions = data["subscriptions"]

        # Проверяем типы данных пользователя
        assert isinstance(user["user_id"], int)
        assert isinstance(user["tg_username"], str)
        assert isinstance(user["tg_id"], int)

        # Проверяем значения
        assert user["user_id"] == user_id
        assert user["tg_username"] == "get_user_2"
        assert user["tg_id"] == 5000002

        # Проверяем подписки
        assert len(subscriptions) == 1
        sub = subscriptions[0]
        assert isinstance(sub["user_sub_id"], int)
        assert isinstance(sub["sub_plan_id"], int)
        assert isinstance(sub["is_active"], bool)
        assert isinstance(sub["is_limited"], bool)
        assert sub["is_active"] is True
        assert sub["is_limited"] is False
