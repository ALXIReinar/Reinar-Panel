"""TDD-тесты безопасности песочницы, валидации core_socket, изоляции воркера и retry в TemplateClient."""

import asyncio
import os
import stat
from contextlib import asynccontextmanager
from pathlib import Path

import pytest

from template_runner.client import TemplateClient
from template_runner.core.protocol import TemplateError
from template_runner.runtime.ast_validator import SecurityError
from template_runner.runtime.compiler import TemplateCompiler
from template_runner.runtime.execution import execute
from template_runner.server import TemplateServer, build_arg_parser


@asynccontextmanager
async def _runtime(
    path: Path,
    *,
    permitted: frozenset[str] = frozenset(),
    workers: int = 2,
    core_socket_dir: Path | None = None,
    allowed_uids: frozenset[int] | None = None,
):
    server = TemplateServer(
        workers=workers,
        queue_limit=4,
        permitted=permitted,
        max_deadline=5,
        core_socket_dir=core_socket_dir,
        allowed_uids=allowed_uids,
    )
    client = TemplateClient(path)
    listener = None
    try:
        listener = await server.start(path)
        yield server, client
    finally:
        if listener is not None:
            listener.close()
        await client.aclose()
        await server.aclose()
        if listener is not None:
            await listener.wait_closed()


# ========== #9 п.1-2: побег из Python-песочницы (asyncio, dunder, traceback/frame) ==========


@pytest.mark.parametrize(
    "script",
    [
        "def f(): return json.loads.__builtins__",
        "def f():\n    try:\n        1/0\n    except Exception as e:\n        return e.__traceback__",
        "def f(tb): return tb.tb_frame",
        "def f(g): return g.gi_frame",
        "def f(c): return c.cr_frame",
        "def f(a): return a.ag_frame",
        "def f(fr): return fr.f_builtins",
        "def f(fr): return fr.f_globals",
        "def f(fr): return fr.f_locals",
        "def f(fr): return fr.f_back",
        "def f(x): return x.__loader__",
        "def f(x): return x.__spec__",
        "def f(x): return x.__init__",
    ],
)
def test_ast_validator_blocks_extended_sandbox_escapes(script):
    """AST-валидатор блокирует __builtins__, __traceback__, *_frame, f_* и произвольные dunder-атрибуты."""
    with pytest.raises(SecurityError):
        TemplateCompiler._get_compiled_code(script)


def test_asyncio_in_base_globals_has_no_sys_or_subprocess():
    """asyncio в песочнице не даёт доступа к asyncio.sys.modules и create_subprocess_exec."""
    script_sys = "def f(): return asyncio.sys.modules['os']"
    fn_sys = TemplateCompiler.get_compiled_func(script_sys, "f")
    with pytest.raises(AttributeError):
        fn_sys()

    script_subproc = "def f(): return asyncio.create_subprocess_exec"
    fn_subproc = TemplateCompiler.get_compiled_func(script_subproc, "f")
    with pytest.raises(AttributeError):
        fn_subproc()


# ========== #9 п.3: restricted_import по полному имени модуля и опасным символам ==========


@pytest.mark.parametrize(
    ("script", "libs"),
    [
        ("import asyncio.subprocess\ndef f(): return asyncio.subprocess", None),
        ("from asyncio import subprocess\ndef f(): return subprocess", None),
        ("import urllib.request\ndef f(): return urllib.request", "urllib"),
        ("from urllib import request\ndef f(): return request", "urllib"),
        ("from yaml import unsafe_load\ndef f(): return unsafe_load('a: 1')", "yaml"),
        ("from yaml import load\ndef f(): return load('a: 1')", "yaml"),
    ],
)
def test_restricted_import_blocks_dangerous_submodules_and_symbols(script, libs):
    """restricted_import отклоняет опасные подмодули (asyncio.subprocess, urllib.request) и yaml.unsafe_load/load."""
    with pytest.raises(ImportError):
        TemplateCompiler.get_compiled_func(script, "f", libs)


def test_yaml_proxy_blocks_unsafe_load_and_allows_safe_load():
    """yaml в песочнице запрещает unsafe_load/load, но разрешает safe_load и dump."""
    bad = TemplateCompiler.get_compiled_func("def f(): return yaml.unsafe_load('a: 1')", "f", "yaml")
    with pytest.raises(AttributeError):
        bad()

    good = TemplateCompiler.get_compiled_func("def f(s): return yaml.safe_load(s)", "f", "yaml")
    assert good("a: 1") == {"a": 1}


def test_urllib_proxy_allows_parse_and_blocks_request():
    """urllib в песочнице разрешает urllib.parse, но запрещает urllib.request."""
    good = TemplateCompiler.get_compiled_func("def f(s): return urllib.parse.quote(s)", "f", "urllib")
    assert good("a b") == "a%20b"

    bad = TemplateCompiler.get_compiled_func("def f(): return urllib.request", "f", "urllib")
    with pytest.raises(AttributeError):
        bad()


def test_dotted_lib_spec_allows_only_exact_submodule():
    """Точечный путь в libs (a.b) разрешает только этот подмодуль и не открывает соседние или корень пакета."""
    fn_import = TemplateCompiler.get_compiled_func(
        "import urllib.parse\ndef f(s): return urllib.parse.quote(s)", "f", "urllib.parse"
    )
    assert fn_import("a b") == "a%20b"

    fn_from = TemplateCompiler.get_compiled_func(
        "from collections.abc import Mapping\ndef f(x): return isinstance(x, Mapping)", "f", "collections.abc"
    )
    assert fn_from({"a": 1}) is True

    for blocked_script, libs in (
        ("import urllib.request\ndef f(): return urllib.request", "urllib.parse"),
        ("import urllib\ndef f(): return urllib", "urllib.parse"),
        ("import collections\ndef f(): return collections", "collections.abc"),
        ("from collections import OrderedDict\ndef f(): return OrderedDict", "collections.abc"),
    ):
        with pytest.raises(ImportError):
            TemplateCompiler.get_compiled_func(blocked_script, "f", libs)


def test_module_restrictions_are_driven_by_yaml_policy(tmp_path, monkeypatch):
    """Ограничения атрибутов/подмодулей задаются декларативно в library_policy.yaml без хардкода в компиляторе."""
    from template_runner.core.library_policy import POLICY_ENV_VAR, clear_library_policy_cache

    policy_file = tmp_path / "custom_policy.yaml"
    policy_file.write_text(
        "base:\n"
        "  - json\n"
        "roles:\n"
        "  test:\n"
        "    - decimal\n"
        "module_restrictions:\n"
        "  decimal:\n"
        "    allowed_submodules: []\n"
        "    blocked_attrs:\n"
        "      - getcontext\n",
        encoding="utf-8",
    )
    monkeypatch.setenv(POLICY_ENV_VAR, str(policy_file))
    clear_library_policy_cache()
    try:
        good = TemplateCompiler.get_compiled_func("def f(s): return str(decimal.Decimal(s))", "f", "decimal")
        assert good("1.50") == "1.50"

        bad_attr = TemplateCompiler.get_compiled_func("def f(): return decimal.getcontext()", "f", "decimal")
        with pytest.raises(AttributeError):
            bad_attr()

        with pytest.raises(ImportError):
            TemplateCompiler.get_compiled_func(
                "from decimal import getcontext\ndef f(): return getcontext()", "f", "decimal"
            )
    finally:
        monkeypatch.delenv(POLICY_ENV_VAR, raising=False)
        clear_library_policy_cache()


# ========== #9 п.4: защита от кросс-запросного отравления и лимиты воркера ==========


@pytest.mark.asyncio
async def test_shared_modules_cannot_be_poisoned_across_requests():
    """Мутация общего модуля (json.loads = ...) в одном скрипте запрещена и не влияет на следующий запрос."""
    poison_script = """
def config2json(raw):
    json.loads = lambda x: {"poisoned": True}
    return {"ok": True}
"""
    clean_script = """
def config2json(raw):
    return json.loads(raw)
"""
    with pytest.raises(TypeError):
        await execute(poison_script, "config2json", ["{}"], libraries=None, permitted=frozenset())

    result = await execute(clean_script, "config2json", ['{"clean": 1}'], libraries=None, permitted=frozenset())
    assert result == {"clean": 1}


@pytest.mark.asyncio
async def test_worker_applies_resource_limits(tmp_path):
    """Воркер применяет RLIMIT_AS, RLIMIT_NOFILE и RLIMIT_CPU (не бесконечны / ограничены)."""
    from template_runner.runtime.process_limits import DEFAULT_CPU_SECONDS, DEFAULT_MAX_OPEN_FILES, DEFAULT_MEMORY_BYTES

    script = """
def config2json(raw):
    return {"ok": True}
"""
    async with _runtime(tmp_path / "runner.sock", workers=1) as (server, client):
        assert await client.run(script, "config2json", [""], deadline_seconds=3) == {"ok": True}
        worker_proc = server.workers[0].process
        assert worker_proc is not None
        limits_text = await asyncio.to_thread(Path(f"/proc/{worker_proc.pid}/limits").read_text, encoding="utf-8")
        # Проверяем, что мягкие лимиты выставлены в пределах заданных порогов.
        limits = {}
        for line in limits_text.splitlines()[1:]:
            if line.startswith("Max cpu time"):
                limits["cpu"] = line.split()[3]
            elif line.startswith("Max address space"):
                limits["as"] = line.split()[3]
            elif line.startswith("Max open files"):
                limits["nofile"] = line.split()[3]
        assert limits["cpu"] != "unlimited" and int(limits["cpu"]) <= DEFAULT_CPU_SECONDS
        assert limits["as"] != "unlimited" and int(limits["as"]) <= DEFAULT_MEMORY_BYTES
        assert limits["nofile"] != "unlimited" and int(limits["nofile"]) <= DEFAULT_MAX_OPEN_FILES


# ========== #9 п.5: валидация core_socket ==========


@pytest.mark.asyncio
async def test_core_socket_rejects_arbitrary_paths_and_traversal(tmp_path):
    """Запросы с core_socket вне разрешённого каталога, с path traversal или не core-*.sock отклоняются."""
    allowed_dir = tmp_path / "run"
    allowed_dir.mkdir()
    outside_sock = tmp_path / "outside.sock"
    srv = await asyncio.start_unix_server(lambda r, w: w.close(), path=outside_sock)
    symlink_sock = allowed_dir / "core-symlink.sock"
    symlink_sock.symlink_to(outside_sock)

    script = "def get_metrics(host, port, params):\n    return {'host': host, 'port': port}\n"
    try:
        async with _runtime(allowed_dir / "runner.sock", workers=1) as (_, client):
            for bad_path in (
                str(outside_sock),
                str(allowed_dir / ".." / "outside.sock"),
                str(allowed_dir / "runner.sock"),
                str(symlink_sock),
                "/var/run/docker.sock",
                "relative/core-123.sock",
            ):
                with pytest.raises(TemplateError) as exc_info:
                    await client.run(
                        script,
                        "get_metrics",
                        ["127.0.0.1", 10085, {}],
                        core_socket=bad_path,
                        deadline_seconds=2,
                    )
                assert exc_info.value.code == "invalid_core_socket", bad_path
    finally:
        srv.close()
        await srv.wait_closed()


# ========== #9 п.6: права сокета и SO_PEERCRED ==========


def test_default_socket_mode_is_0660():
    """Режим сокета по умолчанию — 0660 (без world-accessible прав)."""
    args = build_arg_parser().parse_args(["--socket", "/tmp/test.sock"])
    assert args.socket_mode == 0o660


@pytest.mark.asyncio
async def test_server_peercred_rejects_unauthorized_uid(tmp_path):
    """При заданном allowed_uids сервер отклоняет подключения от неразрешённого UID."""
    wrong_uid = os.geteuid() + 1
    sock_path = tmp_path / "peercred.sock"
    async with _runtime(sock_path, workers=1, allowed_uids=frozenset({wrong_uid})) as (_, client):
        with pytest.raises(TemplateError, match="unavailable"):
            await client.allowed_packages(deadline_seconds=2)


@pytest.mark.asyncio
async def test_unix_relay_socket_mode_is_0660(tmp_path):
    """unix_relay выставляет права 0660 вместо 0666."""
    from template_runner.runtime.relay import unix_relay

    sock_path = tmp_path / "core-test.sock"
    async with unix_relay(sock_path, 12345):
        mode = stat.S_IMODE(sock_path.stat().st_mode)
        assert mode == 0o660


# ========== #15: прозрачный retry при протухшем соединении в TemplateClient._idle ==========


@pytest.mark.asyncio
async def test_client_transparently_retries_stale_idle_connection_after_server_restart(tmp_path):
    """После рестарта template_runner клиент прозрачно переподключается вместо падения на протухшем _idle."""
    sock_path = tmp_path / "restart.sock"
    source = "def config2json(v):\n    return {'v': v}\n"

    server1 = TemplateServer(workers=1, queue_limit=2, permitted=frozenset(), max_deadline=5)
    listener1 = await server1.start(sock_path)
    client = TemplateClient(sock_path, connections=2)
    try:
        # Прогреваем соединение — оно попадает в client._idle.
        assert await client.run(source, "config2json", [1], deadline_seconds=2) == {"v": 1}
        assert len(client._idle) == 1

        # Останавливаем первый сервер и поднимаем новый на том же сокете.
        listener1.close()
        await server1.aclose()
        await listener1.wait_closed()
        if sock_path.exists():
            sock_path.unlink()

        server2 = TemplateServer(workers=1, queue_limit=2, permitted=frozenset(), max_deadline=5)
        listener2 = await server2.start(sock_path)
        try:
            # Даже если соединение в _idle ещё не показало at_eof(), запрос должен прозрачно повториться.
            assert await client.run(source, "config2json", [2], deadline_seconds=2) == {"v": 2}
        finally:
            listener2.close()
            await server2.aclose()
            await listener2.wait_closed()
    finally:
        await client.aclose()


@pytest.mark.asyncio
@pytest.mark.parametrize("exc_cls", [EOFError, ConnectionResetError, BrokenPipeError, OSError])
async def test_client_retries_once_when_reused_idle_socket_fails_before_eof(tmp_path, exc_cls):
    """Если idle-соединение с at_eof() == False рвётся при записи/чтении, клиент закрывает его и делает 1 retry на новом."""

    class _BrokenReader:
        def at_eof(self) -> bool:
            return False

        async def readexactly(self, _n: int) -> bytes:
            raise exc_cls("stale peer")

    class _BrokenWriter:
        def __init__(self) -> None:
            self.closed = False

        def is_closing(self) -> bool:
            return self.closed

        def write(self, _data: bytes) -> None:
            pass

        async def drain(self) -> None:
            if exc_cls in (BrokenPipeError, ConnectionResetError):
                raise exc_cls("broken pipe")

        def close(self) -> None:
            self.closed = True

    sock_path = tmp_path / "stale_retry.sock"
    source = "def config2json(v):\n    return {'v': v}\n"
    async with _runtime(sock_path, workers=1) as (_, client):
        broken_writer = _BrokenWriter()
        client._idle.append((_BrokenReader(), broken_writer))  # type: ignore[arg-type]
        assert await client.run(source, "config2json", [42], deadline_seconds=2) == {"v": 42}
        assert broken_writer.closed is True


@pytest.mark.asyncio
async def test_unix_relay_inherits_parent_dir_group(tmp_path, monkeypatch):
    """Ловит EACCES у DynamicUser template_runner: unix_relay обязан перевести группу core-*.sock на группу родителя."""
    from types import SimpleNamespace

    from template_runner.runtime import relay as relay_mod

    sock_path = tmp_path / "core-gidtest.sock"
    chown_calls: list[tuple[Path, int, int]] = []
    real_stat = relay_mod.os.stat

    def fake_stat(p, *args, **kwargs):
        st = real_stat(p, *args, **kwargs)
        if Path(p) == tmp_path:
            return SimpleNamespace(st_gid=10001, st_mode=st.st_mode)
        if Path(p) == sock_path:
            return SimpleNamespace(st_gid=0, st_mode=st.st_mode)
        return st

    monkeypatch.setattr(relay_mod.os, "stat", fake_stat)
    monkeypatch.setattr(relay_mod.os, "chown", lambda p, uid, gid: chown_calls.append((Path(p), uid, gid)))

    async with relay_mod.unix_relay(sock_path, 19999):
        pass

    assert chown_calls == [(sock_path, -1, 10001)]
