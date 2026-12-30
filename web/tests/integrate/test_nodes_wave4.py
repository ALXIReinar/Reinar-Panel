"""Интеграционные тесты Волны 4 для нод и инстансов: B-4, B-5, C-1 (country_code), B-19 (/verify + /visibility), B-06 (/vitals)."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from web.config_dir.config import get_cmd_exec_aiohttp


def _mock_aiohttp(responses_by_path: dict[str, tuple[int, dict]]):
    session = MagicMock()

    def _make_cm(url: str):
        status, payload = 404, {"success": False}
        for path, val in responses_by_path.items():
            if path in str(url):
                status, payload = val
                break
        resp = AsyncMock()
        resp.status = status
        resp.json = AsyncMock(return_value=payload)
        resp.raise_for_status = MagicMock()
        cm = AsyncMock()
        cm.__aenter__.return_value = resp
        cm.__aexit__.return_value = None
        return cm

    session.get.side_effect = lambda url, **kw: _make_cm(url)
    session.post.side_effect = lambda url, **kw: _make_cm(url)
    return session


@pytest.mark.asyncio
async def test_nodes_all_vnodes_summary_and_country_code(client, virtual_node_seed, db_pool):
    """B-4 + C-1: country_code сохраняется/отдаётся; GET /nodes/all возвращает vnodes_summary, GET /nodes/{id}/vnodes — core_id/core_title."""
    node_id = virtual_node_seed["node_id_1"]
    upd = await client.put(f"/api/v1/private/nodes/update/{node_id}", json={"country_code": "de"})
    assert upd.status_code == 200

    detail = (await client.get(f"/api/v1/private/nodes/{node_id}")).json()["node"]
    assert detail["country_code"] == "DE"

    nodes = (await client.get("/api/v1/private/nodes/all", params={"limit": 50})).json()["nodes"]
    n1 = next(n for n in nodes if n["id"] == node_id)
    assert n1["country_code"] == "DE"
    assert n1["vnodes_summary"]["total"] == 2
    assert n1["vnodes_summary"]["ok"] == 1
    assert n1["vnodes_summary"]["pending"] == 1
    assert n1["vnodes_summary"]["failed"] == 0
    assert 8443 in n1["vnodes_summary"]["ports"]

    vnodes = (await client.get(f"/api/v1/private/nodes/{node_id}/vnodes", params={"limit": 30})).json()["protocols"]
    assert len(vnodes) == 2
    assert all(v["core_id"] is not None and v["core_title"] for v in vnodes)


@pytest.mark.asyncio
async def test_instances_pagination_search_core_filter_and_summary(client, virtual_node_seed, db_pool):
    """B-5: GET /nodes/protocols/all поддерживает limit/offset/search/core_id и возвращает total + summary."""
    await db_pool.execute("UPDATE nodes SET country_code = 'NL' WHERE id = $1", virtual_node_seed["node_id_1"])

    resp = await client.get(
        "/api/v1/private/nodes/protocols/all",
        params={"limit": 1, "offset": 0, "search": "*8443*", "is_active": True},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert len(body["protocols"]) == 1
    item = body["protocols"][0]
    assert item["proto_port"] == 8443
    assert item["country_code"] == "NL"
    assert item["core_id"] is not None and item["core_title"]
    assert body["summary"]["total"] == 1
    assert body["summary"]["healthy"] == 1

    # Фильтр по reg_status сохраняет полный summary по базовым фильтрам
    all_failed = await client.get("/api/v1/private/nodes/protocols/all", params={"reg_status": 3})
    assert all_failed.status_code == 200
    failed_body = all_failed.json()
    assert failed_body["total"] == 1
    assert failed_body["summary"]["total"] == 3
    assert failed_body["summary"]["healthy"] == 1
    assert failed_body["summary"]["pending"] == 1
    assert failed_body["summary"]["failed"] == 1
    assert failed_body["summary"]["hidden"] == 2


@pytest.mark.asyncio
async def test_vnode_verify_is_informational_and_put_updates_visibility(client, test_app, virtual_node_seed, db_pool):
    """B-19 (Вариант А): PUT /nodes/protocols/{id} свободно переключает user_visible; /verify — информационная диагностика."""
    vnode_id = virtual_node_seed["vnode_id_2"]
    await db_pool.execute(
        "UPDATE nodes_protocols SET reg_status = 2, config_path = '/etc/xray/v2.json', config_link = 'vless://x', is_verified = false, user_visible = false WHERE id = $1",
        vnode_id,
    )

    # Обычный PUT включает user_visible без блокировки
    put_resp = await client.put(
        f"/api/v1/private/nodes/protocols/{vnode_id}", json={"title": "Renamed V2", "user_visible": True}
    )
    assert put_resp.status_code == 200
    assert await db_pool.fetchval("SELECT user_visible FROM nodes_protocols WHERE id = $1", vnode_id) is True

    # Прогон /verify с моком node_client -> успех, фиксирует is_verified/verified_at и не трогает user_visible
    fake_http = _mock_aiohttp(
        {
            "/node/ping": (200, {"success": True, "service": "node-1"}),
            "/node/config/read": (200, {"success": True, "content": "{}"}),
        }
    )
    test_app.dependency_overrides[get_cmd_exec_aiohttp] = lambda: fake_http
    try:
        verify_resp = await client.post(f"/api/v1/private/nodes/protocols/{vnode_id}/verify")
        assert verify_resp.status_code == 200
        vdata = verify_resp.json()
        assert vdata["success"] is True
        assert vdata["is_verified"] is True
        assert vdata["verified_at"] is not None
        assert vdata["user_visible"] is True
        assert len(vdata["checks"]) >= 5
    finally:
        test_app.dependency_overrides.pop(get_cmd_exec_aiohttp, None)


@pytest.mark.asyncio
async def test_node_vitals_proxy(client, test_app, virtual_node_seed):
    """B-06: GET /private/nodes/{id}/vitals проксирует виталы с node_client."""
    node_id = virtual_node_seed["node_id_1"]
    fake_http = _mock_aiohttp(
        {
            "/node/vitals": (
                200,
                {
                    "success": True,
                    "cpu_pct": 12.5,
                    "ram_pct": 43.2,
                    "ram_used_mb": 1024,
                    "ram_total_mb": 2048,
                    "uptime_sec": 3600,
                    "load_avg": [0.1, 0.2, 0.3],
                    "online_peers": 17,
                    "vnodes_count": 2,
                },
            )
        }
    )
    test_app.dependency_overrides[get_cmd_exec_aiohttp] = lambda: fake_http
    try:
        resp = await client.get(f"/api/v1/private/nodes/{node_id}/vitals")
        assert resp.status_code == 200
        data = resp.json()
        assert data["cpu_pct"] == 12.5
        assert data["online_peers"] == 17
    finally:
        test_app.dependency_overrides.pop(get_cmd_exec_aiohttp, None)
