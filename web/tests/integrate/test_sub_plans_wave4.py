"""Интеграционные тесты Волны 4 для тарифов: B-3 (витринный /plans/all без N+1) и B-18 (hide_config_settings)."""

import pytest

PLANS = "/api/v1/private/subscriptions/plans"


@pytest.mark.asyncio
async def test_plans_all_returns_showcase_dto_without_n_plus_1(client, sub_plan_seed, virtual_node_seed, db_pool):
    """B-3: GET /plans/all возвращает description, position, offers, locations (с country_code), active_subs_count и hide_config_settings."""
    plan_id = sub_plan_seed["plan_id_1"]
    node_id = virtual_node_seed["node_id_1"]
    vnode_id = virtual_node_seed["vnode_id_1"]

    await db_pool.execute("UPDATE nodes SET country_code = 'DE' WHERE id = $1", node_id)
    await db_pool.execute(
        "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
        plan_id,
        vnode_id,
    )
    uid = await db_pool.fetchval("INSERT INTO users (tg_username) VALUES ('plan_active_sub_user') RETURNING id")
    await db_pool.execute(
        """
        INSERT INTO user_subs (user_id, sub_plan_id, is_active, is_limited, infinite_traffic, infinite_expire, uuid, b64_id)
        VALUES ($1, $2, true, false, true, true, '11111111-1111-4111-8111-111111111111', 'plan_showcase_b64_token_1')
        """,
        uid,
        plan_id,
    )

    resp = await client.get(f"{PLANS}/all")
    assert resp.status_code == 200
    plans = resp.json()["plans"]
    plan = next(p for p in plans if p["id"] == plan_id)
    assert plan["description"] is not None
    assert plan["position"] is not None
    assert plan["hide_config_settings"] is False
    assert plan["active_subs_count"] == 1
    assert len(plan["offers"]) == 1
    assert plan["offers"][0]["offer_id"] == sub_plan_seed["offer_id_1"]
    assert plan["offers"][0]["ttl_days"] == 30
    assert len(plan["locations"]) == 1
    assert plan["locations"][0]["node_proto_id"] == vnode_id
    assert plan["locations"][0]["country_code"] == "DE"


@pytest.mark.asyncio
async def test_plan_hide_config_settings_crud(client, sub_plan_seed):
    """B-18: PUT /plans/{id} сохраняет hide_config_settings, GET /plans/{id} и /plans/all отдают его."""
    plan_id = sub_plan_seed["plan_id_1"]
    upd = await client.put(f"{PLANS}/{plan_id}", json={"hide_config_settings": True})
    assert upd.status_code == 200

    detail = (await client.get(f"{PLANS}/{plan_id}")).json()["plan"]
    assert detail["hide_config_settings"] is True

    listing = (await client.get(f"{PLANS}/all")).json()["plans"]
    plan = next(p for p in listing if p["id"] == plan_id)
    assert plan["hide_config_settings"] is True


@pytest.mark.asyncio
async def test_plans_all_server_sorting(client, db_pool):
    """Блок A: GET /plans/all поддерживает order_by (position, is_active, id) и order_dir (asc, desc)."""
    p1 = await db_pool.fetchval(
        "INSERT INTO sub_plans (title, position, is_active) VALUES ('sort_plan_a', 30, true) RETURNING id"
    )
    p2 = await db_pool.fetchval(
        "INSERT INTO sub_plans (title, position, is_active) VALUES ('sort_plan_b', 10, false) RETURNING id"
    )
    p3 = await db_pool.fetchval(
        "INSERT INTO sub_plans (title, position, is_active) VALUES ('sort_plan_c', 20, true) RETURNING id"
    )
    created = {p1, p2, p3}

    def pick(resp):
        assert resp.status_code == 200
        return [p["id"] for p in resp.json()["plans"] if p["id"] in created]

    assert pick(await client.get(f"{PLANS}/all", params={"order_by": "position", "order_dir": "asc"})) == [p2, p3, p1]
    assert pick(await client.get(f"{PLANS}/all", params={"order_by": "position", "order_dir": "desc"})) == [p1, p3, p2]
    # is_active DESC -> активные (true) сначала, внутри по position ASC (p3=20, p1=30), затем неактивные (p2)
    assert pick(await client.get(f"{PLANS}/all", params={"order_by": "is_active", "order_dir": "desc"})) == [p3, p1, p2]
    # is_active ASC -> неактивные (false) сначала (p2), затем активные по position ASC (p3, p1)
    assert pick(await client.get(f"{PLANS}/all", params={"order_by": "is_active", "order_dir": "asc"})) == [p2, p3, p1]
    assert pick(await client.get(f"{PLANS}/all", params={"order_by": "id", "order_dir": "desc"})) == [p3, p2, p1]
    # Невалидное значение order_by отклоняется валидацией
    bad = await client.get(f"{PLANS}/all", params={"order_by": "title"})
    assert bad.status_code == 422
