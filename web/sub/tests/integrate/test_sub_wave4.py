"""Интеграционные тесты Волны 4 для сервиса sub: C-1 (country_code флаг + лимит 30 символов) и B-18 (hide_config_settings)."""

import base64
from urllib.parse import unquote, urlsplit

import httpx
import pytest
from fastapi import FastAPI

from web.sub.api.sub_api import router

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def sub_client(db_pool, sub_api_seed, template_runtime):
    app = FastAPI()
    app.include_router(router)
    app.state.pg_pool = db_pool
    app.state.template_client = template_runtime[1]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


async def test_sub_country_flag_and_30_char_title_limit(sub_client, db_pool, sub_api_seed):
    """C-1: country_code преобразуется в эмодзи-флаг (дефолт 🌐), формат '{flag}:{title[:28]}' без запекания в БД."""
    b64_id = sub_api_seed["active_user"]["b64_id"]
    vnode_10 = sub_api_seed["vnode_id_10"]
    node_id = await db_pool.fetchval("SELECT node_id FROM nodes_protocols WHERE id = $1", vnode_10)

    long_title = "A" * 30
    await db_pool.execute("UPDATE nodes SET country_code = 'DE' WHERE id = $1", node_id)
    await db_pool.execute("UPDATE nodes_protocols SET title = $1 WHERE id = $2", long_title, vnode_10)

    resp = await sub_client.get(f"/api/v1/public/sub/{b64_id}")
    assert resp.status_code == 200
    links = base64.b64decode(resp.content).decode().splitlines()
    fragments = [unquote(urlsplit(link).fragment) for link in links]
    expected_de = f"🇩🇪:{'A' * 28}"
    assert expected_de in fragments

    # При NULL country_code используется дефолт 🌐
    await db_pool.execute("UPDATE nodes SET country_code = NULL WHERE id = $1", node_id)
    resp_default = await sub_client.get(f"/api/v1/public/sub/{b64_id}")
    links_default = base64.b64decode(resp_default.content).decode().splitlines()
    fragments_default = [unquote(urlsplit(link).fragment) for link in links_default]
    assert f"🌐:{'A' * 28}" in fragments_default


async def test_sub_hide_config_settings_header_and_meta(sub_client, db_pool, sub_api_seed):
    """B-18: hide_config_settings=true добавляет заголовок hide-settings: 1 и флаг в /meta, не ломая ?format=conf."""
    b64_id = sub_api_seed["active_user"]["b64_id"]
    plan_id = sub_api_seed["plan_id"]

    # По умолчанию false -> заголовок hide-settings: 0
    meta_before = (await sub_client.get(f"/api/v1/public/sub/{b64_id}/meta")).json()
    assert meta_before["hide_config_settings"] is False
    resp_before = await sub_client.get(f"/api/v1/public/sub/{b64_id}")
    assert resp_before.headers.get("hide-settings") == "0"

    # Включаем hide_config_settings
    await db_pool.execute("UPDATE sub_plans SET hide_config_settings = true WHERE id = $1", plan_id)
    meta_after = (await sub_client.get(f"/api/v1/public/sub/{b64_id}/meta")).json()
    assert meta_after["hide_config_settings"] is True

    resp_after = await sub_client.get(f"/api/v1/public/sub/{b64_id}")
    assert resp_after.status_code == 200
    assert resp_after.headers.get("hide-settings") == "1"

    # ?format=conf не блокируется
    conf_resp = await sub_client.get(f"/api/v1/public/sub/{b64_id}?format=conf")
    assert conf_resp.status_code == 200
