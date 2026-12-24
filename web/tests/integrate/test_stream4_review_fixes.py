"""Интеграционные TDD-тесты для всех исправлений Stream 4 (#6, #7, #16, #25, #26, #27, #28, #31, #32, #35)."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import httpx
import jwt
import pytest
from aiohttp import ContentTypeError
from yarl import URL

from web.config_dir.config import env
from web.data.postgres import PgSql
from web.main import app as prod_app
from web.tests.conftest import FakeAiohttpSession


def _expired_access_token(sub: str, session_id: str) -> str:
    past = datetime.now(UTC) - timedelta(hours=1)
    payload = {
        "sub": sub,
        "s_id": session_id,
        "iat": int(past.timestamp()) - 100,
        "exp": int(past.timestamp()),
    }
    return jwt.encode(payload, env.JWTs.private_key, algorithm=env.JWTs.algorithm)


# ========== #7 SSRF в remote_execute и управлении нодами ==========


@pytest.mark.asyncio
async def test_remote_execute_ignores_body_ip_port_and_uses_db(client, virtual_node_seed, db_pool, flush_redis):
    """#7: remote_execute резолвит private_ip и api_port из БД по node_proto_id, игнорируя подменённые поля тела."""
    vnode_id = virtual_node_seed["vnode_id_1"]
    async with db_pool.acquire() as conn:
        await conn.execute("INSERT INTO whitelist_commands (command, is_active) VALUES ('uptime', true)")

    session = FakeAiohttpSession(
        json_data={
            "success": True,
            "stdout": "up 10 days",
            "stderr": "",
            "exit_code": 0,
            "timed_out": False,
            "message": None,
        }
    )
    client.app.state.cmd_center_aiohttp = session

    resp = await client.post(
        "/api/v1/private/cmd_center/remote_execute",
        json={
            "node_proto_id": vnode_id,
            "private_ip": "169.254.169.254",
            "api_port": 80,
            "cmd": "uptime",
        },
    )

    assert resp.status_code == 200
    assert len(session.calls) == 1
    assert session.calls[0][1] == "http://10.0.0.100:8100/api/v1/server/node/execute"

    async with db_pool.acquire() as conn:
        row = await conn.fetchrow("SELECT node_proto_id, private_ip, api_port FROM remote_execute_history LIMIT 1")
    assert row["node_proto_id"] == vnode_id
    assert row["private_ip"] == "10.0.0.100"
    assert row["api_port"] == 8100


@pytest.mark.asyncio
async def test_remote_execute_rejects_node_outside_private_network(client, virtual_node_seed, db_pool, flush_redis):
    """#7: если в БД у ноды IP вне NODES_PRIVATE_NETWORK, remote_execute отказывает с 400."""
    vnode_id = virtual_node_seed["vnode_id_1"]
    node_id = virtual_node_seed["node_id_1"]
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE nodes SET private_ip = '8.8.8.8' WHERE id = $1", node_id)

    session = FakeAiohttpSession()
    client.app.state.cmd_center_aiohttp = session

    resp = await client.post(
        "/api/v1/private/cmd_center/remote_execute",
        json={"node_proto_id": vnode_id, "cmd": "uptime"},
    )
    assert resp.status_code == 400
    assert not session.calls


@pytest.mark.asyncio
async def test_node_create_and_update_reject_ssrf_private_ip(client, physical_node_seed):
    """#7: создание и обновление физической ноды отклоняют loopback и внешние адреса."""
    r1 = await client.post(
        "/api/v1/private/nodes/create",
        json={"ip": "203.0.113.10", "private_ip": "127.0.0.1", "api_port": 8100, "title": "BadNode"},
    )
    assert r1.status_code == 422

    r2 = await client.put(
        f"/api/v1/private/nodes/update/{physical_node_seed['node_id_1']}",
        json={"private_ip": "169.254.169.254"},
    )
    assert r2.status_code == 422


# ========== #6 Передача X-Node-Secret в ClientSession (lifespan) ==========


@pytest.mark.asyncio
async def test_node_client_secret_header_configured_in_lifespan(monkeypatch):
    """#6: при непустом NODE_CLIENT_SECRET заголовок X-Node-Secret зашивается в cmd_center_aiohttp в lifespan."""
    from fastapi import FastAPI

    from web.main import lifespan

    monkeypatch.setattr(env, "node_client_secret", "shared-secret-42")
    app1 = FastAPI()
    async with lifespan(app1):
        assert app1.state.cmd_center_aiohttp.headers.get("X-Node-Secret") == "shared-secret-42"

    monkeypatch.setattr(env, "node_client_secret", "")
    app2 = FastAPI()
    async with lifespan(app2):
        assert "X-Node-Secret" not in app2.state.cmd_center_aiohttp.headers


# ========== #16 Безопасный парсинг не-JSON ошибки в push_reinit ==========


@pytest.mark.asyncio
async def test_reinit_handles_non_json_node_client_error(client, virtual_node_seed):
    """#16: если node_client вернул не-JSON (ContentTypeError), reinit не падает с 500, а отдаёт 502."""

    class NonJsonSession:
        @asynccontextmanager
        async def post(self, url, **kwargs):
            resp = AsyncMock()
            resp.status = 500
            resp.json.side_effect = ContentTypeError(
                request_info=AsyncMock(real_url=URL(url)),
                history=(),
                message="Attempt to decode JSON with unexpected mimetype: text/plain",
            )
            resp.text = AsyncMock(return_value="Internal Server Error")
            yield resp

    client.app.state.cmd_center_aiohttp = NonJsonSession()
    resp = await client.post(f"/api/v1/private/nodes/{virtual_node_seed['node_id_1']}/reinit", json={})
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail["success"] is False
    assert detail["node_client_status"] == 500
    assert "Internal Server Error" in detail["node_client_response"]["message"]


# ========== #25 Отсутствующий refresh_token при истёкшем access_token -> 401 (не 500 TypeError) ==========


@pytest.mark.asyncio
async def test_expired_access_token_without_refresh_cookie_returns_401(db_pool, db_seed):
    """#25: просроченный access_token без refresh_token не вызывает TypeError 500, а возвращает 401."""
    prod_app.state.pg_pool = db_pool
    try:
        expired_at = _expired_access_token(str(db_seed["admin_id"]), "sess-missing-rt")
        transport = httpx.ASGITransport(app=prod_app, client=("8.8.8.8", 5555))
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
            resp = await ac.get(
                "/api/v1/private/nodes/all?limit=10&offset=0",
                cookies={"access_token": expired_at},
            )
        assert resp.status_code == 401
    finally:
        if hasattr(prod_app.state, "pg_pool"):
            delattr(prod_app.state, "pg_pool")


# ========== #26 Отсутствие утечки секретов в логи update_node_protocol_api ==========


@pytest.mark.asyncio
async def test_update_node_protocol_does_not_log_secrets(client, virtual_node_seed, monkeypatch):
    """#26: update_node_protocol_api не логирует значения constant_node_data_obj."""
    logged_messages: list[str] = []
    monkeypatch.setattr(
        "web.api.nodes.nodes_protocols.log_event",
        lambda msg, **kwargs: logged_messages.append(msg),
    )

    secret_val = "SUPER_SECRET_REALITY_PRIVATE_KEY_999"
    resp = await client.put(
        f"/api/v1/private/nodes/protocols/{virtual_node_seed['vnode_id_1']}",
        json={"constant_node_data_obj": {"private_key": secret_val}},
    )
    assert resp.status_code == 200
    assert all(secret_val not in msg for msg in logged_messages)
    assert any("constant_node_data_obj" in msg for msg in logged_messages)


# ========== #27 CORS OPTIONS preflight на /private/* без авторизации ==========


@pytest.mark.asyncio
async def test_cors_options_preflight_on_private_endpoint_returns_200():
    """#27: OPTIONS preflight на /api/v1/private/* сначала обрабатывается CORSMiddleware и возвращает 200."""
    transport = httpx.ASGITransport(app=prod_app, client=("8.8.8.8", 5555))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        resp = await ac.options(
            "/api/v1/private/nodes/all",
            headers={
                "Origin": env.domain,
                "Access-Control-Request-Method": "GET",
            },
        )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == env.domain


# ========== #28 config_file/write при url_tmp IS NULL ==========


@pytest.mark.asyncio
async def test_config_file_write_allows_null_url_tmp(client, virtual_node_seed, db_pool):
    """#28: при url_tmp IS NULL config_file/write допускает sub_ready_link=None без ошибки."""
    vnode_id = virtual_node_seed["vnode_id_1"]
    tmp_id = virtual_node_seed["tmp_id"]
    async with db_pool.acquire() as conn:
        await conn.execute("UPDATE proto_templates SET url_tmp = NULL WHERE id = $1", tmp_id)

    session = FakeAiohttpSession(json_data={"success": True, "config_link": None})
    client.app.state.cmd_center_aiohttp = session

    resp = await client.put(
        "/api/v1/private/cmd_center/config_file/write",
        json={"node_proto_id": vnode_id, "file_content": '{"inbounds": []}'},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["sub_ready_link"] is None
    assert session.calls[0][2]["tmp_link"] is None


# ========== #31 Полный reinit ([]) после удаления виртуальной ноды ==========


@pytest.mark.asyncio
async def test_reinit_empty_list_unloads_deleted_vnode(client, virtual_node_seed, db_pool):
    """#31: после удаления vnode полный reinit с [] возвращает 200 и /startup не содержит удалённую ноду."""
    node_id = virtual_node_seed["node_id_1"]
    vnode_id = virtual_node_seed["vnode_id_1"]
    async with db_pool.acquire() as conn:
        await conn.execute("DELETE FROM nodes_protocols WHERE id = $1", vnode_id)

    session = FakeAiohttpSession(json_data={"success": True, "registered": [], "removed": [vnode_id]})
    client.app.state.cmd_center_aiohttp = session

    resp = await client.post(f"/api/v1/private/nodes/{node_id}/reinit", json={"node_proto_ids": []})
    assert resp.status_code == 200
    assert resp.json()["removed"] == [vnode_id]
    assert session.calls[0][2] == {"node_proto_ids": []}

    # /startup с пустым списком возвращает пустой nodes без удалённой ноды
    transport = httpx.ASGITransport(app=client.app, client=("10.0.0.100", 5555))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as agent:
        startup = await agent.post("/api/v1/server/nodes/Test Physical Node 1/startup", json={"node_proto_ids": []})
    assert startup.status_code == 200
    assert all(n["node_proto_id"] != vnode_id for n in startup.json()["nodes"])


# ========== #32 Сбой ARQ/Redis после коммита транзакции не отдаёт 500 ==========


@pytest.mark.asyncio
async def test_arq_failure_after_commit_returns_200(client, virtual_node_seed, sub_plan_seed, db_pool):
    """#32: при сбое arq.enqueue_job после коммита users_api и sub_plans_api возвращают 200 (доставка через outbox)."""
    plan_id = sub_plan_seed["plan_id_1"]
    vnode_id = virtual_node_seed["vnode_id_1"]
    async with db_pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO vnodes_sub_plans (sub_plan_id, node_proto_id) VALUES ($1, $2) ON CONFLICT DO NOTHING",
            plan_id,
            vnode_id,
        )

    broken_arq = AsyncMock()
    broken_arq.enqueue_job.side_effect = ConnectionError("Redis down")
    client.app.state.arq_pool = broken_arq

    # 1. users/bulk/add с назначением тарифа (пишет outbox + вызывает ARQ)
    r_add = await client.post(
        "/api/v1/private/users/bulk/add",
        json={"users": [{"tg_username": "outbox_user_1"}], "sub_plan_id": plan_id, "ttl_days": 30},
    )
    assert r_add.status_code == 200
    assert r_add.json()["success"] is True
    assert r_add.json()["arq_job_ids"] is None
    user_id = r_add.json()["users"][0]["id"]

    # 2. users/bulk/update (deactivate)
    r_upd = await client.put(
        "/api/v1/private/users/bulk/update",
        json={"user_ids": [user_id], "action": "deactivate"},
    )
    assert r_upd.status_code == 200
    assert r_upd.json()["arq_job_ids"] is None

    # 3. subscriptions/plans/{plan_id}/locations (remove vnode)
    r_loc = await client.put(
        f"/api/v1/private/subscriptions/plans/{plan_id}/locations",
        json={"add_vnodes": [], "remove_vnodes": [vnode_id]},
    )
    assert r_loc.status_code == 200
    assert r_loc.json()["detach_job_id"] is None


# ========== #35 User-Agent 500 символов при логине + sentinel в update_node_protocol + 400 ==========


@pytest.mark.asyncio
async def test_login_with_500_char_user_agent_succeeds(client, db_seed):
    """#35: User-Agent длиной 500 символов обрезается и не роняет /public/admins/login с 500."""
    resp = await client.post(
        "/api/v1/public/admins/login",
        json={"login": db_seed["admin_login"], "passw": db_seed["admin_pass"]},
        headers={"User-Agent": "Mozilla/5.0 " + "X" * 500},
    )
    assert resp.status_code == 200
    assert resp.json()["success"] is True


@pytest.mark.asyncio
async def test_update_node_protocol_direct_call_does_not_wipe_fields(db_pool, virtual_node_seed):
    """#35: прямой вызов update_node_protocol(np_id, title=...) не затирает sub_node_address и reload_core_command в NULL."""
    vnode_id = virtual_node_seed["vnode_id_1"]
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE nodes_protocols SET sub_node_address = 'keep.example.com', reload_core_command = 'systemctl reload xray' WHERE id = $1",
            vnode_id,
        )
        db = PgSql(conn)
        status, _ = await db.nodes_protocols.update_node_protocol(np_id=vnode_id, title="Only Title Changed")
        assert status == 200

        row = await conn.fetchrow(
            "SELECT title, sub_node_address, reload_core_command FROM nodes_protocols WHERE id = $1",
            vnode_id,
        )
    assert row["title"] == "Only Title Changed"
    assert row["sub_node_address"] == "keep.example.com"
    assert row["reload_core_command"] == "systemctl reload xray"


@pytest.mark.asyncio
async def test_update_node_protocol_api_handles_400(client, virtual_node_seed, monkeypatch):
    """#35: update_node_protocol_api корректно возвращает HTTP 400, если SQL-метод вернул 400."""

    async def fake_update(self, **kwargs):
        return 400, "Некорректные поля"

    monkeypatch.setattr(
        "web.data.sql_queries.nodes_protocols_sql.NodesProtocolsQueries.update_node_protocol", fake_update
    )

    resp = await client.put(
        f"/api/v1/private/nodes/protocols/{virtual_node_seed['vnode_id_1']}",
        json={"title": "Test"},
    )
    assert resp.status_code == 400
    assert resp.json()["detail"]["message"] == "Некорректные поля"
