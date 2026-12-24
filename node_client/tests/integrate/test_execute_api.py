"""
Integration тесты для эндпоинта выполнения команд node_client/api/execute/execute_api.py

Тестируется эндпоинт:
- POST /node/execute - выполнение shell команд на ноде

Стратегия:
- Используем реальные команды (не моки subprocess)
- Используем утилиты, доступные на Ubuntu
- Мокируем только для timeout тестов
"""

import subprocess  # noqa: I001
from unittest.mock import patch, MagicMock, AsyncMock

import pytest


# ========== Группа 1: Успешное выполнение команд ==========


@pytest.mark.asyncio
async def test_checker_supports_metrics_route(client):
    from vnode_checker.nodeclient_api import NodeClient

    http = MagicMock()
    http.json.return_value = client.app.openapi()
    NodeClient('http://test', http).check_reinit()


@pytest.mark.asyncio
async def test_metrics_lost_response(client, mock_buffer, tmp_path):
    def parse(raw, users, state):
        delta = raw - state['last']
        state['last'] = raw
        return [{'user_sub_id': 42, 'total_mb_used': delta}]

    mock_buffer.buffer_storage[1] = {}
    mock_buffer.local_state[1] = {'last': 100}
    mock_buffer.node_metadata[1] = {
        'filepath': str(tmp_path / 'core.json'),
        'api_metrics_script': AsyncMock(side_effect=[107, 118]),
        'metrics_parser_code': parse,
    }
    path = '/api/v1/server/node/metrics/v2'
    body = dict(node_proto_id=1, metrics_port=10085, ack=None)
    first = (await client.post(path, json=body)).json()
    assert first['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 7}]
    assert (await client.post(path, json=body)).json() == first
    body['ack'] = first['batch_id']
    second = (await client.post(path, json=body)).json()
    assert second['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 11}]
    assert second['batch_id'] != first['batch_id']


@pytest.mark.asyncio
async def test_execute_simple_command(client):
    """Простая команда echo возвращает успешный результат"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "echo Hello World"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "Hello World" in data["stdout"]
    assert data["exit_code"] == 0
    assert data["command"] == "echo Hello World"


@pytest.mark.asyncio
async def test_execute_command_with_exit_code_0(client):
    """Команда с exit_code=0 считается успешной"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "pwd"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["exit_code"] == 0
    assert len(data["stdout"]) > 0  # Должен вывести путь


@pytest.mark.asyncio
async def test_execute_command_with_stdout(client):
    """Проверка захвата stdout"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "echo Test Output Line"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "Test Output Line" in data["stdout"]
    assert data["stderr"] == ""  # stderr должен быть пустым


@pytest.mark.asyncio
async def test_execute_command_with_stderr(client):
    """Проверка захвата stderr при ошибке команды"""
    response = await client.post(
        "/api/v1/server/node/execute",
        json={"command": "ls /nonexistent_reinar_path_xyz_12345"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["exit_code"] != 0
    assert data["stdout"] == ""
    assert len(data["stderr"].strip()) > 0


# ========== Группа 2: Ошибки выполнения ==========


@pytest.mark.asyncio
async def test_execute_command_non_zero_exit(client):
    """Команда с ненулевым exit code возвращает success=False"""
    # Команда которая гарантированно провалится (exit code 1)
    response = await client.post("/api/v1/server/node/execute", json={"command": "false"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["exit_code"] == 1


@pytest.mark.asyncio
async def test_execute_command_timeout(client):
    """200 с timed_out=True и накопленным выводом при превышении timeout"""
    with patch('node_client.api.execute.execute_api.run_shell_with_pgroup_timeout') as mock_run:
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="sleep 100", timeout=30, output="partial", stderr="")
        response = await client.post("/api/v1/server/node/execute", json={"command": "sleep 100"})
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is False
        assert data["timed_out"] is True
        assert data["exit_code"] == -1
        assert data["stdout"] == "partial"
        assert "timeout" in data["message"].lower()


@pytest.mark.asyncio
async def test_execute_invalid_command(client):
    """Несуществующая команда возвращает ненулевой exit code"""
    # Команда которая точно не существует
    response = await client.post("/api/v1/server/node/execute", json={"command": "thisisnotarealcommand12345xyz"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["exit_code"] != 0


# ========== Группа 3: Различные типы команд ==========


@pytest.mark.asyncio
async def test_execute_list_directory(client):
    """Команда ls возвращает список файлов в каталоге проекта."""
    response = await client.post("/api/v1/server/node/execute", json={"command": "ls"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["exit_code"] == 0
    assert len(data["stdout"]) > 0


@pytest.mark.asyncio
async def test_execute_command_with_args(client):
    """Команда с множественными аргументами"""
    # echo с несколькими словами
    response = await client.post("/api/v1/server/node/execute", json={"command": "echo First Second Third Fourth"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "First" in data["stdout"]
    assert "Second" in data["stdout"]
    assert "Third" in data["stdout"]
    assert "Fourth" in data["stdout"]


# ========== Дополнительные тесты ==========


@pytest.mark.asyncio
async def test_execute_multiline_output(client):
    """Команда с многострочным выводом"""
    # Создаём команду которая выведет несколько строк
    response = await client.post("/api/v1/server/node/execute", json={"command": r"printf '%s\n' Line1 Line2 Line3"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["stdout"].splitlines() == ["Line1", "Line2", "Line3"]


@pytest.mark.asyncio
async def test_execute_command_preserves_command_string(client):
    """Проверка что строка команды сохраняется в ответе"""
    test_command = "echo Preserve This Command"
    response = await client.post("/api/v1/server/node/execute", json={"command": test_command})
    assert response.status_code == 200
    data = response.json()
    assert data["command"] == test_command


@pytest.mark.asyncio
async def test_execute_empty_stdout(client):
    """Команда без вывода возвращает пустой stdout"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "true"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    # stdout может быть пустым или содержать только пробелы
    assert len(data["stdout"].strip()) == 0


@pytest.mark.asyncio
async def test_execute_command_with_special_characters(client):
    """Команда со специальными безопасными символами (@, #, -) выполняется без shell"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "echo Hello@World#Test-1"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["exit_code"] == 0
    assert "Hello@World#Test-1" in data["stdout"]


@pytest.mark.asyncio
async def test_execute_command_rejects_shell_metacharacters(client):
    """Опасные метасимволы shell отклоняются валидацией Pydantic с 422"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "echo hi; whoami"})
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_execute_command_exception_handling(client):
    """500 при непредвиденной ошибке subprocess"""
    with patch('node_client.api.execute.execute_api.run_shell_with_pgroup_timeout') as mock_run:
        # Симулируем непредвиденное исключение
        mock_run.side_effect = RuntimeError("Unexpected subprocess error")
        response = await client.post("/api/v1/server/node/execute", json={"command": "any command"})
        assert response.status_code == 500
        data = response.json()
        assert data["detail"]["success"] is False
        assert "ошибка" in data["detail"]["message"].lower()


# ========== Группа 4: Тесты для /metrics endpoint ==========


@pytest.mark.asyncio
async def test_get_metrics_with_script_success(client, mock_buffer):
    """Успешное получение метрик через API-скрипт из метаданных ноды"""
    from node_client.config import env

    node_proto_id = 1
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}

    api_script = AsyncMock(
        return_value='{"stat": [{"name": "user>>>test@test.com>>>traffic>>>uplink", "value": 1024}]}'
    )
    parser = MagicMock(return_value=([{"user_sub_id": 1, "total_mb_used": 10}], []))

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': api_script,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': parser,
    }

    response = await client.post(
        "/api/v1/server/node/metrics/v2",
        json={
            "node_proto_id": node_proto_id,
            "metrics_port": 10085,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert len(data["users_traffic"]) == 1
    assert data["source"] == "api"
    assert data["fallback_reason"] is None
    api_script.assert_called_once_with('127.0.0.1', 10085, {"command_timeout": env.command_timeout})
    parser.assert_called_once()


@pytest.mark.asyncio
async def test_get_metrics_fallback_to_cli(client, mock_buffer):
    """Fallback на CLI команду когда API-скрипт вернул ошибку"""
    node_proto_id = 2
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}

    api_script = AsyncMock(side_effect=RuntimeError("gRPC connection failed"))
    parser = MagicMock(return_value=([{"user_sub_id": 2, "total_mb_used": 20}], []))

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': api_script,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': parser,
    }

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = '{"stat": [{"name": "user>>>cli@test.com>>>traffic>>>downlink", "value": 2048}]}'
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics/v2",
            json={
                "node_proto_id": node_proto_id,
                "metrics_port": 10085,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["source"] == "cli"
        assert "gRPC connection failed" in data["fallback_reason"]
        mock_subprocess.assert_called_once()


@pytest.mark.asyncio
async def test_get_metrics_no_script_uses_cli(client, mock_buffer):
    """Использование CLI когда api_metrics_script отсутствует"""
    node_proto_id = 3
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': None,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': lambda raw, users, state: ([], []),
    }

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = 'metrics from cli'
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics/v2",
            json={
                "node_proto_id": node_proto_id,
                "metrics_port": 10085,
            },
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert data["source"] == "cli"


@pytest.mark.asyncio
async def test_get_metrics_cli_command_timeout(client, mock_buffer):
    """408 при timeout CLI команды"""
    node_proto_id = 4
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': None,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': lambda raw, users, state: ([], []),
    }

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_subprocess.side_effect = subprocess.TimeoutExpired(cmd="xray api statsquery", timeout=10)
        response = await client.post(
            "/api/v1/server/node/metrics/v2",
            json={
                "node_proto_id": node_proto_id,
                "metrics_port": 10085,
            },
        )
        assert response.status_code == 502
        data = response.json()
        assert data["detail"]["success"] is False
        assert "timed out" in data["detail"]["error"].lower() or "timeout" in data["detail"]["error"].lower()


@pytest.mark.asyncio
async def test_get_metrics_cli_non_zero_exit(client, mock_buffer):
    """502 когда CLI команда вернула ненулевой код и метрики не получены"""
    node_proto_id = 5
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': None,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': lambda raw, users, state: ([], []),
    }

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stdout = ""
        mock_result.stderr = "xray: command not found"
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics/v2",
            json={
                "node_proto_id": node_proto_id,
                "metrics_port": 10085,
            },
        )
        assert response.status_code == 502
        data = response.json()
        assert data["detail"]["success"] is False
        assert data["detail"]["error"] == "CLI завершилась с кодом 1"


@pytest.mark.asyncio
async def test_get_metrics_command_formatting(client, mock_buffer):
    """Проверка правильного форматирования команды с портом"""
    node_proto_id = 7
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': None,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{} -pattern user",
        'metrics_parser_code': lambda raw, users, state: ([], []),
    }

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "metrics"
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics/v2",
            json={
                "node_proto_id": node_proto_id,
                "metrics_port": 12345,
            },
        )
        assert response.status_code == 200
        call_args = mock_subprocess.call_args
        command_parts = call_args[0][0]
        full_command = ' '.join(command_parts)
        assert '12345' in full_command


@pytest.mark.asyncio
async def test_get_metrics_unregistered_node(client, mock_buffer):
    """428 при запросе метрик незарегистрированной ноды"""
    response = await client.post(
        "/api/v1/server/node/metrics/v2",
        json={"node_proto_id": 9999, "metrics_port": 10085},
    )
    assert response.status_code == 428
    data = response.json()
    assert data["success"] is False
    assert "не зарегистрирована" in data["message"]


# ========== Выбор источника метрик: строго raw is None (требование 7.6) ==========


def _metrics_meta(api_return):
    """Метаданные ноды с API-скриптом, возвращающим api_return, и CLI-командой про запас"""
    api_script = AsyncMock(return_value=api_return)
    parser = MagicMock(return_value=([], []))
    meta = {
        'api_metrics_script': api_script,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': parser,
    }
    return meta, api_script, parser


@pytest.mark.asyncio
@pytest.mark.parametrize("empty_raw", [[], ""], ids=["пустой список", "пустая строка"])
async def test_get_metrics_empty_api_result_does_not_fall_back_to_cli(client, mock_buffer, empty_raw):
    """Пустой, но допустимый ответ API (нет трафика) — не ошибка: CLI не вызывается, парсер получает этот ответ"""
    node_proto_id = 5
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}
    meta, _, parser = _metrics_meta(empty_raw)
    mock_buffer.node_metadata[node_proto_id] = meta

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        response = await client.post(
            "/api/v1/server/node/metrics/v2", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
        )

    assert response.status_code == 200
    assert response.json()["source"] == "api"
    mock_subprocess.assert_not_called()
    assert parser.call_args.args[0] == empty_raw


@pytest.mark.asyncio
async def test_get_metrics_none_api_result_falls_back_to_cli(client, mock_buffer):
    """API-скрипт вернул None → берём метрики CLI-командой"""
    node_proto_id = 6
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}
    meta, _, parser = _metrics_meta(None)
    mock_buffer.node_metadata[node_proto_id] = meta

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_subprocess.return_value = MagicMock(returncode=0, stdout='{"stat": []}', stderr="")
        response = await client.post(
            "/api/v1/server/node/metrics/v2", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
        )

    assert response.status_code == 200
    assert response.json()["source"] == "cli"
    mock_subprocess.assert_called_once()
    assert parser.call_args.args[0] == '{"stat": []}'


# ========== Исправления по код-ревью ==========


@pytest.mark.asyncio
async def test_get_metrics_non_ascii_api_error_does_not_break_response(client, mock_buffer):
    """Ошибка API-скрипта с кириллицей и переводами строк (как у gRPC) — CLI-метрики доходят, причина — в JSON как есть"""
    node_proto_id = 7
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}
    meta, api_script, _ = _metrics_meta(None)
    api_script.side_effect = RuntimeError("Ошибка gRPC:\n\tstatus = UNAVAILABLE")
    mock_buffer.node_metadata[node_proto_id] = meta

    with patch('node_client.api.execute.execute_api.subprocess.run') as mock_subprocess:
        mock_subprocess.return_value = MagicMock(returncode=0, stdout='{"stat": []}', stderr="")
        response = await client.post(
            "/api/v1/server/node/metrics/v2", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
        )

    assert response.status_code == 200
    data = response.json()
    assert data["source"] == "cli"
    # Причина отказа API — в JSON целиком, без обрезки до ASCII (раньше была в HTTP-заголовке)
    assert data["fallback_reason"] == "Ошибка gRPC:\n\tstatus = UNAVAILABLE"


@pytest.mark.asyncio
async def test_get_metrics_bad_command_template_returns_502(client, mock_buffer):
    """Кривой шаблон metrics_command ({port} вместо {}) — 502 с причиной, а не голый 500"""
    node_proto_id = 8
    mock_buffer.buffer_storage[node_proto_id] = {}
    mock_buffer.local_state[node_proto_id] = {}
    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': None,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{port}",
        'metrics_parser_code': MagicMock(return_value=([], [])),
    }

    response = await client.post(
        "/api/v1/server/node/metrics/v2", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
    )

    assert response.status_code == 502


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["success", "exit", "timeout", "parser_error"])
async def test_metrics_cli_does_not_log_credentials(client, mock_buffer, monkeypatch, caplog, outcome):
    """Аргументы CLI могут повторяться в stderr, исключении subprocess и ошибке парсера."""
    from node_client.utils.logger_config import logger

    monkeypatch.setattr(logger, 'propagate', True)
    token = 'fake-hysteria-token-for-test'
    header = f'Authorization: {token}'

    def parse_metrics(raw, users, state):
        if outcome == "parser_error":
            raise ValueError(raw)
        return [], []

    mock_buffer.node_metadata[9] = {
        'metrics_command': f'''curl -H "{header}" http://127.0.0.1:{{}}/traffic''',
        'metrics_parser_code': parse_metrics,
    }
    with patch('node_client.api.execute.execute_api.subprocess.run') as run:
        if outcome == "timeout":
            run.side_effect = subprocess.TimeoutExpired(["curl", "-H", header], 1)
        else:
            run.return_value = subprocess.CompletedProcess([], int(outcome == "exit"), stdout=header, stderr=header)
        response = await client.post("/api/v1/server/node/metrics/v2", json={"node_proto_id": 9, "metrics_port": 10085})

    assert response.status_code == {"success": 200, "exit": 502, "timeout": 502, "parser_error": 500}[outcome]
    assert token not in caplog.text
    assert token not in response.text
    assert "cli" in caplog.text.lower()
    assert "node_proto_id" in caplog.text


@pytest.mark.asyncio
async def test_failed_parse_does_not_consume_ack(client, mock_buffer):
    import asyncio

    def parse(raw, users, state):
        delta = raw - state['last']
        state['last'] = raw
        if raw == 120:
            raise ValueError('Ошибка сбора')
        if raw == 130:
            raise asyncio.CancelledError
        return [{'user_sub_id': 42, 'total_mb_used': delta}]

    mock_buffer.node_metadata[1] = {
        'api_metrics_script': AsyncMock(side_effect=[107, 120, 130, 150]),
        'metrics_parser_code': parse,
    }
    mock_buffer.local_state[1] = {'last': 100}
    path = '/api/v1/server/node/metrics/v2'
    body = dict(node_proto_id=1, metrics_port=10085)
    first = (await client.post(path, json=body)).json()
    ack = dict(body, ack=first['batch_id'])
    assert (await client.post(path, json=ack)).status_code == 500
    with pytest.raises(asyncio.CancelledError):
        await client.post(path, json=ack)
    assert (await client.post(path, json=body)).json() == first
    assert (await client.post(path, json=ack)).json()['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 43}]


@pytest.mark.asyncio
async def test_metrics_dry_run_does_not_block_worker_ack(client, mock_buffer):
    """Диагностический опрос dry_run=True не меняет буфер, и штатный воркер с ack=A продолжает сбор."""
    from vnode_checker.nodeclient_api import NodeClient

    def parse(raw, users, state):
        if 'last' not in state:
            state['last'] = raw
            return []
        delta = raw - state['last']
        state['last'] = raw
        return [{'user_sub_id': 42, 'total_mb_used': delta}]

    mock_buffer.buffer_storage[1] = {}
    mock_buffer.local_state[1] = {}
    mock_buffer.node_metadata[1] = {
        'api_metrics_script': AsyncMock(side_effect=[100, 100, 107]),
        'metrics_parser_code': parse,
    }
    path = '/api/v1/server/node/metrics/v2'

    # Проверяем, что vnode_checker передаёт dry_run=True
    http = MagicMock()
    http.json.return_value = {'success': True}
    NodeClient('http://test', http).metrics(1, 10085)
    assert http.json.call_args.kwargs['json']['dry_run'] is True

    # 1. Диагностический запрос с dry_run=True не создаёт pending и не меняет local_state
    diag = await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085, 'dry_run': True})
    assert diag.status_code == 200
    assert 1 not in mock_buffer.metrics_pending
    assert mock_buffer.local_state[1] == {}

    # 2. Первый штатный запрос воркера с существующим ack из БД
    existing_ack = 'a' * 32
    first = (await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085, 'ack': existing_ack})).json()
    assert first['previous_ack'] == existing_ack
    assert first['users_traffic'] == []

    # 3. Второй штатный запрос воркера с ack от первого ответа
    second = (
        await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085, 'ack': first['batch_id']})
    ).json()
    assert second['previous_ack'] == first['batch_id']
    assert second['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 7}]


@pytest.mark.asyncio
async def test_metrics_empty_baseline_resyncs_on_worker_ack(client, mock_buffer):
    """Пустая базовая порция с previous_ack=None перепривязывается на ack воркера без потери дельты."""

    def parse(raw, users, state):
        if 'last' not in state:
            state['last'] = raw
            return []
        delta = raw - state['last']
        state['last'] = raw
        return [{'user_sub_id': 42, 'total_mb_used': delta}]

    mock_buffer.buffer_storage[1] = {}
    mock_buffer.local_state[1] = {}
    mock_buffer.node_metadata[1] = {
        'api_metrics_script': AsyncMock(side_effect=[100, 107, 118]),
        'metrics_parser_code': parse,
    }
    path = '/api/v1/server/node/metrics/v2'

    # Запрос без ack после рестарта создаёт пустую базовую порцию
    baseline = (await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085})).json()
    assert baseline['previous_ack'] is None
    assert baseline['users_traffic'] == []

    # Воркер приходит с ack из БД — порция перепривязывается на worker_ack, дельта 7 не теряется
    worker_ack = 'b' * 32
    resynced = (await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085, 'ack': worker_ack})).json()
    assert resynced['previous_ack'] == worker_ack
    assert resynced['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 7}]

    # Следующий опрос с ack от resynced получает следующую дельту
    next_batch = (
        await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085, 'ack': resynced['batch_id']})
    ).json()
    assert next_batch['previous_ack'] == resynced['batch_id']
    assert next_batch['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 11}]


@pytest.mark.asyncio
async def test_metrics_non_empty_pending_not_discarded_on_mismatched_ack(client, mock_buffer):
    """Непустую порцию с previous_ack=None нельзя отбрасывать до подтверждения её batch_id."""

    def parse(raw, users, state):
        delta = raw - state['last']
        state['last'] = raw
        return [{'user_sub_id': 42, 'total_mb_used': delta}]

    mock_buffer.buffer_storage[1] = {}
    mock_buffer.local_state[1] = {'last': 100}
    mock_buffer.node_metadata[1] = {
        'api_metrics_script': AsyncMock(side_effect=[107, 118]),
        'metrics_parser_code': parse,
    }
    path = '/api/v1/server/node/metrics/v2'

    first = (await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085})).json()
    assert first['previous_ack'] is None
    assert first['users_traffic'] == [{'user_sub_id': 42, 'total_mb_used': 7}]

    # Запрос с чужим ack не должен отбросить непустую порцию
    other_ack = 'c' * 32
    retry = (await client.post(path, json={'node_proto_id': 1, 'metrics_port': 10085, 'ack': other_ack})).json()
    assert retry == first
