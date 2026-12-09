import asyncio
import os
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from pathlib import Path

Connection = tuple[asyncio.StreamReader, asyncio.StreamWriter]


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
        # Сокет лежит в RuntimeDirectory с правами 0750; 0666 нужен для connect() от DynamicUser.
        os.chmod(path, 0o666)  # nosemgrep
        yield
    finally:
        await relay.close(listener)
        with suppress(FileNotFoundError):
            os.unlink(path)


@asynccontextmanager
async def loopback_relay(path: str):
    relay = Relay(lambda: asyncio.open_unix_connection(path))
    listener = await asyncio.start_server(relay.forward, host="127.0.0.1", port=0)
    try:
        yield listener.sockets[0].getsockname()[1]
    finally:
        await relay.close(listener)
