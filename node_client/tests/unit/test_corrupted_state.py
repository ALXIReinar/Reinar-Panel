"""TDD-тесты #13: битый или пустой .state.json не должен обнулять буфер и стирать пользователей из конфига ядра."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from node_client.api import main_router
from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer, get_proto_cores_buffer
from node_client.config import AuditModes
from node_client.config import env as node_env
from node_client.exceptions import NodeStateCorruptedError
from node_client.main import node_state_corrupted_handler
from node_client.tests.utils.test_data_factory import create_vnode_item_with_config


def _write_core_with_client(filepath: str) -> None:
    cfg = json.loads(Path(filepath).read_text(encoding="utf-8"))
    cfg["inbounds"][0]["settings"]["clients"] = [{"id": "keep-me-uuid", "email": "keep@example.com"}]
    Path(filepath).write_text(json.dumps(cfg), encoding="utf-8")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_state", ["", "{broken json", "[]", '{"users": "not-a-list"}'])
async def test_corrupted_state_blocks_mutations_and_preserves_core_config(tmp_path, bad_state):
    """Битый/пустой .state.json помечает ноду битой: мутации отклоняются, конфиг ядра не перезаписывается."""
    item = create_vnode_item_with_config(tmp_path, 10)
    _write_core_with_client(item["filepath"])
    await asyncio.to_thread(Path(item["filepath"] + ".state.json").write_text, bad_state, encoding="utf-8")

    buf = ConfigWriteBuffer(max_batch=1, timeout=0.05)
    try:
        await buf.register_node(item)
        assert 10 in buf.corrupted_nodes

        user = {"user_uuid": "new-uuid", "user_sub_id": 1}
        with pytest.raises(NodeStateCorruptedError):
            await buf.add_user(10, user)
        with pytest.raises(NodeStateCorruptedError):
            await buf.delete_user(10, user)
        with pytest.raises(NodeStateCorruptedError):
            await buf.bulk_action(10, [user], "add")
        with pytest.raises(NodeStateCorruptedError):
            await buf.accept_versioned_users(10, [user], "add", {"1": 1})

        # Даже прямой вызов _write_node_to_disk не должен стереть пользователей ядра
        await buf._write_node_to_disk(10)
        raw_disk = await asyncio.to_thread(Path(item["filepath"]).read_text, encoding="utf-8")
        disk_clients = json.loads(raw_disk)["inbounds"][0]["settings"]["clients"]
        assert disk_clients == [{"id": "keep-me-uuid", "email": "keep@example.com"}]
    finally:
        await buf.stop()


@pytest.mark.asyncio
async def test_corrupted_state_http_bulk_action_returns_503(tmp_path):
    """HTTP PUT /proto_core/user/bulk/action для ноды с битым .state.json возвращает 503."""
    item = create_vnode_item_with_config(tmp_path, 11)
    _write_core_with_client(item["filepath"])
    await asyncio.to_thread(Path(item["filepath"] + ".state.json").write_text, "", encoding="utf-8")

    buf = ConfigWriteBuffer(max_batch=1, timeout=0.05)
    try:
        await buf.register_node(item)
        app = FastAPI()
        app.include_router(main_router)
        app.add_exception_handler(NodeStateCorruptedError, node_state_corrupted_handler)
        app.dependency_overrides[get_proto_cores_buffer] = lambda: buf

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            resp = await client.put(
                "/api/v1/server/proto_core/user/bulk/action",
                json={
                    "node_proto_id": 11,
                    "action": "add",
                    "users": [{"user_uuid": "new-uuid", "user_sub_id": 1}],
                    "revisions": {"1": 1},
                },
            )
            assert resp.status_code == 503
            assert resp.json()["success"] is False
    finally:
        await buf.stop()


@pytest.mark.asyncio
async def test_corrupted_state_fails_strict_audit(tmp_path, monkeypatch):
    """В AUDIT_MODE=strict битый .state.json роняет аудит с ValueError."""
    monkeypatch.setattr(node_env, "audit_mode", AuditModes.strict)
    item = create_vnode_item_with_config(tmp_path, 12)
    await asyncio.to_thread(Path(item["filepath"] + ".state.json").write_text, "{corrupt", encoding="utf-8")

    buf = ConfigWriteBuffer(max_batch=1, timeout=0.05)
    try:
        with pytest.raises(ValueError):
            await buf.register_node(item)
    finally:
        await buf.stop()
