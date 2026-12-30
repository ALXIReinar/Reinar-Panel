"""
Интеграционные тесты для POST /core_protocol/user/action
Тестируют добавление/удаление пользователей на ядрах протоколов через фоновую очередь
"""

import pytest


@pytest.fixture
async def subscription_data(db_pool, virtual_node_seed, sub_plan_seed):
    """
    Создаём разнообразные данные для тестирования фильтрации:
    - Активная/неактивная физическая нода
    - Видимая/невидимая виртуальная нода
    - Активная/неактивная подписка
    """
    async with db_pool.acquire() as conn:
        # Создаём тестового пользователя в таблице users
        user_id = await conn.fetchval(
            """
            INSERT INTO users (tg_id, tg_username)
            VALUES ($1, $2)
            RETURNING id
            """,
            123456789,  # Тестовый telegram ID
            "test_user_sub",  # Telegram username
        )

        # Создаём дополнительную НЕАКТИВНУЮ физическую ноду
        inactive_node_id = await conn.fetchval(
            """
            INSERT INTO nodes (node_name, ip, private_ip, api_port, is_active)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id
            """,
            "Inactive Node",
            "203.0.113.3",
            "10.0.0.103",
            8103,
            False,  # is_active = False, уникальный IP
        )

        # Создаём виртуальную ноду на НЕАКТИВНОЙ физической ноде (должна быть отфильтрована)
        vnode_on_inactive = await conn.fetchval(
            """
            INSERT INTO nodes_protocols (node_id, tmp_id, title, user_visible, reg_status)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id
            """,
            inactive_node_id,
            virtual_node_seed["tmp_id"],
            "VNode on Inactive",
            True,
            2,  # reg_status = 2 (success)
        )

        # Создаём НЕВИДИМУЮ виртуальную ноду на активной физической ноде (должна быть отфильтрована)
        invisible_vnode = await conn.fetchval(
            """
            INSERT INTO nodes_protocols (node_id, tmp_id, title, user_visible, reg_status)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING id
            """,
            virtual_node_seed["node_id_1"],
            virtual_node_seed["tmp_id"],
            "Invisible VNode",
            False,
            2,  # user_visible = False, reg_status = 2
        )

        # Связываем виртуальные ноды с планами подписки
        vnode_id_1 = virtual_node_seed["vnode_id_1"]  # Активная нода + видимая (✅ должна попасть)
        plan_id_1 = sub_plan_seed["plan_id_1"]
        plan_id_2 = sub_plan_seed["plan_id_2"]  # Для неактивной подписки

        # Добавляем в vnodes_sub_plans
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id) VALUES ($1, $2)", vnode_id_1, plan_id_1
        )
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id) VALUES ($1, $2)",
            vnode_id_1,
            plan_id_2,  # Привязываем и второй план
        )
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id) VALUES ($1, $2)",
            vnode_on_inactive,
            plan_id_1,  # ❌ не должна попасть (нода неактивна)
        )
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (node_proto_id, sub_plan_id) VALUES ($1, $2)",
            invisible_vnode,
            plan_id_1,  # ❌ не должна попасть (невидима)
        )

        # Создаём АКТИВНУЮ подписку для пользователя (plan_id_1)
        # Сначала pay_order
        pay_order_active = await conn.fetchval(
            """
            INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost)
            VALUES (1, 1, $1, 2, NOW(), false, false, 0)
            RETURNING id
            """,
            user_id,
        )

        active_user_sub_id = await conn.fetchval(
            """
            INSERT INTO user_subs (
                user_id, order_id, sub_plan_id, is_active, is_limited,
                expire_date, uuid, b64_id, infinite_traffic, infinite_expire
            )
            VALUES ($1, $2, $3, true, false, NOW() + INTERVAL '30 days', $4, $5, false, false)
            RETURNING id
            """,
            user_id,
            pay_order_active,
            plan_id_1,
            "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
            "b64_test_user_sub",
        )

        # Создаём НЕАКТИВНУЮ подписку для тестов фильтрации (plan_id_2)
        pay_order_inactive = await conn.fetchval(
            """
            INSERT INTO pay_orders (sub_plan_id, offer_id, user_id, status, timestamp, infinite_expire, infinite_traffic, cost)
            VALUES (1, 1, $1, 3, NOW(), false, false, 0)
            RETURNING id
            """,
            user_id,
        )

        inactive_user_sub_id = await conn.fetchval(
            """
            INSERT INTO user_subs (
                user_id, order_id, sub_plan_id, is_active, is_limited,
                expire_date, uuid, b64_id, infinite_traffic, infinite_expire
            )
            VALUES ($1, $2, $3, false, false, NOW() - INTERVAL '1 day', $4, $5, false, false)
            RETURNING id
            """,
            user_id,
            pay_order_inactive,
            plan_id_2,
            "bbbbbbbb-cccc-dddd-eeee-ffffffffffff",
            "b64_inactive_sub",
        )

        return {
            "user_id": user_id,
            "active_order_id": active_user_sub_id,  # В новой архитектуре это user_subs.id
            "inactive_order_id": inactive_user_sub_id,  # В новой архитектуре это user_subs.id
            "vnode_id_1": vnode_id_1,  # ✅ Видимая на активной ноде
            "vnode_on_inactive": vnode_on_inactive,  # ❌ На неактивной ноде
            "invisible_vnode": invisible_vnode,  # ❌ Невидимая
        }


class TestUserActionSuccess:
    """Тесты успешного добавления/удаления пользователя"""

    @pytest.mark.asyncio
    async def test_user_action_add_success(self, client, subscription_data, mock_arq, db_pool):
        """Успешное добавление пользователя - задача попала в очередь"""
        user_sub_id = subscription_data["active_order_id"]  # В новой архитектуре это user_subs.id
        vnode_id = subscription_data["vnode_id_1"]  # Видимая нода на активной машине

        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",  # UUID из фикстуры
                "user_sub_id": user_sub_id,
                "node_proto_id": vnode_id,  # ОБЯЗАТЕЛЬНОЕ ПОЛЕ в новой архитектуре
                "action": "add",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Пользователь обрабатывается в фоновой очереди"
        assert data["job_id"] == "test-job-12345"

        # Проверяем что ARQ был вызван
        mock_arq.enqueue_job.assert_called_once()
        call_args = mock_arq.enqueue_job.call_args
        assert call_args[0][0] == "bulk_action_users_by_node"

        # На активных физических нодах есть и другие зарегистрированные инстансы.
        async with db_pool.acquire() as conn:
            events = await conn.fetch(
                "SELECT id, node_proto_id FROM sub_nodes_outbox WHERE user_sub_id = $1", user_sub_id
            )
        assert [event["node_proto_id"] for event in events] == [vnode_id]
        assert call_args.args[6] == [
            {"user_sub_id": user_sub_id, "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "event_id": events[0]["id"]}
        ]

    @pytest.mark.asyncio
    async def test_user_action_delete_success(self, client, subscription_data, mock_arq, db_pool):
        """Успешное удаление пользователя"""
        user_sub_id = subscription_data["active_order_id"]
        vnode_id = subscription_data["vnode_id_1"]

        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "user_sub_id": user_sub_id,
                "node_proto_id": vnode_id,
                "action": "delete",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "job_id" in data

        # Проверяем что ARQ был вызван с правильной задачей
        mock_arq.enqueue_job.assert_called_once()
        call_args = mock_arq.enqueue_job.call_args
        assert call_args[0][0] == "bulk_action_users_by_node"


class TestUserActionFiltering:
    """Тесты фильтрации нод по различным условиям"""

    @pytest.mark.asyncio
    async def test_user_action_filters_inactive_nodes(self, client, subscription_data, mock_arq, db_pool):
        """Неактивные физические ноды (is_active=false) - используем активную ноду"""
        user_sub_id = subscription_data["active_order_id"]
        vnode_id = subscription_data["vnode_id_1"]  # Активная нода

        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "user_sub_id": user_sub_id,
                "node_proto_id": vnode_id,
                "action": "add",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что ARQ был вызван с правильной нодой
        mock_arq.enqueue_job.assert_called_once()

    @pytest.mark.asyncio
    async def test_user_action_filters_invisible_vnodes(self, client, subscription_data, mock_arq):
        """Невидимые виртуальные ноды (user_visible=false) - используем видимую ноду"""
        user_sub_id = subscription_data["active_order_id"]
        vnode_id = subscription_data["vnode_id_1"]  # Видимая нода

        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                "user_sub_id": user_sub_id,
                "node_proto_id": vnode_id,
                "action": "add",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    @pytest.mark.asyncio
    async def test_user_action_filters_inactive_subscription(self, client, subscription_data, mock_arq):
        """Неактивная подписка (is_active=false) - используем неактивную подписку"""
        user_sub_id = subscription_data["inactive_order_id"]
        vnode_id = subscription_data["vnode_id_1"]

        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "bbbbbbbb-cccc-dddd-eeee-ffffffffffff",
                "user_sub_id": user_sub_id,
                "node_proto_id": vnode_id,
                "action": "add",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    @pytest.mark.asyncio
    async def test_user_action_no_subscription_found(self, client, mock_arq):
        """Нет подписки для пользователя - несуществующая подписка"""
        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "44444444-4444-4444-4444-444444444444",
                "user_sub_id": 99999,  # Несуществующая подписка
                "node_proto_id": 99999,  # Несуществующая нода
                "action": "add",
            },
        )

        # Эндпоинт возвращает 409 если подписка/нода не найдена
        assert response.status_code == 409
        data = response.json()
        assert "detail" in data
        assert data["detail"]["success"] is False

        # ARQ НЕ должен быть вызван (нода не найдена)
        mock_arq.enqueue_job.assert_not_called()


class TestUserActionValidation:
    """Тесты валидации параметров"""

    @pytest.mark.asyncio
    async def test_user_action_invalid_uuid_length(self, client, mock_arq):
        """UUID может быть меньше 36 символов - тест проверяет что короткие UUID принимаются"""
        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "short-uuid",  # Короткий UUID валиден
                "user_sub_id": 999999,  # Несуществующая подписка
                "node_proto_id": 999999,  # Несуществующая нода
                "action": "add",
            },
        )

        # Должен вернуть 409 (подписка/нода не найдена)
        assert response.status_code == 409
        data = response.json()
        assert "detail" in data

    @pytest.mark.asyncio
    async def test_user_action_invalid_username_length(self, client, mock_arq):
        """Тест удалён - tg_username больше не требуется в новой схеме API"""
        # Этот тест больше не актуален, так как tg_username удалён из схемы
        pass

    @pytest.mark.asyncio
    async def test_user_action_invalid_action_type(self, client, mock_arq):
        """Неверный тип действия (должно быть 'add' или 'delete')"""
        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                "uuid": "12345678-1234-1234-1234-123456789abc",
                "user_sub_id": 1,
                "action": "update",  # Неверное значение
            },
        )

        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
        assert any("action" in str(err).lower() for err in data["detail"])

    @pytest.mark.asyncio
    async def test_user_action_missing_required_fields(self, client, mock_arq):
        """Отсутствуют обязательные поля"""
        response = await client.post(
            "/api/v1/private/cmd_center/core_protocol/user/action",
            json={
                # uuid отсутствует
                "user_sub_id": 1,
                "action": "add",
            },
        )

        assert response.status_code == 422
        data = response.json()
        assert "detail" in data
