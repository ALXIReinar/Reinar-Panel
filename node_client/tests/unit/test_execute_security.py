"""Unit-тесты безопасности execute: строгая валидация ExecuteCommandSchema и shell=False (#6)."""

import subprocess
from unittest.mock import MagicMock, patch

import pytest
from pydantic import ValidationError

from node_client.api.execute.handlers import run_shell_with_pgroup_timeout
from node_client.schemas.execute_schema import ExecuteCommandSchema


@pytest.mark.parametrize(
    "bad_cmd",
    [
        "l",
        "a" * 101,
        "   ",
        "ls; whoami",
        "ls && whoami",
        "ls | grep x",
        "echo `whoami`",
        "echo $USER",
        "echo $(whoami)",
        "(whoami)",
        "echo {1,2,3}",
        "ls > /tmp/out",
        "cat < /etc/passwd",
        "rm -rf /",
        "rm -rf /*",
        "echo \\x3b",
        "ls\nwhoami",
        "ls\rwhoami",
        "cat$IFS/etc/passwd",
        'echo "unclosed',
    ],
)
def test_execute_command_schema_rejects_dangerous_commands(bad_cmd):
    """Опасные паттерны, метасимволы, перенаправления и неверная длина отклоняются на ноде."""
    with pytest.raises(ValidationError):
        ExecuteCommandSchema(command=bad_cmd)


@pytest.mark.parametrize(
    "safe_cmd",
    [
        "ls -la",
        "df -h",
        "ps aux",
        "systemctl status xray",
        "echo Hello@World#Test",
        "cat /var/log/syslog",
    ],
)
def test_execute_command_schema_allows_safe_commands(safe_cmd):
    """Безопасные команды проходят валидацию без изменений."""
    schema = ExecuteCommandSchema(command=safe_cmd)
    assert schema.command == safe_cmd


def test_run_shell_with_pgroup_timeout_uses_shell_false():
    """run_shell_with_pgroup_timeout запускает argv через shlex.split и shell=False."""
    fake_proc = MagicMock()
    fake_proc.communicate.return_value = ("ok\n", "")
    fake_proc.returncode = 0
    with patch("node_client.api.execute.handlers.subprocess.Popen", return_value=fake_proc) as mock_popen:
        res = run_shell_with_pgroup_timeout("echo 'hello world'", timeout=5)
    assert res.returncode == 0
    assert res.stdout == "ok\n"
    args, kwargs = mock_popen.call_args
    assert args[0] == ["echo", "hello world"]
    assert kwargs["shell"] is False
    assert kwargs["start_new_session"] is True


def test_run_shell_with_pgroup_timeout_missing_binary_returns_127():
    """Несуществующий бинарник при shell=False возвращает CompletedProcess с кодом 127."""
    res = run_shell_with_pgroup_timeout("nonexistent_binary_reinar_xyz_999", timeout=5)
    assert isinstance(res, subprocess.CompletedProcess)
    assert res.returncode == 127
    assert res.stderr
