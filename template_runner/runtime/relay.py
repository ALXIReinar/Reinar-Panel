import asyncio
import os
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from template_runner.core.protocol import TemplateError

CORE_SOCKET_DIR_ENV_VAR = "TEMPLATE_RUNNER_CORE_SOCKET_DIR"
Connection = tuple[asyncio.StreamReader, asyncio.StreamWriter]


def validate_core_socket_path(raw_path: object, allowed_dir: Path | None) -> Path:
    """Проверяет, что core_socket является прямым Unix-сокетом core-*.sock внутри разрешённого каталога."""
    if allowed_dir is None or not isinstance(raw_path, str) or not raw_path or "\x00" in raw_path:
        raise TemplateError("invalid_core_socket")
    candidate = Path(raw_path)
    if not candidate.is_absolute() or ".." in candidate.parts or candidate.is_symlink():
        raise TemplateError("invalid_core_socket")
    try:
        base = allowed_dir.resolve()
        resolved = candidate.resolve()
    except OSError as exc:
        raise TemplateError("invalid_core_socket") from exc
    if resolved.parent != base or not resolved.name.startswith("core-") or resolved.suffix != ".sock":
        raise TemplateError("invalid_core_socket")
    if not resolved.is_socket():
        raise TemplateError("invalid_core_socket")
    return resolved


async def _copy(source: asyncio.StreamReader, target: asyncio.StreamWriter) -> None:
    while block := await source.read(64 * 1024):
        target.write(block)
        await target.drain()
    if target.can_write_eof():
        target.write_eof()


class Relay:
    def __init__(self, connect: Callable[[], Awaitable[Connection]]):
        self.connect = connect
        self.active: set[asyncio.Task] = set()

    async def forward(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self.active.add(task)
        downstream = None
        flows: list[asyncio.Task] = []
        try:
            incoming, downstream = await self.connect()
            flows.append(asyncio.create_task(_copy(reader, downstream)))
            flows.append(asyncio.create_task(_copy(incoming, writer)))
            await asyncio.gather(*flows)
        except OSError:
            pass
        finally:
            for flow in flows:
                flow.cancel()
            writer.close()
            if downstream is not None:
                downstream.close()
            await asyncio.gather(*flows, return_exceptions=True)
            if task is not None:
                self.active.discard(task)

    async def close(self, listener: asyncio.Server) -> None:
        listener.close()
        active = tuple(self.active)
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)
        await listener.wait_closed()


@asynccontextmanager
async def unix_relay(path: Path, port: int):
    relay = Relay(lambda: asyncio.open_connection("127.0.0.1", port))
    listener = await asyncio.start_unix_server(relay.forward, path=path)
    try:
        # Наследуем группу каталога сокета (например, reinar-node-templates при DynamicUser=true),
        # чтобы изолированный template_runner мог подключиться к 0660-сокету, созданному от root.
        parent_gid = os.stat(path.parent).st_gid
        if os.stat(path).st_gid != parent_gid:
            with suppress(PermissionError):
                os.chown(path, -1, parent_gid)
        # Групповой IPC-сокет между node_client и template_runner без world-прав.
        os.chmod(path, 0o660)  # nosemgrep -- групповой доступ к сокету ретрансляции ядра (без world-прав)
        yield
    finally:
        await relay.close(listener)
        with suppress(FileNotFoundError):
            os.unlink(path)


@asynccontextmanager
async def loopback_relay(path: str | Path, *, allowed_dir: Path | None = None):
    validated = validate_core_socket_path(str(path), allowed_dir)
    relay = Relay(lambda: asyncio.open_unix_connection(str(validated)))
    listener = await asyncio.start_server(relay.forward, host="127.0.0.1", port=0)
    try:
        yield listener.sockets[0].getsockname()[1]
    finally:
        await relay.close(listener)
