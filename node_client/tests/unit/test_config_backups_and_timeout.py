"""Unit-тесты C-2 (бэкапы, чтение бэкапа и откат конфига через WBC) и H-01 (таймаут стриминговой команды)."""

import json

import httpx
import pytest
from fastapi import FastAPI

from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer, get_proto_cores_buffer
from node_client.api.router import main_router
from node_client.config import env as node_env


def _make_real_buffer(filepath: str) -> ConfigWriteBuffer:
    buffer = ConfigWriteBuffer()
    buffer.node_metadata[42] = {
        "filepath": filepath,
        "injectors": [],
        "config2json_script": json.loads,
        "json2config_script": lambda data: json.dumps(data, indent=2),
        "reload_command": None,
    }
    return buffer


@pytest.mark.asyncio
async def test_config_backups_list_read_and_rollback(tmp_path, monkeypatch):
    """C-2: /backups отдаёт метаданные, /backup/read читает версию для diff на фронте, /rollback откатывает через WBC."""
    cfg_file = tmp_path / "xray.json"
    cfg_file.write_text(json.dumps({"inbounds": [{"port": 443}]}), encoding="utf-8")
    backup_dir = tmp_path / "backups"
    monkeypatch.setattr(node_env, "backup_dir", str(backup_dir))

    app = FastAPI()
    app.include_router(main_router)
    app.dependency_overrides[get_proto_cores_buffer] = lambda: _make_real_buffer(str(cfg_file))

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        write_resp = await client.post(
            "/api/v1/server/node/config/write",
            json={
                "node_proto_id": 42,
                "path": str(cfg_file),
                "content": json.dumps({"inbounds": [{"port": 8443}]}),
                "tmp_link": "vless://u@h:{{inbounds___0___port}}#t",
                "transfer_users": False,
            },
        )
        assert write_resp.status_code == 200
        assert write_resp.json()["config_link"] == "vless://u@h:8443#t"

        list_resp = await client.post(
            "/api/v1/server/node/config/backups",
            json={"node_proto_id": 42, "path": str(cfg_file)},
        )
        assert list_resp.status_code == 200
        backups = list_resp.json()["backups"]
        assert len(backups) == 1
        assert set(backups[0].keys()) == {"version_id", "filename", "created_at", "size_bytes"}
        version_id = backups[0]["version_id"]

        read_resp = await client.post(
            "/api/v1/server/node/config/backup/read",
            json={"node_proto_id": 42, "path": str(cfg_file), "version_id": version_id, "exclude_users": True},
        )
        assert read_resp.status_code == 200
        assert json.loads(read_resp.json()["content"])["inbounds"][0]["port"] == 443

        rb_resp = await client.post(
            "/api/v1/server/node/config/rollback",
            json={
                "node_proto_id": 42,
                "path": str(cfg_file),
                "version_id": version_id,
                "tmp_link": "vless://u@h:{{inbounds___0___port}}#t",
                "transfer_users": False,
            },
        )
        assert rb_resp.status_code == 200
        rb_data = rb_resp.json()
        assert rb_data["success"] is True
        assert rb_data["config_link"] == "vless://u@h:443#t"
        assert json.loads(cfg_file.read_text(encoding="utf-8"))["inbounds"][0]["port"] == 443


@pytest.mark.asyncio
async def test_execute_streaming_command_timeout_returns_partial_stdout_200(monkeypatch, tmp_path):
    """H-01: блокирующая/стриминговая команда завершается по таймауту (200, timed_out=True) с возвратом stdout."""
    import tempfile

    monkeypatch.setattr(node_env, "command_timeout", 1)
    script = tempfile.NamedTemporaryFile("w", suffix=".py", prefix="s_", dir="/tmp", delete=False)
    try:
        script.write('import time\nprint("stream-line-1", flush=True)\ntime.sleep(10)\n')
        script.close()
        app = FastAPI()
        app.include_router(main_router)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.post(
                "/api/v1/server/node/execute",
                json={"command": f"python3 -u {script.name}"},
            )
            assert resp.status_code == 200
            data = resp.json()
            assert data["success"] is False
            assert data["timed_out"] is True
            assert data["exit_code"] == -1
            assert "stream-line-1" in data["stdout"]
    finally:
        import asyncio
        from pathlib import Path

        await asyncio.to_thread(Path(script.name).unlink, missing_ok=True)
