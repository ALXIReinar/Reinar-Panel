"""Интеграционные тесты Волны 4: B-6 (сортировка /users/all + /private/search), C-3 (user_subs.note), F-16 (bulk add + plan)."""

from datetime import UTC, datetime, timedelta

import pytest


@pytest.mark.asyncio
async def test_users_all_order_by_and_wildcard_search(client, db_pool, sub_plan_seed):
    """B-6: GET /users/all поддерживает order_by (id/traffic/expire_date/registered_at) и wildcard * в search."""
    plan_id = sub_plan_seed["plan_id_1"]
    now = datetime.now(UTC)
    specs = [
        ("alpha_low", 600001, 10, now + timedelta(days=5), now - timedelta(days=3)),
        ("alpha_high", 600002, 500, now + timedelta(days=30), now - timedelta(days=1)),
        ("beta_mid", 600003, 100, now + timedelta(days=15), now - timedelta(days=2)),
    ]
    created_ids = []
    for i, (uname, tgid, used_mb, exp_dt, reg_dt) in enumerate(specs):
        uid = await db_pool.fetchval(
            "INSERT INTO users (tg_username, tg_id, registered_at) VALUES ($1, $2, $3) RETURNING id",
            uname,
            tgid,
            reg_dt,
        )
        created_ids.append(uid)
        await db_pool.execute(
            """
            INSERT INTO user_subs (user_id, sub_plan_id, is_active, is_limited, used_mb, expire_date, infinite_traffic, infinite_expire, uuid, b64_id)
            VALUES ($1, $2, true, false, $3, $4, false, false, $5, $6)
            """,
            uid,
            plan_id,
            used_mb,
            exp_dt,
            f"22222222-2222-4222-8222-22222222220{i}",
            f"b64_order_user_{i}_token_123",
        )

    by_traffic = (
        await client.get("/api/v1/private/users/all", params={"order_by": "traffic", "sort_by": "desc"})
    ).json()
    assert [u["tg_username"] for u in by_traffic["users"]] == ["alpha_high", "beta_mid", "alpha_low"]

    by_expire = (
        await client.get("/api/v1/private/users/all", params={"order_by": "expire_date", "sort_by": "asc"})
    ).json()
    assert [u["tg_username"] for u in by_expire["users"]] == ["alpha_low", "beta_mid", "alpha_high"]

    by_reg = (
        await client.get("/api/v1/private/users/all", params={"order_by": "registered_at", "sort_by": "desc"})
    ).json()
    assert [u["tg_username"] for u in by_reg["users"]] == ["alpha_high", "beta_mid", "alpha_low"]

    wildcard = (await client.get("/api/v1/private/users/all", params={"search": "alpha_*"})).json()
    assert wildcard["total"] == 2
    assert {u["tg_username"] for u in wildcard["users"]} == {"alpha_low", "alpha_high"}


@pytest.mark.asyncio
async def test_user_sub_note_add_update_and_clear(client, db_pool, sub_plan_seed, mock_arq):
    """C-3: user_subs.note сохраняется при добавлении, обновляется, очищается в null и отдаётся в list/detail."""
    plan_id = sub_plan_seed["plan_id_1"]
    uid = await db_pool.fetchval("INSERT INTO users (tg_username) VALUES ('note_user_test') RETURNING id")

    add_resp = await client.put(
        f"/api/v1/private/users/subs/{uid}",
        json={
            "user_subs_to_add": [
                {
                    "b64_id": "note_sub_b64_token_12345",
                    "uuid": "33333333-3333-4333-8333-333333333333",
                    "sub_plan_id": plan_id,
                    "infinite_traffic": True,
                    "infinite_expire": True,
                    "note": "Выдано саппортом",
                }
            ]
        },
    )
    assert add_resp.status_code == 200

    detail = (await client.get(f"/api/v1/private/users/{uid}")).json()
    sub = detail["subscriptions"][0]
    assert sub["note"] == "Выдано саппортом"
    sub_id = sub["user_sub_id"]

    listing = (await client.get("/api/v1/private/users/all", params={"search": "note_user_test"})).json()
    assert listing["users"][0]["subscriptions"][0]["note"] == "Выдано саппортом"

    # Обновление другого поля без note не затирает заметку
    keep_resp = await client.put(
        f"/api/v1/private/users/subs/{uid}",
        json={"user_subs_to_update": [{"user_sub_id": sub_id, "traffic_used_mb": 5}]},
    )
    assert keep_resp.status_code == 200
    assert (await client.get(f"/api/v1/private/users/{uid}")).json()["subscriptions"][0]["note"] == "Выдано саппортом"

    # Явный null очищает заметку
    clear_resp = await client.put(
        f"/api/v1/private/users/subs/{uid}",
        json={"user_subs_to_update": [{"user_sub_id": sub_id, "note": None}]},
    )
    assert clear_resp.status_code == 200
    assert (await client.get(f"/api/v1/private/users/{uid}")).json()["subscriptions"][0]["note"] is None


@pytest.mark.asyncio
async def test_bulk_add_users_with_subscription_plan(client, db_pool, sub_plan_seed, virtual_node_seed, mock_arq):
    """F-16: POST /users/bulk/add с sub_plan_id + ttl_days создаёт пользователей и сразу выдаёт им подписки."""
    plan_id = sub_plan_seed["plan_id_1"]
    await db_pool.execute(
        "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
        plan_id,
        virtual_node_seed["vnode_id_1"],
    )

    resp = await client.post(
        "/api/v1/private/users/bulk/add",
        json={
            "users": [
                {"tg_username": "bulk_plan_u1", "tg_id": 700001},
                {"tg_username": "bulk_plan_u2", "tg_id": 700002},
            ],
            "sub_plan_id": plan_id,
            "ttl_days": 14,
            "note": "Массовая выдача",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["users"]) == 2
    assert data["assigned_subs_count"] == 2

    subs = await db_pool.fetch(
        "SELECT note, infinite_expire, expire_date FROM user_subs WHERE sub_plan_id = $1",
        plan_id,
    )
    assert len(subs) == 2
    assert all(
        s["note"] == "Массовая выдача" and s["infinite_expire"] is False and s["expire_date"] is not None for s in subs
    )


@pytest.mark.asyncio
async def test_global_command_palette_search(client, db_pool, virtual_node_seed, sub_plan_seed):
    """B-6 (P2): GET /private/search?q=...&limit=5 ищет по инстансам, серверам, юзерам, планам и шаблонам."""
    await db_pool.execute("INSERT INTO users (tg_username, tg_id) VALUES ('search_needle_user', 888999)")
    resp = await client.get("/api/v1/private/search", params={"q": "xray", "limit": 3})
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert len(body["templates"]) == 3
    assert all("xray" in t["title"].lower() for t in body["templates"])

    user_resp = await client.get("/api/v1/private/search", params={"q": "search_needle*", "limit": 5})
    assert user_resp.status_code == 200
    assert len(user_resp.json()["users"]) == 1
    assert user_resp.json()["users"][0]["tg_username"] == "search_needle_user"
