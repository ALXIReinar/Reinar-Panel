"""
Интеграционные тесты для API proto_core/user/bulk/action

Тестируем:
- HTTP endpoint /user/bulk/action
- Тонкий payload (node_proto_id, users, action, core_port, custom_params)
- Обратную совместимость (extra="ignore" для старых полей)
- Валидацию Pydantic схем и конвертацию action ("add", "delete", 1, 2)
- Взаимодействие с ConfigWriteBuffer
- Hot-reload через api_bulk_add_user_script / api_bulk_delete_user_script
- Ответ 428 при незарегистрированной ноде
"""

import asyncio
import json
import time
from importlib import import_module
from pathlib import Path
from threading import get_ident
from unittest.mock import AsyncMock, MagicMock, patch

import grpc
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from node_client.api import main_router
from node_client.api.proto_core.write_behind_caching_file import ConfigWriteBuffer, get_proto_cores_buffer
from node_client.config import env
from node_client.exceptions import NodeNotRegisteredError
from node_client.main import node_not_registered_handler
from node_client.tests.utils.test_data_factory import create_test_user, create_vnode_item_with_config
from template_runner.runtime.compiler import TemplateCompiler

# ========== Fixtures ==========


@pytest.fixture
def mock_buffer():
    """Мокированный ConfigWriteBuffer"""
    buffer_mock = AsyncMock()
    buffer_mock.config_lock = MagicMock(side_effect=lambda _: asyncio.Lock())
    buffer_mock.operation_revisions = {}
    buffer_mock.bulk_action = AsyncMock(return_value=(True, "Действие выполнено"))
    buffer_mock.get_metadata = MagicMock(
        return_value={
            'api_bulk_add_user_script': None,
            'api_bulk_delete_user_script': None,
            'reload_command': None,
        }
    )
    return buffer_mock


@pytest.fixture
async def client(mock_buffer):
    """HTTP клиент для тестирования API"""
    app = FastAPI()
    app.include_router(main_router)
    app.add_exception_handler(NodeNotRegisteredError, node_not_registered_handler)

    def get_mock_buffer():
        return mock_buffer

    app.dependency_overrides[get_proto_cores_buffer] = get_mock_buffer

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        ac.app = app
        yield ac


def create_bulk_action_payload(**overrides):
    """Создаёт валидный тонкий payload для /user/bulk/action"""
    payload = {
        "node_proto_id": 1,
        "users": [dict(create_test_user(email="test@test.com"), user_sub_id="1")],
        "core_port": None,
        "custom_params": None,
        "action": "add",
    }
    payload.update(overrides)
    return payload


async def test_delayed_add_cannot_undo_delete_even_after_restart(client, tmp_path):
    """Поздний add после принятого delete не меняет ни ядро, ни конфиг после восстановления буфера."""
    item = create_vnode_item_with_config(tmp_path, 1)
    buffer = ConfigWriteBuffer(timeout=30)
    await buffer.register_node(item)
    client.app.dependency_overrides[get_proto_cores_buffer] = lambda: buffer
    url = "/api/v1/server/proto_core/user/bulk/action"
    payload = create_bulk_action_payload(core_port=10085)
    added = await client.put(url, json=dict(payload, revisions={"1": 1}))
    assert added.status_code == 200
    await buffer.stop()
    config = await asyncio.to_thread(Path(item["filepath"]).read_bytes)
    assert len(json.loads(config)["inbounds"][0]["settings"]["clients"]) == 1

    buffer = ConfigWriteBuffer(timeout=30)
    await buffer.register_node(item)
    deleted = await client.put(url, json=dict(payload, action="delete", revisions={"1": 3}))
    assert deleted.status_code == 200
    await buffer.stop()

    buffer = ConfigWriteBuffer(timeout=30)
    await buffer.register_node(item)
    add_script = AsyncMock(return_value={"success": 1, "failed": 0})
    buffer.get_metadata(1)["api_bulk_add_user_script"] = add_script
    try:
        late = await client.put(url, json=dict(payload, revisions={"1": 2}))
        assert late.status_code == 200
        add_script.assert_not_called()
    finally:
        await buffer.stop()
    config = await asyncio.to_thread(Path(item["filepath"]).read_bytes)
    assert json.loads(config)["inbounds"][0]["settings"]["clients"] == []


async def test_concurrent_older_request_waits_and_skips_hot_reload(client, tmp_path):
    """Пока delete выполняется в ядре, старый add не может пройти проверку и обогнать его."""
    item = create_vnode_item_with_config(tmp_path, 1)
    buffer = ConfigWriteBuffer(timeout=30)
    await buffer.register_node(item)
    client.app.dependency_overrides[get_proto_cores_buffer] = lambda: buffer
    url = "/api/v1/server/proto_core/user/bulk/action"
    payload = create_bulk_action_payload(core_port=10085)
    deleting = asyncio.Event()
    release = asyncio.Event()

    async def delete_from_core(*_):
        deleting.set()
        await release.wait()
        return {"success": 1, "failed": 0}

    add_to_core = AsyncMock(return_value={"success": 1, "failed": 0})
    buffer.get_metadata(1).update(api_bulk_delete_user_script=delete_from_core, api_bulk_add_user_script=add_to_core)
    delete = asyncio.create_task(client.put(url, json=dict(payload, action="delete", revisions={"1": 2})))
    add = None
    try:
        await asyncio.wait_for(deleting.wait(), timeout=2)
        add = asyncio.create_task(client.put(url, json=dict(payload, revisions={"1": 1})))
        done, _ = await asyncio.wait([add], timeout=0.05)
        assert not done
    finally:
        release.set()
        responses = await asyncio.gather(delete, *([add] if add is not None else []))
        await buffer.stop()

    assert [response.status_code for response in responses] == [200, 200]
    add_to_core.assert_not_called()
    config = await asyncio.to_thread(Path(item["filepath"]).read_bytes)
    assert json.loads(config)["inbounds"][0]["settings"]["clients"] == []


async def test_restart_replays_accepted_revision_missing_from_core_config(client, tmp_path):
    """После ACK и остановки до записи в конфиг новый воркер доводит сохранённое изменение."""
    item = create_vnode_item_with_config(tmp_path, 1)
    buffer = ConfigWriteBuffer(timeout=30)
    await buffer.register_node(item)
    client.app.dependency_overrides[get_proto_cores_buffer] = lambda: buffer
    url = "/api/v1/server/proto_core/user/bulk/action"
    payload = create_bulk_action_payload()

    try:
        response = await client.put(url, json=dict(payload, revisions={"1": 1}))
        assert response.status_code == 200
    finally:
        worker = buffer.worker_tasks[1]
        worker.cancel()
        await asyncio.gather(worker, return_exceptions=True)
    filepath = Path(item["filepath"])
    config = await asyncio.to_thread(filepath.read_bytes)
    assert json.loads(config)["inbounds"][0]["settings"]["clients"] == []

    restarted = ConfigWriteBuffer(timeout=30)
    await restarted.register_node(item)
    await restarted.stop()

    config = await asyncio.to_thread(filepath.read_bytes)
    [saved] = json.loads(config)["inbounds"][0]["settings"]["clients"]
    assert saved["id"] == payload["users"][0]["user_uuid"]


@pytest.fixture
def slow_grpc_core(monkeypatch):
    """Транспорт RPC, которому для ответа нужно больше отведённого времени."""
    calls = []

    class DeadlineExceeded(grpc.RpcError):
        def result(self):
            raise self

    def unary_unary(method, request_serializer=None, response_deserializer=None, _registered_method=False):
        def rpc(request, timeout=None, **kwargs):
            calls.append((timeout, get_ident()))
            if timeout is not None:
                time.sleep(timeout)
                raise DeadlineExceeded("DEADLINE_EXCEEDED")
            return response_deserializer(b"")

        return MagicMock(side_effect=rpc, with_call=lambda *args, **kwargs: (rpc(*args, **kwargs), None))

    channel = MagicMock(spec=grpc.Channel)
    channel.unary_unary.side_effect = unary_unary
    for client_name in ("XrayClient", "SingboxClient"):
        monkeypatch.setattr(
            import_module(f"xtlsapi.client.{client_name}"), "grpc_insecure_channel", lambda target: channel
        )
    return 12345, calls


def compile_seed_script(title, field, function):
    seed = Path(__file__).resolve().parents[3] / "web/db/seed_data.json"
    templates = json.loads(seed.read_text(encoding="utf-8"))["proto_templates"]
    template = next(item for item in templates if item["title"] == title)
    return TemplateCompiler.get_compiled_func(template[field], function, template["proto_python_lib"])


@pytest.mark.asyncio
@pytest.mark.parametrize("title", ["xray-vless-reality-tcp", "singbox-vless-reality-tcp"])
async def test_metrics_grpc_deadline_uses_cli(client, mock_buffer, slow_grpc_core, monkeypatch, title):
    port, calls = slow_grpc_core
    monkeypatch.setattr(env, "command_timeout", 0.15)
    mock_buffer.get_metadata.return_value = {
        "api_metrics_script": compile_seed_script(title, "api_metrics_script", "get_metrics"),
        "metrics_command": "echo fallback {}",
        "metrics_parser_code": lambda raw, users, state: {},
    }
    mock_buffer.buffer_storage = {}
    mock_buffer.local_state = {}
    mock_buffer.metrics_locks = {}
    mock_buffer.metrics_pending = {}

    response = await client.post("/api/v1/server/node/metrics/v2", json={"node_proto_id": 1, "metrics_port": port})

    assert response.status_code == 200
    assert response.json()["source"] == "cli"
    assert "DEADLINE_EXCEEDED" in response.json()["fallback_reason"]
    assert len(calls) == 1
    deadline, grpc_thread = calls[0]
    assert 0 < deadline < 1
    assert grpc_thread != get_ident()


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["add", "delete"])
async def test_bulk_grpc_deadline_spares_remaining_calls_and_queues_users(
    client, mock_buffer, slow_grpc_core, monkeypatch, action
):
    port, calls = slow_grpc_core
    monkeypatch.setattr(env, "command_timeout", 0.15)
    field = f"api_bulk_{action}_user_script"
    mock_buffer.get_metadata.return_value[field] = compile_seed_script(
        "xray-vless-reality-tcp", field, f"bulk_{action}_users"
    )
    users = [dict(create_test_user(), user_sub_id=str(index)) for index in (1, 2)]
    payload = create_bulk_action_payload(core_port=port, users=users, action=action)

    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)

    assert response.status_code == 200
    assert response.json()["hot_reload"] is False
    assert len(calls) == 1
    deadline, grpc_thread = calls[0]
    assert 0 < deadline < 1
    assert grpc_thread != get_ident()
    assert len(mock_buffer.bulk_action.call_args.kwargs["users"]) == 2


# ========== Тесты для параметра action ==========


@pytest.mark.asyncio
async def test_action_as_string_add(client, mock_buffer):
    """Тест: action='add' (строка)"""
    payload = create_bulk_action_payload(action="add")
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    mock_buffer.bulk_action.assert_called_once()
    assert mock_buffer.bulk_action.call_args.kwargs["action"] == "add"


@pytest.mark.asyncio
async def test_action_as_string_delete(client, mock_buffer):
    """Тест: action='delete' (строка)"""
    payload = create_bulk_action_payload(action="delete")
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    mock_buffer.bulk_action.assert_called_once()
    assert mock_buffer.bulk_action.call_args.kwargs["action"] == "delete"


@pytest.mark.asyncio
async def test_action_as_int_1_converts_to_add(client, mock_buffer):
    """Тест: action=1 (число) конвертируется в 'add'"""
    payload = create_bulk_action_payload(action=1)
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    assert mock_buffer.bulk_action.call_args.kwargs["action"] == "add"


@pytest.mark.asyncio
async def test_action_as_int_2_converts_to_delete(client, mock_buffer):
    """Тест: action=2 (число) конвертируется в 'delete'"""
    payload = create_bulk_action_payload(action=2)
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    assert mock_buffer.bulk_action.call_args.kwargs["action"] == "delete"


# ========== Тесты hot-reload логики ==========


@pytest.mark.asyncio
async def test_bulk_action_with_hot_reload_add(client, mock_buffer):
    """Тест: Добавление с hot-reload через скомпилированную функцию из метаданных"""
    mock_hot_reload_func = AsyncMock(return_value="Hot-reload успешен")
    mock_buffer.get_metadata.return_value = {
        'api_bulk_add_user_script': mock_hot_reload_func,
        'api_bulk_delete_user_script': None,
    }

    payload = create_bulk_action_payload(
        action="add",
        core_port=10086,
        custom_params={"tag": "vpn"},
    )
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["hot_reload"] is True
    assert data["hot_reload_message"] == "Hot-reload успешен"
    mock_hot_reload_func.assert_called_once_with(
        payload["users"], "127.0.0.1", 10086, {"tag": "vpn", "command_timeout": env.command_timeout}
    )


@pytest.mark.asyncio
async def test_bulk_action_with_hot_reload_delete(client, mock_buffer):
    """Тест: Удаление с hot-reload"""
    mock_delete_func = AsyncMock(return_value="Hot-reload delete ok")
    mock_buffer.get_metadata.return_value = {
        'api_bulk_add_user_script': None,
        'api_bulk_delete_user_script': mock_delete_func,
    }

    payload = create_bulk_action_payload(action="delete", core_port=10086)
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["hot_reload"] is True
    mock_delete_func.assert_called_once()


@pytest.mark.asyncio
async def test_hot_reload_fails_continues_with_file(client, mock_buffer):
    """Тест: Ошибка при hot-reload не блокирует добавление в буфер"""
    mock_failing_func = AsyncMock(side_effect=RuntimeError("gRPC connection refused"))
    mock_buffer.get_metadata.return_value = {
        'api_bulk_add_user_script': mock_failing_func,
        'api_bulk_delete_user_script': None,
    }

    payload = create_bulk_action_payload(core_port=10086)
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["hot_reload"] is False
    assert "gRPC connection refused" in data["hot_reload_message"]
    mock_buffer.bulk_action.assert_called_once()


@pytest.mark.asyncio
async def test_hot_reload_partial_failure_logged_as_warning(client, mock_buffer):
    """Скрипт отработал, но часть пользователей ядро не приняло (failed > 0): WARNING в лог и hot_reload=False"""
    script = AsyncMock(return_value={"success": 0, "failed": 2})
    mock_buffer.get_metadata.return_value = {'api_bulk_add_user_script': script, 'api_bulk_delete_user_script': None}

    with patch('node_client.api.proto_core.proto_core_users_api.log_event') as log:
        response = await client.put(
            "/api/v1/server/proto_core/user/bulk/action", json=create_bulk_action_payload(core_port=10086)
        )

    assert response.status_code == 200
    data = response.json()
    assert data["hot_reload"] is False, "ядро не приняло пользователей, а ответ сообщает об успешном hot-reload"
    assert "'failed': 2" in data["hot_reload_message"]
    warnings = [c for c in log.call_args_list if c.kwargs.get('level') == 'WARNING']
    assert len(warnings) == 1 and 'failed: 2' in warnings[0].args[0]
    mock_buffer.bulk_action.assert_called_once()


@pytest.mark.asyncio
async def test_hot_reload_full_success_no_warning(client, mock_buffer):
    """failed == 0 — hot_reload=True, предупреждений нет"""
    script = AsyncMock(return_value={"success": 2, "failed": 0})
    mock_buffer.get_metadata.return_value = {'api_bulk_add_user_script': script, 'api_bulk_delete_user_script': None}

    with patch('node_client.api.proto_core.proto_core_users_api.log_event') as log:
        response = await client.put(
            "/api/v1/server/proto_core/user/bulk/action", json=create_bulk_action_payload(core_port=10086)
        )

    assert response.json()["hot_reload"] is True
    assert not [c for c in log.call_args_list if c.kwargs.get('level') == 'WARNING']


# ========== Тесты количества пользователей ==========


@pytest.mark.asyncio
async def test_single_user_add(client, mock_buffer):
    """Тест: Добавление одного пользователя"""
    user = dict(create_test_user(email="single@test.com"), user_sub_id="1")
    payload = create_bulk_action_payload(users=[user])
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    call_kwargs = mock_buffer.bulk_action.call_args.kwargs
    assert len(call_kwargs["users"]) == 1
    assert call_kwargs["users"][0]["email"] == "single@test.com"


@pytest.mark.asyncio
async def test_multiple_users_bulk(client, mock_buffer):
    """Тест: Массовая операция со списком пользователей"""
    users = [dict(create_test_user(email=f"user{i}@test.com"), user_sub_id=str(i)) for i in range(1, 6)]
    payload = create_bulk_action_payload(users=users)
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    call_kwargs = mock_buffer.bulk_action.call_args.kwargs
    assert len(call_kwargs["users"]) == 5


# ========== Тесты обработки ошибок и валидации ==========


@pytest.mark.asyncio
async def test_unregistered_node_returns_428(client, mock_buffer):
    """Тест: Незарегистрированная нода возвращает 428 Precondition Required"""
    mock_buffer.get_metadata.side_effect = NodeNotRegisteredError(999)
    payload = create_bulk_action_payload(node_proto_id=999)
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 428
    data = response.json()
    assert data["success"] is False
    assert "не зарегистрирована" in data["message"]


@pytest.mark.asyncio
async def test_buffer_error_returns_500(client, mock_buffer):
    """Тест: Ошибка буфера возвращает 500"""
    mock_buffer.bulk_action = AsyncMock(return_value=(False, "Ошибка записи"))
    payload = create_bulk_action_payload()
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 500
    data = response.json()
    assert data["detail"]["success"] is False
    assert "Ошибка записи" in data["detail"]["message"]


@pytest.mark.asyncio
async def test_invalid_schema_returns_422(client, mock_buffer):
    """Тест: Отсутствие обязательных полей -> 422"""
    payload = {"node_proto_id": 1}  # users отсутствует
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_invalid_action_value_returns_422(client, mock_buffer):
    """Тест: Недопустимое значение action -> 422"""
    payload = create_bulk_action_payload(action="invalid")
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("missing", ["user_uuid", "user_sub_id"])
async def test_bulk_rejects_entire_batch_before_hot_reload(client, mock_buffer, missing):
    """Валидный первый пользователь не должен попасть в ядро или буфер, если второй невалиден."""
    script = AsyncMock()
    mock_buffer.get_metadata.return_value = {'api_bulk_add_user_script': script}
    invalid_user = dict(create_test_user(), user_sub_id="2")
    del invalid_user[missing]
    payload = create_bulk_action_payload(
        users=[dict(create_test_user(), user_sub_id="1"), invalid_user], core_port=10086
    )

    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "users", 1, missing]
    script.assert_not_called()
    mock_buffer.bulk_action.assert_not_called()


@pytest.mark.asyncio
async def test_extra_fields_ignored_backward_compatibility(client, mock_buffer):
    """
    Тест: Старые служебные поля (action_script, config_file_path, user_injectors и т.д.)
    игнорируются благодаря extra='ignore'
    """
    payload = create_bulk_action_payload()
    payload.update(
        {
            "config_file_path": "/var/etc/xray.json",
            "action_script": "def foo(): pass",
            "core_lib": "grpcio",
            "reload_core_command": "systemctl restart xray",
            "user_injectors": [{"flatten_array_cursor": "foo", "extractor_script": "bar"}],
            "config2json_script": None,
            "json2config_script": None,
            "conf_converter_libs": None,
        }
    )
    response = await client.put("/api/v1/server/proto_core/user/bulk/action", json=payload)
    assert response.status_code == 200
    assert response.json()["success"] is True
