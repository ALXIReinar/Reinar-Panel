"""
Интеграционные тесты для PUT /private/users/meta/{user_id} и PUT /private/users/subs/{user_id}
Тестируют обновление метаданных пользователей и управление подписками
"""

import pytest


@pytest.fixture
async def user_with_subs(db_pool, sub_plan_seed, virtual_node_seed):
    """
    Создаём пользователя с одной активной подпиской для тестирования обновлений.
    Также привязываем виртуальную ноду к плану подписки для работы outbox.
    """
    async with db_pool.acquire() as conn:
        # Привязываем виртуальную ноду к планам подписки (нужно для edit_user_subs)
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id) VALUES ($1, $2)",
            virtual_node_seed["vnode_id_1"],
            sub_plan_seed["plan_id_1"],
        )
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id) VALUES ($1, $2)",
            virtual_node_seed["vnode_id_1"],
            sub_plan_seed["plan_id_2"],
        )

        # Создаём тестового пользователя
        user_id = await conn.fetchval(
            """
            INSERT INTO users (tg_id, tg_username)
            VALUES ($1, $2)
            RETURNING id
            """,
            123456789,
            "test_user_update",
        )

        # Создаём pay_order
        order_id = await conn.fetchval(
            """
            INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost)
            VALUES (1, 1, $1, 2, NOW(), false, false, 500)
            RETURNING id
            """,
            user_id,
        )

        # Создаём активную подписку
        user_sub_id = await conn.fetchval(
            """
            INSERT INTO user_subs (
                user_id, order_id, sub_plan_id, is_active, is_limited,
                expire_date, uuid, b64_id, infinite_traffic, infinite_expire
            )
            VALUES ($1, $2, $3, true, false, NOW() + INTERVAL '30 days', $4, $5, false, false)
            RETURNING id
            """,
            user_id,
            order_id,
            sub_plan_seed["plan_id_1"],
            "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "b64_test_user_update",
        )

        return {
            "user_id": user_id,
            "user_sub_id": user_sub_id,
            "order_id": order_id,
            "plan_id": sub_plan_seed["plan_id_1"],
            "plan_id_2": sub_plan_seed["plan_id_2"],
            "vnode_id": virtual_node_seed["vnode_id_1"],
        }


class TestUpdateUserMeta:
    """Тесты для PUT /private/users/meta/{user_id}"""

    @pytest.mark.asyncio
    async def test_update_user_meta_success(self, client, user_with_subs, mock_arq, db_pool):
        """Успешное обновление метаданных пользователя"""
        user_id = user_with_subs["user_id"]

        response = await client.put(
            f"/api/v1/private/users/meta/{user_id}",
            json={"tg_username": "updated_username", "tg_id": 987654321, "registered_at": "2026-01-01T00:00:00Z"},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Пользователь обновлён"

        # Проверяем что данные обновились в БД
        async with db_pool.acquire() as conn:
            user = await conn.fetchrow("SELECT tg_username, tg_id, registered_at FROM users WHERE id = $1", user_id)
            assert user["tg_username"] == "updated_username"
            assert user["tg_id"] == 987654321

    @pytest.mark.asyncio
    async def test_update_user_meta_partial(self, client, user_with_subs, mock_arq, db_pool):
        """Частичное обновление метаданных (только tg_username)"""
        user_id = user_with_subs["user_id"]

        response = await client.put(f"/api/v1/private/users/meta/{user_id}", json={"tg_username": "partial_update"})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что только username изменился
        async with db_pool.acquire() as conn:
            user = await conn.fetchrow("SELECT tg_username, tg_id FROM users WHERE id = $1", user_id)
            assert user["tg_username"] == "partial_update"
            assert user["tg_id"] == 123456789  # Не изменился

    @pytest.mark.asyncio
    async def test_update_user_meta_duplicate_tg_username(self, client, user_with_subs, mock_arq, db_pool):
        """UniqueViolation при попытке установить дублирующий tg_username (409)"""
        user_id = user_with_subs["user_id"]

        # Создаём другого пользователя с username "existing_user"
        async with db_pool.acquire() as conn:
            await conn.execute("INSERT INTO users (tg_id, tg_username) VALUES ($1, $2)", 999999999, "existing_user")

        # Пытаемся обновить на существующий username
        response = await client.put(f"/api/v1/private/users/meta/{user_id}", json={"tg_username": "existing_user"})

        assert response.status_code == 409
        data = response.json()
        detail = data.get("detail", data)
        assert detail["success"] is False
        assert "уникальности" in detail["message"]

    @pytest.mark.asyncio
    async def test_update_user_meta_not_found(self, client, db_seed, mock_arq):
        """UPDATE несуществующего пользователя возвращает 404"""
        response = await client.put("/api/v1/private/users/meta/99999", json={"tg_username": "nonexistent_user"})

        assert response.status_code == 404
        data = response.json()
        detail = data.get("detail", data)
        assert detail["success"] is False
        assert "не существует" in detail["message"]


class TestUpdateUserSubs:
    """Тесты для PUT /private/users/subs/{user_id}"""

    @pytest.mark.asyncio
    async def test_update_user_subs_add_subscription(self, client, user_with_subs, mock_arq, db_pool):
        """Добавление новой подписки пользователю"""
        user_id = user_with_subs["user_id"]
        plan_id_2 = user_with_subs["plan_id_2"]

        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_add": [
                    {
                        "b64_id": "new_b64_subscription_token_12345",
                        "uuid": "cccccccc-dddd-eeee-ffff-000000000001",
                        "sub_plan_id": plan_id_2,
                        "expire_date": "2026-12-31T23:59:59Z",
                        "is_active": True,
                        "is_limited": False,
                        "infinite_traffic": False,
                        "infinite_expire": False,
                    }
                ],
                "user_subs_to_update": [],
                "user_subs_to_delete": [],
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert len(data["added_subs_ids"]) == 1
        assert data["added_subs_ids"][0]["sub_plan_id"] == plan_id_2
        assert len(data["add_jobs"]) == 1  # ARQ job создана

        # Проверяем что подписка создалась в БД
        async with db_pool.acquire() as conn:
            subs_count = await conn.fetchval("SELECT COUNT(*) FROM user_subs WHERE user_id = $1", user_id)
            assert subs_count == 2  # Было 1, стало 2

        card = await client.get(f"/api/v1/private/users/{user_id}")
        assert card.status_code == 200
        subs = {s["user_sub_id"]: s for s in card.json()["subscriptions"]}
        assert len(subs) == 2
        manual = subs[data["added_subs_ids"][0]["user_sub_id"]]
        assert manual["order_id"] is None
        assert manual["sub_bought_at"] is None
        paid = subs[user_with_subs["user_sub_id"]]
        assert paid["order_id"] == user_with_subs["order_id"]
        assert paid["sub_bought_at"] is not None

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "changes, expected",
        [
            ({}, 500),
            ({"traffic_limit_mb": 0}, 500),
            ({"traffic_limit_mb": 700}, 700),
            ({"traffic_limit_mb": None}, None),
        ],
    )
    async def test_update_total_limit(self, client, user_with_subs, db_pool, changes, expected):
        user_id = user_with_subs["user_id"]
        sub_id = user_with_subs["user_sub_id"]
        await db_pool.execute("UPDATE user_subs SET used_mb_limit = 500 WHERE id = $1", sub_id)
        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={"user_subs_to_update": [{"user_sub_id": sub_id, "infinite_expire": True, **changes}]},
        )
        assert response.status_code == 200
        assert await db_pool.fetchval("SELECT used_mb_limit FROM user_subs WHERE id = $1", sub_id) == expected
        card = await client.get(f"/api/v1/private/users/{user_id}")
        assert card.json()["subscriptions"][0]["traffic_limit_mb"] == expected

    @pytest.mark.asyncio
    async def test_add_subscription_without_flags_uses_defaults(self, client, user_with_subs, mock_arq, db_pool):
        """
        Подписка без is_active/is_limited создаётся активной и не ограниченной.

        Раньше в БД уходил NULL: bulk deactivate/activate/delete фильтруют is_limited = false,
        поэтому такая подписка выключалась в базе, а пользователь оставался в ядрах
        """
        user_id = user_with_subs["user_id"]

        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_add": [
                    {
                        "b64_id": "b64_token_without_flags_1",
                        "uuid": "cccccccc-dddd-eeee-ffff-000000000002",
                        "sub_plan_id": user_with_subs["plan_id_2"],
                        "infinite_traffic": True,
                        "infinite_expire": True,
                    }
                ]
            },
        )

        assert response.status_code == 200
        async with db_pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT is_active, is_limited, used_mb, traffic_used_day_mb FROM user_subs WHERE b64_id = $1",
                "b64_token_without_flags_1",
            )
        assert row["is_active"] is True
        assert row["is_limited"] is False
        # Израсходованный трафик — 0, а не NULL: коллектор метрик прибавляет прирост (used_mb + N),
        # а NULL + N = NULL — трафик не копился бы, и лимит никогда бы не сработал
        assert row["used_mb"] == 0
        assert row["traffic_used_day_mb"] == 0

    @pytest.mark.asyncio
    @pytest.mark.parametrize("flag", ["is_active", "is_limited", "traffic_used_mb", "traffic_used_day_mb"])
    async def test_add_subscription_null_flag_rejected(self, client, user_with_subs, mock_arq, db_pool, flag):
        """Явный null во флаге или счётчике трафика подписки — 422, а не NULL в базе"""
        user_id = user_with_subs["user_id"]

        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_add": [
                    {
                        "b64_id": "b64_token_with_null_flag",
                        "uuid": "cccccccc-dddd-eeee-ffff-000000000003",
                        "sub_plan_id": user_with_subs["plan_id_2"],
                        "infinite_traffic": True,
                        "infinite_expire": True,
                        flag: None,
                    }
                ]
            },
        )

        assert response.status_code == 422
        async with db_pool.acquire() as conn:
            assert await conn.fetchval("SELECT COUNT(*) FROM user_subs WHERE b64_id = 'b64_token_with_null_flag'") == 0

    @pytest.mark.asyncio
    async def test_update_user_subs_delete_subscription(self, client, user_with_subs, mock_arq, db_pool):
        """Удаление подписки сохраняет актуальный delete для скрытой зарегистрированной ноды."""
        user_id = user_with_subs["user_id"]
        user_sub_id = user_with_subs["user_sub_id"]
        node_proto_id = user_with_subs["vnode_id"]
        async with db_pool.acquire() as conn:
            await conn.execute("UPDATE nodes_protocols SET user_visible = false WHERE id = $1", node_proto_id)

        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={"user_subs_to_add": [], "user_subs_to_update": [], "user_subs_to_delete": [user_sub_id]},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["del_jobs"]

        # Проверяем что подписка полностью удалена
        async with db_pool.acquire() as conn:
            sub_exists = await conn.fetchval("SELECT COUNT(*) FROM user_subs WHERE id = $1", user_sub_id)
            assert sub_exists == 0
            event = await conn.fetchrow(
                """
                SELECT o.operation, o.node_proto_id, r.revision
                FROM sub_nodes_outbox o
                JOIN sub_node_operation_revisions r
                  ON (r.node_proto_id, r.user_sub_id, r.event_id) = (o.node_proto_id, o.user_sub_id, o.id)
                WHERE o.user_sub_id = $1
                """,
                user_sub_id,
            )
        assert dict(event) == {"operation": 2, "node_proto_id": node_proto_id, "revision": 1}

    @pytest.mark.asyncio
    async def test_update_user_subs_update_subscription(self, client, user_with_subs, db_pool):
        """Обновление существующей подписки - только обязательное поле user_sub_id"""
        user_id = user_with_subs["user_id"]
        user_sub_id = user_with_subs["user_sub_id"]

        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_add": [],
                "user_subs_to_update": [
                    {
                        "user_sub_id": user_sub_id,
                        "expire_date": "2027-01-01T00:00:00Z",
                        "infinite_traffic": True,
                        "infinite_expire": False,
                        # is_active, is_limited не передаём - они не принимаются
                    }
                ],
                "user_subs_to_delete": [],
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert len(data["updated_subs_ids"]) == 1
        assert data["updated_subs_ids"][0] == user_sub_id

        # Проверяем что подписка обновилась
        async with db_pool.acquire() as conn:
            sub = await conn.fetchrow("SELECT infinite_traffic FROM user_subs WHERE id = $1", user_sub_id)
            assert sub["infinite_traffic"] is True

    @pytest.mark.asyncio
    async def test_update_user_subs_combined_operations(self, client, user_with_subs, mock_arq, db_pool):
        """Комбинированная операция: add + update + delete

        Тест проверяет что можно выполнить все три операции в одном запросе.
        Note: Из-за constraint UNIQUE (user_id, sub_plan_id) пользователь может иметь
        только одну подписку на каждый план. Поэтому удаляем fixture подписку перед добавлением.
        """
        user_id = user_with_subs["user_id"]
        user_sub_id = user_with_subs["user_sub_id"]
        plan_id_1 = user_with_subs["plan_id"]
        plan_id_2 = user_with_subs["plan_id_2"]

        # Создаём вторую подписку для update
        async with db_pool.acquire() as conn:
            order_id_2 = await conn.fetchval(
                "INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost) VALUES (1, 1, $1, 2, NOW(), false, false, 0) RETURNING id",
                user_id,
            )
            user_sub_id_2 = await conn.fetchval(
                """
                INSERT INTO user_subs (user_id, order_id, sub_plan_id, is_active, is_limited, expire_date, uuid, b64_id, infinite_traffic, infinite_expire)
                VALUES ($1, $2, $3, true, false, NOW() + INTERVAL '10 days', $4, $5, false, false)
                RETURNING id
                """,
                user_id,
                order_id_2,
                plan_id_2,
                "bbbbbbbb-cccc-dddd-eeee-ffffffffffff",
                "b64_second_sub",
            )

        # Выполняем комбинированную операцию:
        # - DELETE первой подписки (освобождает plan_id_1)
        # - UPDATE второй подписки
        # - ADD новой подписки на plan_id_1
        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_delete": [user_sub_id],  # Удаляем первую подписку
                "user_subs_to_add": [
                    {
                        "b64_id": "new_combined_token_999",
                        "uuid": "dddddddd-eeee-ffff-0000-111111111111",
                        "sub_plan_id": plan_id_1,  # Добавляем на освободившийся plan_id_1
                        "expire_date": "2026-12-31T23:59:59Z",
                        "infinite_traffic": False,
                        "infinite_expire": False,
                    }
                ],
                "user_subs_to_update": [
                    {
                        "user_sub_id": user_sub_id_2,  # Обновляем вторую подписку
                        "expire_date": "2027-06-01T00:00:00Z",
                        "infinite_traffic": False,
                        "infinite_expire": False,
                    }
                ],
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем все операции
        assert len(data["added_subs_ids"]) == 1
        assert len(data["updated_subs_ids"]) == 1
        # add_jobs и del_jobs могут быть пустыми если нет активных visible нод
        assert "add_jobs" in data
        assert "del_jobs" in data

        # Проверяем итоговое состояние в БД
        async with db_pool.acquire() as conn:
            active_subs = await conn.fetchval(
                "SELECT COUNT(*) FROM user_subs WHERE user_id = $1 AND is_active = true", user_id
            )
            # Должна быть хотя бы одна активная (первая) + новая
            assert active_subs >= 1

    @pytest.mark.asyncio
    async def test_add_archived_plan_rejected_and_existing_sub_works(self, client, user_with_subs, mock_arq, db_pool):
        """Архивный план нельзя назначить вручную; существующая подписка на нём продолжает обновляться."""
        user_id = user_with_subs["user_id"]
        user_sub_id = user_with_subs["user_sub_id"]
        plan_id_1 = user_with_subs["plan_id"]
        plan_id_2 = user_with_subs["plan_id_2"]

        # Архивируем оба плана: на plan_id_1 уже есть подписка, на plan_id_2 пытаемся добавить новую
        async with db_pool.acquire() as conn:
            await conn.execute(
                "UPDATE sub_plans SET is_deleted = true WHERE id = ANY($1::int[])", [plan_id_1, plan_id_2]
            )

        # Попытка добавить подписку на архивный план отклоняется
        response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_add": [
                    {
                        "b64_id": "archived_plan_token",
                        "uuid": "eeeeeeee-ffff-0000-1111-222222222222",
                        "sub_plan_id": plan_id_2,
                        "expire_date": "2026-12-31T23:59:59Z",
                        "infinite_traffic": False,
                        "infinite_expire": False,
                    }
                ]
            },
        )
        assert response.status_code in (404, 409)
        async with db_pool.acquire() as conn:
            assert (
                await conn.fetchval(
                    "SELECT COUNT(*) FROM user_subs WHERE user_id = $1 AND sub_plan_id = $2", user_id, plan_id_2
                )
                == 0
            )
            assert await conn.fetchval("SELECT COUNT(*) FROM sub_nodes_outbox") == 0

        # Существующая подписка на архивном plan_id_1 продолжает обновляться
        upd_response = await client.put(
            f"/api/v1/private/users/subs/{user_id}",
            json={
                "user_subs_to_update": [
                    {
                        "user_sub_id": user_sub_id,
                        "expire_date": "2027-01-01T00:00:00Z",
                    }
                ]
            },
        )
        assert upd_response.status_code == 200
        assert upd_response.json()["updated_subs_ids"] == [user_sub_id]
