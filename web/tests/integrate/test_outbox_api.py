"""Интеграционные тесты GET /api/v1/private/outbox/all: фильтры, sort_dir, user_id."""

import pytest

OUTBOX = "/api/v1/private/outbox/all"


@pytest.mark.asyncio
async def test_outbox_filters_sort_and_user_id(client, sub_plan_seed, virtual_node_seed, db_pool):
    """Блок B: фильтрация по user_sub_id, node_proto_id, operation, is_retried, сортировка asc/desc и user_id."""
    plan_id = sub_plan_seed["plan_id_1"]
    vnode_1 = virtual_node_seed["vnode_id_1"]
    vnode_2 = virtual_node_seed["vnode_id_2"]

    user_1 = await db_pool.fetchval("INSERT INTO users (tg_username) VALUES ('outbox_u1') RETURNING id")
    user_2 = await db_pool.fetchval("INSERT INTO users (tg_username) VALUES ('outbox_u2') RETURNING id")

    sub_1 = await db_pool.fetchval(
        """
        INSERT INTO user_subs (user_id, sub_plan_id, is_active, is_limited, infinite_traffic, infinite_expire, uuid, b64_id)
        VALUES ($1, $2, true, false, true, true, '21111111-1111-4111-8111-111111111111', 'outbox_b64_1')
        RETURNING id
        """,
        user_1,
        plan_id,
    )
    sub_2 = await db_pool.fetchval(
        """
        INSERT INTO user_subs (user_id, sub_plan_id, is_active, is_limited, infinite_traffic, infinite_expire, uuid, b64_id)
        VALUES ($1, $2, true, false, true, true, '22222222-2222-4222-8222-222222222222', 'outbox_b64_2')
        RETURNING id
        """,
        user_2,
        plan_id,
    )

    e1 = await db_pool.fetchval(
        """
        INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, node_proto_id, operation, is_retried, retry_count, next_retry_at, last_error)
        VALUES ('21111111-1111-4111-8111-111111111111', $1, $2, 1, false, 4, now() + interval '10 minutes', 'HTTP 428: Precondition Required')
        RETURNING id
        """,
        sub_1,
        vnode_1,
    )
    e2 = await db_pool.fetchval(
        """
        INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, node_proto_id, operation, is_retried)
        VALUES ('22222222-2222-4222-8222-222222222222', $1, $2, 2, true)
        RETURNING id
        """,
        sub_2,
        vnode_2,
    )
    e3 = await db_pool.fetchval(
        """
        INSERT INTO sub_nodes_outbox (user_uuid, user_sub_id, node_proto_id, operation, is_retried)
        VALUES ('21111111-1111-4111-8111-111111111111', $1, $2, 1, true)
        RETURNING id
        """,
        sub_1,
        vnode_2,
    )

    # Базовый порядок asc и наличие user_id + метаданных повторов/ошибки
    resp_asc = await client.get(OUTBOX, params={"sort_dir": "asc"})
    assert resp_asc.status_code == 200
    events_asc = resp_asc.json()["events"]
    assert [e["id"] for e in events_asc] == [e1, e2, e3]
    assert {e["id"]: e["user_id"] for e in events_asc} == {e1: user_1, e2: user_2, e3: user_1}
    assert events_asc[0]["retry_count"] == 4
    assert events_asc[0]["next_retry_at"] is not None
    assert events_asc[0]["last_error"] == "HTTP 428: Precondition Required"

    # Порядок desc + курсор last_id
    resp_desc = await client.get(OUTBOX, params={"sort_dir": "desc"})
    assert resp_desc.status_code == 200
    assert [e["id"] for e in resp_desc.json()["events"]] == [e3, e2, e1]

    resp_desc_cursor = await client.get(OUTBOX, params={"sort_dir": "desc", "last_id": e3})
    assert resp_desc_cursor.status_code == 200
    assert [e["id"] for e in resp_desc_cursor.json()["events"]] == [e2, e1]

    # Фильтр по user_sub_id
    r_sub = await client.get(OUTBOX, params={"user_sub_id": sub_1})
    assert [e["id"] for e in r_sub.json()["events"]] == [e1, e3]

    # Фильтр по node_proto_id
    r_vnode = await client.get(OUTBOX, params={"node_proto_id": vnode_2})
    assert [e["id"] for e in r_vnode.json()["events"]] == [e2, e3]

    # Фильтр по operation
    r_op = await client.get(OUTBOX, params={"operation": 2})
    assert [e["id"] for e in r_op.json()["events"]] == [e2]

    # Фильтр по is_retried
    r_pending = await client.get(OUTBOX, params={"is_retried": "false"})
    assert [e["id"] for e in r_pending.json()["events"]] == [e1]

    r_retried = await client.get(OUTBOX, params={"is_retried": "true"})
    assert [e["id"] for e in r_retried.json()["events"]] == [e2, e3]

    # Комбинированный фильтр
    r_combo = await client.get(
        OUTBOX,
        params={"user_sub_id": sub_1, "node_proto_id": vnode_2, "operation": 1, "is_retried": "true"},
    )
    assert [e["id"] for e in r_combo.json()["events"]] == [e3]
