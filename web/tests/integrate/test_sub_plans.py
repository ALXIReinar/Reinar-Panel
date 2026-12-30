"""
Интеграционные тесты для API планов подписок (sub_plans_api.py)
Тестируют CRUD операции с планами подписок и привязку виртуальных нод
"""

import pytest

PLANS = "/api/v1/private/subscriptions/plans"


@pytest.mark.asyncio
async def test_offer_lifecycle(client, sub_plan_seed):
    plan = f"{PLANS}/{sub_plan_seed['plan_id_1']}"
    other = f"{PLANS}/{sub_plan_seed['plan_id_2']}"
    body = {
        "ttl_days": 14,
        "cost": 0,
        "position": 8,
        "is_active": True,
        "traffic_limit_day_mb": 100,
        "traffic_limit_mb": 900,
        "infinite_traffic": False,
        "infinite_expire": True,
    }
    created = await client.post(f"{plan}/offers", json=body)
    assert created.status_code == 201
    offer_id = created.json()["offer_id"]
    assert created.json() == {"success": True, "offer_id": offer_id}
    assert type(offer_id) is int
    assert (await client.post(f"{plan}/offers", json=body)).status_code == 409
    assert (await client.post(f"{other}/offers", json=body)).status_code == 201
    inactive = await client.post(f"{plan}/offers", json={**body, "is_active": False})
    assert inactive.status_code == 201
    assert (await client.delete(f"{other}/offers/{offer_id}")).status_code == 404
    offers = (await client.get(plan)).json()["plan"]["offers"]
    offer = next(o for o in offers if o["offer_id"] == offer_id)
    assert {key: offer[key] for key in body} == body
    deleted = await client.delete(f"{plan}/offers/{offer_id}")
    assert deleted.status_code == 200
    assert deleted.json() == {"success": True}
    assert (await client.delete(f"{plan}/offers/{offer_id}")).status_code == 404
    remaining = (await client.get(plan)).json()["plan"]["offers"]
    assert {o["offer_id"] for o in remaining} == {sub_plan_seed["offer_id_1"], inactive.json()["offer_id"]}


@pytest.mark.asyncio
async def test_offer_create_validation(client, sub_plan_seed):
    url = f"{PLANS}/{sub_plan_seed['plan_id_1']}/offers"
    body = {"ttl_days": 1, "cost": 0}
    assert (await client.post(f"{PLANS}/99999/offers", json=body)).status_code == 404
    for change in ({"cost": -1}, {"ttl_days": 0}, {"traffic_limit_mb": -2}):
        assert (await client.post(url, json={**body, **change})).status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [{}, {"offers": []}, {"title": "Новый тариф"}])
async def test_offer_optional(client, sub_plan_seed, body):
    url = f"{PLANS}/{sub_plan_seed['plan_id_1']}"
    result = await client.put(url, json=body)
    assert result.status_code == 200
    assert result.json()["offer_update_count"] == 0
    assert (await client.get(url)).json()["plan"]["title"] == body.get("title", "Basic Plan")
    assert (await client.put(f"{PLANS}/99999", json=body)).status_code == 404


@pytest.fixture
async def offer_batch(db_pool, sub_plan_seed):
    plan_id = sub_plan_seed["plan_id_1"]
    second = await db_pool.fetchval(
        """INSERT INTO sub_plan_offers (sub_plan_id, ttl_days, cost, is_active, position, traffic_limit_mb)
           VALUES ($1, 7, 50, true, 2, 800) RETURNING id""",
        plan_id,
    )
    return f"{PLANS}/{plan_id}", sub_plan_seed["offer_id_1"], second


@pytest.mark.asyncio
async def test_offer_batch(client, offer_batch):
    url, first, second = offer_batch
    changes = [{"offer_id": first, "cost": 0}, {"offer_id": second, "ttl_days": 10, "infinite_traffic": True}]
    response = await client.put(url, json={"offers": changes})
    assert response.status_code == 200
    assert response.json()["offer_update_count"] == 2
    rows = {o["offer_id"]: o for o in (await client.get(url)).json()["plan"]["offers"]}
    assert (rows[first]["cost"], rows[first]["ttl_days"], rows[first]["traffic_day_limit"]) == (0, 30, 10240)
    assert (rows[second]["cost"], rows[second]["ttl_days"], rows[second]["traffic_limit"]) == (50, 10, 800)
    assert rows[second]["infinite_traffic"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("foreign", [True, False])
async def test_offer_rollback(client, offer_batch, sub_plan_seed, foreign):
    url, first, second = offer_batch
    other = f"{PLANS}/{sub_plan_seed['plan_id_2']}"
    before = (await client.get(url)).json()
    untouched = (await client.get(other)).json()
    changes = [
        {"offer_id": first, "position": 1, "cost": 800},
        {"offer_id": sub_plan_seed["offer_id_2"] if foreign else second, "position": 1},
    ]
    result = await client.put(url, json={"title": "Откат", "offers": changes})
    assert result.status_code == (404 if foreign else 409)
    assert (await client.get(url)).json() == before
    assert (await client.get(other)).json() == untouched


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "day,total", [("traffic_limit_day_mb", "traffic_limit_mb"), ("traffic_limit_day", "traffic_limit_total")]
)
async def test_offer_limits(client, sub_plan_seed, day, total):
    url = f"{PLANS}/{sub_plan_seed['plan_id_1']}"
    for value, expected in [(0, 0), (20, 20), (None, None), (40, 40), (-1, None)]:
        change = {"offer_id": sub_plan_seed["offer_id_1"], day: value, total: value}
        assert (await client.put(url, json={"offers": [change]})).status_code == 200
        offer = (await client.get(url)).json()["plan"]["offers"][0]
        assert offer["traffic_day_limit"] == offer["traffic_limit"] == expected
        assert offer["traffic_limit_day_mb"] == offer["traffic_limit_mb"] == expected
        assert offer["infinite_traffic"] is False


@pytest.mark.asyncio
async def test_offer_foreign_update(client, sub_plan_seed):
    other = f"{PLANS}/{sub_plan_seed['plan_id_2']}"
    change = {"offer_id": sub_plan_seed["offer_id_2"], "cost": 1}
    result = await client.put(f"{PLANS}/{sub_plan_seed['plan_id_1']}", json={"offers": [change]})
    assert result.status_code == 404
    assert (await client.get(other)).json()["plan"]["offers"][0]["cost"] == 2000


@pytest.mark.asyncio
async def test_offer_delete_existing(client, sub_plan_seed):
    url = f"{PLANS}/{sub_plan_seed['plan_id_1']}/offers/{sub_plan_seed['offer_id_1']}"
    assert (await client.delete(url)).status_code == 200


class TestCreateSubPlan:
    """Тесты для POST /api/v1/private/subscriptions/plans/create"""

    @pytest.mark.asyncio
    async def test_create_plan_success(self, client, db_seed):
        """Успешное создание плана подписки"""
        response = await client.post("/api/v1/private/subscriptions/plans/create", json={"title": "New Test Plan"})

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "plan" in data
        assert data["message"] == "Группа подписок создана"
        assert isinstance(data["plan"], int)

    @pytest.mark.asyncio
    async def test_create_plan_duplicate(self, client, sub_plan_seed):
        """Дубликат title (409 Conflict) - ON CONFLICT DO NOTHING"""
        response = await client.post(
            "/api/v1/private/subscriptions/plans/create",
            json={
                "title": "Basic Plan"  # Уже существует в sub_plan_seed
            },
        )

        assert response.status_code == 409
        data = response.json()
        assert data["detail"]["success"] is False
        assert "уже существует" in data["detail"]["message"]

    @pytest.mark.asyncio
    async def test_create_plan_empty_title(self, client, db_seed):
        """Валидация: пустое название (422)"""
        response = await client.post("/api/v1/private/subscriptions/plans/create", json={"title": ""})

        assert response.status_code == 422  # Pydantic validation error


class TestUpdateSubPlan:
    """Тесты для PUT /api/v1/private/subscriptions/plans/update"""

    @pytest.mark.asyncio
    async def test_update_plan_full(self, client, sub_plan_seed):
        """Полное обновление всех полей плана"""
        plan_id = sub_plan_seed["plan_id_1"]
        offer_id = sub_plan_seed["offer_id_1"]

        response = await client.put(
            f"/api/v1/private/subscriptions/plans/{plan_id}",
            json={
                "title": "Updated Basic Plan",
                "description": "Updated description for basic plan",
                "is_active": False,
                "offers": [
                    {
                        "offer_id": offer_id,
                        "ttl_days": 60,
                        "cost": 1000,
                        "traffic_limit_day": 20480,
                        "traffic_limit_total": None,
                        "infinite_traffic": False,
                        "infinite_expire": False,
                        "is_active": False,
                    }
                ],
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Группа подписок обновлена"
        assert data["offer_update_count"] == 1

        # Проверяем что данные обновились в БД
        get_response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")
        get_data = get_response.json()
        updated_plan = get_data["plan"]
        assert updated_plan["title"] == "Updated Basic Plan"
        assert updated_plan["description"] == "Updated description for basic plan"
        assert updated_plan["is_active"] is False

        # Проверяем offer
        offers = get_data["plan"]["offers"]
        assert len(offers) == 1
        offer = offers[0]
        assert offer["ttl_days"] == 60
        assert offer["cost"] == 1000
        assert offer["traffic_day_limit"] == 20480
        assert offer["is_active"] is False

    @pytest.mark.asyncio
    async def test_update_plan_partial(self, client, sub_plan_seed):
        """Частичное обновление (только title)"""
        plan_id = sub_plan_seed["plan_id_2"]
        offer_id = sub_plan_seed["offer_id_2"]  # noqa: F841

        response = await client.put(
            f"/api/v1/private/subscriptions/plans/{plan_id}",
            json={
                "title": "Renamed Premium Plan",
                "offers": [],  # Пустой массив - ничего не обновляем в offers
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

        # Проверяем что только title изменился, остальные поля остались прежними
        get_response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")
        get_data = get_response.json()
        updated_plan = get_data["plan"]
        assert updated_plan["title"] == "Renamed Premium Plan"

        # Старые значения в offer сохранились
        offers = get_data["plan"]["offers"]
        assert len(offers) == 1
        offer = offers[0]
        assert offer["ttl_days"] == 90
        assert offer["cost"] == 2000
        assert offer["infinite_traffic"] is True
        assert offer["is_active"] is False

    @pytest.mark.asyncio
    async def test_update_plan_attach_vnodes(self, client, sub_plan_seed, virtual_node_seed, mock_arq):
        """Добавление виртуальных нод через /locations endpoint"""
        plan_id = sub_plan_seed["plan_id_1"]
        vnode_id_1 = virtual_node_seed["vnode_id_1"]
        vnode_id_2 = virtual_node_seed["vnode_id_2"]

        response = await client.put(
            f"/api/v1/private/subscriptions/plans/{plan_id}/locations",
            json={"add_vnodes": [vnode_id_1, vnode_id_2], "remove_vnodes": []},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        # Поле attache_job_id может быть None если нет активных подписок на этот план
        assert "attache_job_id" in data
        assert data["detache_job_id"] is None  # Удаления не было

        # Проверяем что виртуальные ноды привязались
        get_response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")
        get_data = get_response.json()
        vnodes = get_data["plan"]["vnodes"]
        assert len(vnodes) == 2
        vnode_ids = [vnode["node_proto_id"] for vnode in vnodes]
        assert vnode_id_1 in vnode_ids
        assert vnode_id_2 in vnode_ids

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_visible", [True, False])
    async def test_update_plan_detach_vnodes(
        self, client, sub_plan_seed, virtual_node_seed, db_pool, mock_arq, user_visible
    ):
        """Отвязка опережает отложенный add и на видимой, и на скрытой ноде."""
        plan_id = sub_plan_seed["plan_id_1"]
        vnode_id_1 = virtual_node_seed["vnode_id_1"]
        vnode_id_2 = virtual_node_seed["vnode_id_2"]

        # Сначала привязываем ноды
        async with db_pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($1, $3)",
                plan_id,
                vnode_id_1,
                vnode_id_2,
            )
            sub_id = await conn.fetchval(
                """
                WITH subscriber AS (INSERT INTO users (tg_id) VALUES (83421) RETURNING id)
                INSERT INTO user_subs (user_id, sub_plan_id, is_active, uuid, b64_id, infinite_traffic, infinite_expire)
                SELECT id, $1, true, 'detach-test-uuid', 'detach-test-sub', true, true FROM subscriber
                RETURNING id
                """,
                plan_id,
            )
            await conn.execute(
                """
                INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, operation, node_proto_id)
                VALUES ('detach-test-uuid', $1, 1, $2)
                """,
                sub_id,
                vnode_id_1,
            )
            await conn.execute("UPDATE nodes_protocols SET user_visible = $2 WHERE id = $1", vnode_id_1, user_visible)

        # Теперь отвязываем одну ноду
        response = await client.put(
            f"/api/v1/private/subscriptions/plans/{plan_id}/locations",
            json={"add_vnodes": [], "remove_vnodes": [vnode_id_1]},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["detache_job_id"] == "test-job-12345"
        assert data.get("detach_job_id") == "test-job-12345"
        assert "attach_job_id" in data and data["attach_job_id"] == data["attache_job_id"]
        assert data["attache_job_id"] is None  # Добавления не было
        async with db_pool.acquire() as conn:
            event = await conn.fetchrow(
                """
                SELECT o.id, o.node_proto_id, o.operation, r.revision
                FROM sub_nodes_outbox o
                JOIN sub_node_operation_revisions r
                  ON (r.node_proto_id, r.user_sub_id, r.event_id) = (o.node_proto_id, o.user_sub_id, o.id)
                WHERE o.user_sub_id = $1
                """,
                sub_id,
            )
        assert event["node_proto_id"] == vnode_id_1
        assert event["operation"] == 2
        assert event["revision"] == 2
        mock_arq.enqueue_job.assert_awaited_once_with("pointed_bulk_action", [event["id"]], "delete")

        # Проверяем что осталась только одна нода
        get_response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")
        get_data = get_response.json()
        vnodes = get_data["plan"]["vnodes"]
        assert len(vnodes) == 1
        assert vnodes[0]["node_proto_id"] == vnode_id_2

    @pytest.mark.asyncio
    async def test_update_plan_attach_and_detach(self, client, sub_plan_seed, virtual_node_seed, db_pool, mock_arq):
        """Одновременный attach + detach виртуальных нод через /locations endpoint"""
        plan_id = sub_plan_seed["plan_id_1"]
        vnode_id_1 = virtual_node_seed["vnode_id_1"]
        vnode_id_2 = virtual_node_seed["vnode_id_2"]
        vnode_id_3 = virtual_node_seed["vnode_id_3"]

        # Привязываем vnode_id_1
        async with db_pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2)", plan_id, vnode_id_1
            )

        # Отвязываем vnode_id_1 и привязываем vnode_id_2, vnode_id_3
        response = await client.put(
            f"/api/v1/private/subscriptions/plans/{plan_id}/locations",
            json={"add_vnodes": [vnode_id_2, vnode_id_3], "remove_vnodes": [vnode_id_1]},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        # Поля могут быть None если нет активных подписок на этот план
        assert "attache_job_id" in data
        assert "detache_job_id" in data

        # Проверяем результат
        get_response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")
        get_data = get_response.json()
        vnodes = get_data["plan"]["vnodes"]
        assert len(vnodes) == 2
        vnode_ids = [vnode["node_proto_id"] for vnode in vnodes]
        assert vnode_id_1 not in vnode_ids
        assert vnode_id_2 in vnode_ids
        assert vnode_id_3 in vnode_ids

    @pytest.mark.asyncio
    async def test_update_plan_attach_nonexistent_vnode(self, client, sub_plan_seed, mock_arq):
        """Attach несуществующих виртуальных нод через /locations endpoint - должен провалиться с ForeignKeyViolation"""
        plan_id = sub_plan_seed["plan_id_1"]

        # Пытаемся прикрепить несуществующие node_proto_id
        # ForeignKeyViolation должна быть поймана и преобразована в HTTP ошибку
        with pytest.raises(Exception):  # asyncpg.ForeignKeyViolationError поднимается как необработанное исключение
            response = await client.put(  # noqa: F841
                f"/api/v1/private/subscriptions/plans/{plan_id}/locations",
                json={
                    "add_vnodes": [99999, 88888],  # Несуществующие ID
                    "remove_vnodes": [],
                },
            )

    @pytest.mark.asyncio
    async def test_update_plan_detach_not_attached(self, client, sub_plan_seed, virtual_node_seed, mock_arq):
        """Detach виртуальных нод которые не привязаны - успешный DELETE но 0 строк удалено"""
        plan_id = sub_plan_seed["plan_id_1"]
        vnode_id_1 = virtual_node_seed["vnode_id_1"]
        vnode_id_2 = virtual_node_seed["vnode_id_2"]

        # Пытаемся открепить ноды, которые не привязаны (без предварительного INSERT)
        response = await client.put(
            f"/api/v1/private/subscriptions/plans/{plan_id}/locations",
            json={"add_vnodes": [], "remove_vnodes": [vnode_id_1, vnode_id_2]},
        )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        # Если ноды не были прикреплены, detache_job_id должен быть None (0 записей в outbox)
        # Или может быть job_id но с 0 операций
        # В зависимости от реализации - проверяем что нет ошибки
        assert "detache_job_id" in data

    @pytest.mark.asyncio
    async def test_update_plan_not_found_404(self, client, db_seed):
        """UPDATE несуществующего плана возвращает 404"""
        response = await client.put(
            "/api/v1/private/subscriptions/plans/99999", json={"title": "Updated Non-Existent Plan", "offers": []}
        )

        assert response.status_code == 404
        data = response.json()
        detail = data.get("detail", data)
        assert detail["success"] is False
        assert "не найдена" in detail["message"]


class TestDeleteSubPlan:
    """Тесты для DELETE /api/v1/private/subscriptions/plans/delete"""

    @pytest.mark.asyncio
    async def test_delete_plan_success(self, client, sub_plan_seed, db_pool):
        """Успешное удаление плана"""
        plan_id = sub_plan_seed["plan_id_2"]

        response = await client.delete(f"/api/v1/private/subscriptions/plans/{plan_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["message"] == "Группа подписок удалена"

        # Проверяем что план действительно удалён
        async with db_pool.acquire() as conn:
            exists = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM sub_plans WHERE id = $1 AND NOT is_deleted)", plan_id
            )
            assert exists is False

    @pytest.mark.asyncio
    async def test_delete_plan_keeps_links(self, client, sub_plan_seed, virtual_node_seed, db_pool):
        """Сохранение связей в vnodes_sub_plans"""
        plan_id = sub_plan_seed["plan_id_1"]
        vnode_id = virtual_node_seed["vnode_id_1"]

        # Привязываем виртуальную ноду к плану
        async with db_pool.acquire() as conn:
            link_id = await conn.fetchval(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2) RETURNING id",
                plan_id,
                vnode_id,
            )

        # Проверяем что связь существует
        async with db_pool.acquire() as conn:
            link_exists_before = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM vnodes_sub_plans WHERE id = $1)", link_id
            )
            assert link_exists_before is True

        # Удаляем план
        response = await client.delete(f"/api/v1/private/subscriptions/plans/{plan_id}")
        assert response.status_code == 200

        # Проверяем что связь сохранилась для действующих подписок
        async with db_pool.acquire() as conn:
            link_exists_after = await conn.fetchval(
                "SELECT EXISTS(SELECT 1 FROM vnodes_sub_plans WHERE id = $1)", link_id
            )
            assert link_exists_after is True


class TestGetAllSubPlans:
    """Тесты для GET /api/v1/private/subscriptions/plans/all"""

    @pytest.mark.asyncio
    async def test_independent_counts(self, client, sub_plan_seed, virtual_node_seed, db_pool):
        plan_id = sub_plan_seed["plan_id_1"]
        async with db_pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO sub_plan_offers (sub_plan_id, ttl_days, cost) VALUES ($1, 60, 100), ($1, 90, 150)",
                plan_id,
            )
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($1, $3)",
                plan_id,
                virtual_node_seed["vnode_id_1"],
                virtual_node_seed["vnode_id_2"],
            )
        response = await client.get("/api/v1/private/subscriptions/plans/all?limit=20")
        plan = next(plan for plan in response.json()["plans"] if plan["id"] == plan_id)
        assert (plan["sub_nodes_count"], plan["offers_count"]) == (2, 3)

    @pytest.mark.asyncio
    async def test_get_all_plans_empty(self, client, db_seed):
        """Получение пустого списка планов"""
        response = await client.get("/api/v1/private/subscriptions/plans/all?limit=20")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "plans" in data
        assert len(data["plans"]) == 0

    @pytest.mark.asyncio
    async def test_get_all_plans_with_data(self, client, sub_plan_seed):
        """Получение списка с несколькими планами"""
        response = await client.get("/api/v1/private/subscriptions/plans/all?limit=20")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "plans" in data
        assert len(data["plans"]) == 2

        # Проверяем структуру данных
        plan = data["plans"][0]
        assert "id" in plan
        assert "title" in plan
        assert "is_active" in plan
        assert "sub_nodes_count" in plan
        assert "offers_count" in plan


class TestGetSubPlanById:
    """Тесты для GET /api/v1/private/subscriptions/plans/get/{plan_id}"""

    @pytest.mark.asyncio
    async def test_get_plan_with_vnodes(self, client, sub_plan_seed, virtual_node_seed, db_pool):
        """Успешное получение плана с привязанными виртуальными нодами"""
        plan_id = sub_plan_seed["plan_id_1"]
        vnode_id_1 = virtual_node_seed["vnode_id_1"]
        vnode_id_2 = virtual_node_seed["vnode_id_2"]

        # Привязываем виртуальные ноды к плану
        async with db_pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2), ($1, $3)",
                plan_id,
                vnode_id_1,
                vnode_id_2,
            )

        response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "plan" in data
        assert "vnodes" in data["plan"]
        assert "offers" in data["plan"]

        # Проверяем данные плана
        plan = data["plan"]
        assert plan["title"] == "Basic Plan"
        assert plan["is_active"] is True

        # Проверяем offers
        offers = data["plan"]["offers"]
        assert len(offers) == 1
        offer = offers[0]
        assert offer["ttl_days"] == 30
        assert offer["cost"] == 500
        assert offer["traffic_day_limit"] == 10240

        # Проверяем виртуальные ноды
        vnodes = data["plan"]["vnodes"]
        assert len(vnodes) == 2
        vnode_ids = [vnode["node_proto_id"] for vnode in vnodes]
        assert vnode_id_1 in vnode_ids
        assert vnode_id_2 in vnode_ids

        # Проверяем структуру данных виртуальных нод
        vnode = vnodes[0]
        assert "link_id" in vnode
        assert "node_proto_id" in vnode
        assert "node_id" in vnode
        assert "proto_id" in vnode
        assert "node_title" in vnode
        assert "proto_title" in vnode

    @pytest.mark.asyncio
    async def test_get_plan_without_vnodes(self, client, sub_plan_seed):
        """План без привязанных виртуальных нод"""
        plan_id = sub_plan_seed["plan_id_2"]

        response = await client.get(f"/api/v1/private/subscriptions/plans/{plan_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "plan" in data
        assert "vnodes" in data["plan"]
        assert "offers" in data["plan"]
        assert len(data["plan"]["vnodes"]) == 0

        # Проверяем offers
        offers = data["plan"]["offers"]
        assert len(offers) == 1
        offer = offers[0]
        assert offer["ttl_days"] == 90
        assert offer["cost"] == 2000
        assert offer["infinite_traffic"] is True

    @pytest.mark.asyncio
    async def test_get_plan_not_found(self, client, db_seed):
        """План не найден (404)"""
        response = await client.get("/api/v1/private/subscriptions/plans/9999")

        assert response.status_code == 404
        data = response.json()
        assert data["detail"] == "Группа подписок не найдена"


@pytest.mark.asyncio
@pytest.mark.parametrize('active', [True, False])
async def test_archive_plan(client, db_pool, sub_plan_seed, active):
    import asyncpg

    pid = sub_plan_seed['plan_id_1']
    url = f'{PLANS}/{pid}'
    title = await db_pool.fetchval(
        'UPDATE sub_plans SET is_active=$2, position=401 WHERE id=$1 RETURNING title', pid, active
    )
    for _ in range(2):
        assert (await client.delete(url)).json() == {'success': True, 'message': 'Группа подписок удалена'}
    assert await db_pool.fetchval('SELECT count(*) FROM sub_plan_offers WHERE sub_plan_id=$1', pid) > 0
    assert await db_pool.fetchval('SELECT is_active FROM sub_plans WHERE id=$1 AND is_deleted', pid) is active
    assert (await client.get(url)).status_code == 404
    assert (await client.put(url, json={'title': 'Скрытый'})).status_code == 404
    assert (await client.post(f'{url}/offers', json={'ttl_days': 1, 'cost': 10})).status_code == 404
    assert (await client.put(f'{url}/locations', json={'add_vnodes': [1], 'remove_vnodes': []})).status_code == 404
    assert (await client.delete(f"{url}/offers/{sub_plan_seed['offer_id_1']}")).status_code == 404
    assert all(p['id'] != pid for p in (await client.get(f'{PLANS}/all')).json()['plans'])
    await db_pool.execute('INSERT INTO sub_plans(title, position, is_active) VALUES ($1,401,true)', title)
    with pytest.raises(asyncpg.UniqueViolationError):
        await db_pool.execute('UPDATE sub_plans SET is_deleted=false WHERE id=$1', pid)
