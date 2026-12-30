"""Интеграционные тесты Волны 4: C-4 (whitelist category), C-2 (backups/read/rollback + active_subs_count), H-01 (timeout stdout)."""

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
async def test_whitelist_categories_add_list_update(client):
    """C-4: whitelist поддерживает строгий формат {command, category} в bulk/add, get/all и bulk/update."""
    add_resp = await client.post(
        "/api/v1/private/whitelist/bulk/add",
        json={
            "commands": [
                {"command": "uptime", "category": "diagnostics"},
                {"command": "wg", "category": "network"},
                {"command": "uname"},
            ]
        },
    )
    assert add_resp.status_code == 200
    ids = add_resp.json()["white_cmd_ids"]
    assert len(ids) == 3

    all_resp = await client.get("/api/v1/private/whitelist/all")
    assert all_resp.status_code == 200
    by_cmd = {c["command"]: c for c in all_resp.json()["commands"]}
    assert by_cmd["uptime"]["category"] == "diagnostics"
    assert by_cmd["wg"]["category"] == "network"
    assert by_cmd["uname"]["category"] == "general"

    # Обновляем категорию через bulk/update
    upd_resp = await client.put(
        "/api/v1/private/whitelist/bulk/update",
        json={"set_categories": {str(by_cmd["uname"]["id"]): "diagnostics"}},
    )
    assert upd_resp.status_code == 200
    all_after = {c["command"]: c for c in (await client.get("/api/v1/private/whitelist/all")).json()["commands"]}
    assert all_after["uname"]["category"] == "diagnostics"


@pytest.mark.asyncio
async def test_config_file_backups_read_rollback_and_active_subs_count(
    client, test_app, virtual_node_seed, sub_plan_seed, db_pool
):
    """C-2: config_file/read и vnode detail отдают active_subs_count; backups, backup/read и rollback проксируются на node_client."""
    vnode_id = virtual_node_seed["vnode_id_1"]
    plan_id = sub_plan_seed["plan_id_1"]
    await db_pool.execute(
        "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
        plan_id,
        vnode_id,
    )
    uid = await db_pool.fetchval("INSERT INTO users (tg_username) VALUES ('blast_radius_user') RETURNING id")
    await db_pool.execute(
        """
        INSERT INTO user_subs (user_id, sub_plan_id, is_active, is_limited, infinite_traffic, infinite_expire, uuid, b64_id)
        VALUES ($1, $2, true, false, true, true, '44444444-4444-4444-8444-444444444444', 'blast_radius_b64_token_1')
        """,
        uid,
        plan_id,
    )

    vnode_detail = (await client.get(f"/api/v1/private/nodes/protocols/{vnode_id}")).json()["node_protocol"]
    assert vnode_detail["active_subs_count"] == 1

    version_name = f"np{vnode_id}_v1.json_1700000000000.backup"
    fake_http = _mock_aiohttp(
        {
            "/node/config/read": (200, {"success": True, "content": '{"inbounds": []}', "path": "/etc/xray/v1.json"}),
            "/node/config/backups": (
                200,
                {
                    "success": True,
                    "path": "/etc/xray/v1.json",
                    "backups": [
                        {
                            "version_id": version_name,
                            "filename": version_name,
                            "created_at": "2026-12-22T10:00:00+00:00",
                            "size_bytes": 16,
                        }
                    ],
                },
            ),
            "/node/config/backup/read": (
                200,
                {
                    "success": True,
                    "version_id": version_name,
                    "path": "/etc/xray/v1.json",
                    "content": '{"inbounds": [{"port": 443}]}',
                },
            ),
            "/node/config/rollback": (
                200,
                {
                    "success": True,
                    "message": "Конфиг восстановлен",
                    "path": "/etc/xray/v1.json",
                    "config_link": "vless://restored-link",
                    "restored_version_id": version_name,
                },
            ),
        }
    )
    test_app.dependency_overrides[get_cmd_exec_aiohttp] = lambda: fake_http
    try:
        read_resp = await client.get("/api/v1/private/cmd_center/config_file/read", params={"node_proto_id": vnode_id})
        assert read_resp.status_code == 200
        assert read_resp.json()["active_subs_count"] == 1

        backups_resp = await client.get(
            "/api/v1/private/cmd_center/config_file/backups", params={"node_proto_id": vnode_id}
        )
        assert backups_resp.status_code == 200
        backups = backups_resp.json()["backups"]
        assert len(backups) == 1
        version_id = backups[0]["version_id"]

        b_read_resp = await client.get(
            f"/api/v1/private/cmd_center/config_file/backups/{version_id}", params={"node_proto_id": vnode_id}
        )
        assert b_read_resp.status_code == 200
        assert '"port": 443' in b_read_resp.json()["file_content"]

        rb_resp = await client.post(
            "/api/v1/private/cmd_center/config_file/rollback",
            json={"node_proto_id": vnode_id, "version_id": version_id},
        )
        assert rb_resp.status_code == 200
        rb_data = rb_resp.json()
        assert rb_data["success"] is True
        assert rb_data["sub_ready_link"] == "vless://restored-link"
        assert (
            await db_pool.fetchval("SELECT config_link FROM nodes_protocols WHERE id = $1", vnode_id)
            == "vless://restored-link"
        )
    finally:
        test_app.dependency_overrides.pop(get_cmd_exec_aiohttp, None)


@pytest.mark.asyncio
async def test_remote_execute_timeout_preserves_stdout_and_history(client, test_app, virtual_node_seed, db_pool):
    """H-01: при таймауте стриминговой команды node_client отдаёт 200 с timed_out=true и stdout; админка пишет историю."""
    await client.post(
        "/api/v1/private/whitelist/bulk/add", json={"commands": [{"command": "ping", "category": "network"}]}
    )
    fake_http = _mock_aiohttp(
        {
            "/node/execute": (
                200,
                {
                    "success": False,
                    "timed_out": True,
                    "message": "Команда превысила timeout (30s)",
                    "command": "ping 127.0.0.1",
                    "stdout": "PING 127.0.0.1: 56 data bytes\n64 bytes from 127.0.0.1\n",
                    "stderr": "",
                    "exit_code": -1,
                },
            )
        }
    )
    test_app.dependency_overrides[get_cmd_exec_aiohttp] = lambda: fake_http
    try:
        resp = await client.post(
            "/api/v1/private/cmd_center/remote_execute",
            json={
                "node_proto_id": virtual_node_seed["vnode_id_1"],
                "private_ip": "10.0.0.100",
                "api_port": 8100,
                "cmd": "ping 127.0.0.1",
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["success"] is False
        assert data["timed_out"] is True
        assert "64 bytes from 127.0.0.1" in data["stdout"]

        hist = await db_pool.fetchrow("SELECT * FROM remote_execute_history ORDER BY id DESC LIMIT 1")
        assert hist["status_code"] == 200
        assert hist["node_success"] is False
        assert "64 bytes from 127.0.0.1" in (hist["stdout"] or "")
    finally:
        test_app.dependency_overrides.pop(get_cmd_exec_aiohttp, None)
