"""
Integration тесты для эндпоинта выполнения команд node_client/api/execute_api.py

Тестируется эндпоинт:
- POST /node/execute - выполнение shell команд на ноде

Стратегия:
- Используем реальные команды (не моки subprocess)
- Тестируем Windows-специфичные команды (echo, dir, where)
- Мокируем только для timeout тестов
"""

import platform  # noqa: I001
import subprocess
from unittest.mock import patch, MagicMock, AsyncMock

import pytest


# ========== Группа 1: Успешное выполнение команд ==========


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
    # Windows: cd (выводит текущую директорию)
    # Linux: pwd (выводит текущую директорию)
    if platform.system() == "Windows":
        command = "cd"
    else:
        command = "pwd"
    response = await client.post("/api/v1/server/node/execute", json={"command": command})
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
    # Команда которая выводит в stderr (обращение к несуществующей переменной PowerShell)
    response = await client.post(
        "/api/v1/server/node/execute", json={"command": "powershell -Command \"Write-Error 'Test Error Message'\""}
    )
    assert response.status_code == 200
    data = response.json()
    # Write-Error выводит в stderr, но PowerShell может вернуть exit_code 0
    # Проверяем что stderr не пустой
    assert len(data["stderr"]) > 0 or "Error" in data["stdout"]


# ========== Группа 2: Ошибки выполнения ==========


@pytest.mark.asyncio
async def test_execute_command_non_zero_exit(client):
    """Команда с ненулевым exit code возвращает success=False"""
    # Команда которая гарантированно провалится (exit code 1)
    response = await client.post("/api/v1/server/node/execute", json={"command": "exit 1"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is False
    assert data["exit_code"] == 1


@pytest.mark.asyncio
async def test_execute_command_timeout(client):
    """408 при превышении timeout"""
    # Мокируем subprocess.run чтобы выбросить TimeoutExpired
    with patch('node_client.api.execute_api.subprocess.run') as mock_run:
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="sleep 100", timeout=30)
        response = await client.post("/api/v1/server/node/execute", json={"command": "sleep 100"})
        assert response.status_code == 408
        data = response.json()
        assert data["detail"]["success"] is False
        assert "timeout" in data["detail"]["message"].lower()


@pytest.mark.asyncio
@pytest.mark.skipif(
    platform.system() == "Windows", reason="Node client developed for Ubuntu 22/24. Windows encoding issues."
)
async def test_execute_invalid_command(client):
    """Несуществующая команда возвращает ненулевой exit code"""
    # Команда которая точно не существует
    response = await client.post("/api/v1/server/node/execute", json={"command": "thisisnotarealcommand12345xyz"})
    assert response.status_code == 200
    data = response.json()
    # Windows вернёт ошибку "'thisisnotarealcommand12345xyz' не является..."
    assert data["success"] is False
    assert data["exit_code"] != 0


# ========== Группа 3: Различные типы команд ==========


@pytest.mark.asyncio
@pytest.mark.skipif(
    platform.system() == "Windows", reason="Node client developed for Ubuntu 22/24. Windows encoding issues."
)
async def test_execute_windows_dir_command(client):
    """Windows команда dir работает корректно"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "dir"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert data["exit_code"] == 0
    # dir должен вывести что-то (файлы/папки)
    assert len(data["stdout"]) > 0


@pytest.mark.asyncio
@pytest.mark.skipif(platform.system() != "Windows", reason="PowerShell доступен только на Windows")
async def test_execute_powershell_command(client):
    """PowerShell команда через cmd"""
    # Простая PowerShell команда через cmd
    response = await client.post(
        "/api/v1/server/node/execute", json={"command": "powershell -Command \"Write-Output 'PowerShell Test'\""}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "PowerShell Test" in data["stdout"]
    assert data["exit_code"] == 0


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
    response = await client.post(
        "/api/v1/server/node/execute", json={"command": "echo Line1 & echo Line2 & echo Line3"}
    )
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    assert "Line1" in data["stdout"]
    assert "Line2" in data["stdout"]
    assert "Line3" in data["stdout"]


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
    # Windows: echo. > nul (ничего не выводит)
    # Linux: true (команда без вывода)
    if platform.system() == "Windows":
        command = "echo. > nul"
    else:
        command = "true"
    response = await client.post("/api/v1/server/node/execute", json={"command": command})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    # stdout может быть пустым или содержать только пробелы
    assert len(data["stdout"].strip()) == 0


@pytest.mark.asyncio
async def test_execute_command_with_special_characters(client):
    """Команда со специальными символами"""
    response = await client.post("/api/v1/server/node/execute", json={"command": "echo Hello@World#Test$"})
    assert response.status_code == 200
    data = response.json()
    assert data["success"] is True
    # Некоторые символы могут быть интерпретированы shell, проверяем что команда выполнилась
    assert data["exit_code"] == 0


@pytest.mark.asyncio
async def test_execute_command_exception_handling(client):
    """500 при непредвиденной ошибке subprocess"""
    with patch('node_client.api.execute_api.subprocess.run') as mock_run:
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
    parser = MagicMock(return_value=([{"user_sub_id": 1, "total_used_mb": 10}], []))

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': api_script,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': parser,
    }

    response = await client.post(
        "/api/v1/server/node/metrics",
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
    parser = MagicMock(return_value=([{"user_sub_id": 2, "total_used_mb": 20}], []))

    mock_buffer.node_metadata[node_proto_id] = {
        'api_metrics_script': api_script,
        'metrics_command': "xray api statsquery --server=127.0.0.1:{}",
        'metrics_parser_code': parser,
    }

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = '{"stat": [{"name": "user>>>cli@test.com>>>traffic>>>downlink", "value": 2048}]}'
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics",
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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = 'metrics from cli'
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics",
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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_subprocess.side_effect = subprocess.TimeoutExpired(cmd="xray api statsquery", timeout=10)
        response = await client.post(
            "/api/v1/server/node/metrics",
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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 1
        mock_result.stdout = ""
        mock_result.stderr = "xray: command not found"
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics",
            json={
                "node_proto_id": node_proto_id,
                "metrics_port": 10085,
            },
        )
        assert response.status_code == 502
        data = response.json()
        assert data["detail"]["success"] is False
        assert "command not found" in data["detail"]["error"]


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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "metrics"
        mock_result.stderr = ""
        mock_subprocess.return_value = mock_result

        response = await client.post(
            "/api/v1/server/node/metrics",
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
        "/api/v1/server/node/metrics",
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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        response = await client.post(
            "/api/v1/server/node/metrics", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_subprocess.return_value = MagicMock(returncode=0, stdout='{"stat": []}', stderr="")
        response = await client.post(
            "/api/v1/server/node/metrics", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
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

    with patch('node_client.api.execute_api.subprocess.run') as mock_subprocess:
        mock_subprocess.return_value = MagicMock(returncode=0, stdout='{"stat": []}', stderr="")
        response = await client.post(
            "/api/v1/server/node/metrics", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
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
        "/api/v1/server/node/metrics", json={"node_proto_id": node_proto_id, "metrics_port": 10085}
    )

    assert response.status_code == 502
