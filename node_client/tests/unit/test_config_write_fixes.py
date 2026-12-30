"""TDD-тесты #28 и #32 для POST /node/config/write: tmp_link=None, атомарная запись 0600, синхронизация буфера, 422 при битом cursor."""

import asyncio
import json
import stat
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi import FastAPI

from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer, get_proto_cores_buffer
from node_client.api.router import main_router
from node_client.config import env as node_env


def _make_buffer(filepath: str, cursor: str = "inbounds___0___settings___clients") -> ConfigWriteBuffer:
    buf = ConfigWriteBuffer()
    buf.node_metadata[77] = {
        "filepath": filepath,
        "injectors": [{"flatten_array_cursor": cursor, "extractor_script": lambda users: users}],
        "config2json_script": json.loads,
        "json2config_script": lambda data: json.dumps(data, indent=2),
        "reload_command": None,
    }
    buf.buffer_storage[77] = {"u-1": {"user_uuid": "u-1"}}
    buf.operation_revisions[77] = {"1": 1}
    return buf


def _make_app(buf: ConfigWriteBuffer) -> FastAPI:
    app = FastAPI()
    app.include_router(main_router)
    app.dependency_overrides[get_proto_cores_buffer] = lambda: buf
    return app


@pytest.mark.asyncio
@pytest.mark.parametrize("tmp_link", [None, ""])
async def test_write_config_accepts_null_or_empty_tmp_link(tmp_path, monkeypatch, tmp_link):
    """#28: POST /node/config/write принимает tmp_link=None/'' и возвращает config_link=None."""
    cfg_file = tmp_path / "xray.json"
    await asyncio.to_thread(cfg_file.write_text, json.dumps({"inbounds": [{"settings": {"clients": []}}]}))
    monkeypatch.setattr(node_env, "backup_dir", str(tmp_path / "backups"))

    buf = _make_buffer(str(cfg_file))
    transport = httpx.ASGITransport(app=_make_app(buf))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/server/node/config/write",
            json={
                "node_proto_id": 77,
                "path": str(cfg_file),
                "content": json.dumps({"inbounds": [{"settings": {"clients": []}}]}),
                "tmp_link": tmp_link,
                "transfer_users": False,
            },
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["config_link"] is None


@pytest.mark.asyncio
async def test_write_config_atomic_0600_and_syncs_buffer_when_transfer_users_false(tmp_path, monkeypatch):
    """#32: write_config пишет атомарно с правами 0600 и при transfer_users=False очищает buffer_storage и .state.json."""
    cfg_file = tmp_path / "xray.json"
    await asyncio.to_thread(
        cfg_file.write_text,
        json.dumps({"inbounds": [{"settings": {"clients": [{"id": "u-1"}]}}]}),
    )
    monkeypatch.setattr(node_env, "backup_dir", str(tmp_path / "backups"))

    buf = _make_buffer(str(cfg_file))
    atomic_calls: list[str] = []
    real_atomic = ConfigWriteBuffer._write_config_atomic

    async def spy_atomic(filepath: str, data: bytes):
        atomic_calls.append(filepath)
        return await real_atomic(filepath, data)

    transport = httpx.ASGITransport(app=_make_app(buf))
    with patch.object(ConfigWriteBuffer, "_write_config_atomic", side_effect=spy_atomic):
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/server/node/config/write",
                json={
                    "node_proto_id": 77,
                    "path": str(cfg_file),
                    "content": json.dumps({"inbounds": [{"settings": {"clients": []}}]}),
                    "tmp_link": None,
                    "transfer_users": False,
                },
            )

    assert resp.status_code == 200
    assert str(cfg_file) in atomic_calls
    cfg_mode = stat.S_IMODE((await asyncio.to_thread(cfg_file.stat)).st_mode)
    assert cfg_mode == 0o600
    assert buf.buffer_storage[77] == {}
    state_file = Path(f"{cfg_file}.state.json")
    assert json.loads(await asyncio.to_thread(state_file.read_text))["users"] == []


@pytest.mark.asyncio
async def test_write_config_missing_cursor_with_transfer_users_returns_422_json(tmp_path, monkeypatch):
    """#32: при transfer_users=True и отсутствующем cursor возвращается 422 JSON, а не 500."""
    cfg_file = tmp_path / "xray.json"
    await asyncio.to_thread(cfg_file.write_text, json.dumps({"inbounds": []}))
    monkeypatch.setattr(node_env, "backup_dir", str(tmp_path / "backups"))

    buf = _make_buffer(str(cfg_file), cursor="inbounds___0___settings___clients")
    transport = httpx.ASGITransport(app=_make_app(buf))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/api/v1/server/node/config/write",
            json={
                "node_proto_id": 77,
                "path": str(cfg_file),
                "content": json.dumps({"inbounds": []}),
                "tmp_link": None,
                "transfer_users": True,
            },
        )
    assert resp.status_code == 422
    assert resp.json()["success"] is False
