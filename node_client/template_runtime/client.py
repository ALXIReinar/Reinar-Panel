import asyncio
import time
from base64 import b64decode
from collections.abc import Sequence
from hashlib import sha256
from os import PathLike
from typing import Any

from node_client.template_runtime.protocol import TemplateError, encode, read_frame, write_frame, write_payload


class TemplateClient:
    """Асинхронный клиент. Одно задание в полёте на соединение."""

    def __init__(self, socket_path: str | PathLike[str], *, connections: int = 4):
        if connections < 1:
            raise ValueError("Нужно хотя бы одно соединение")
        self.socket_path = socket_path
        self._slots = asyncio.Semaphore(connections)
        self._idle: list[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = []
        self._closed = False

    async def aclose(self) -> None:
        self._closed = True
        while self._idle:
            _, writer = self._idle.pop()
            writer.close()

    async def run(
        self,
        script: str,
        entrypoint: str,
        args: Sequence[Any],
        *,
        libraries: str | None = None,
        deadline_seconds: float,
        batch: bool = False,
        return_state: bool = False,
        scope: str | None = None,
        validate: bool = False,
        core_socket: str | None = None,
    ) -> Any:
        """В режиме batch args содержит один элемент со списком записей."""
        deadline = time.monotonic() + deadline_seconds
        if self._closed:
            raise TemplateError("unavailable")
        try:
            async with asyncio.timeout(deadline_seconds), self._slots:
                return await self._request(
                    script,
                    {
                        "script_id": sha256(script.encode()).hexdigest(),
                        "entrypoint": entrypoint,
                        "libraries": libraries,
                        "deadline": deadline,
                        "batch": batch,
                        "return_state": return_state,
                        "scope": scope,
                        "validate": validate,
                        "core_socket": core_socket,
                    },
                    encode(list(args)),
                )
        except TimeoutError as exc:
            raise TemplateError("timeout") from exc
        except (OSError, EOFError) as exc:
            raise TemplateError("unavailable") from exc

    async def _request(self, script: str, request: dict[str, Any], payload: bytes) -> Any:
        reader, writer = await self._connection()
        reusable = False
        try:
            await write_frame(writer, request)
            await write_payload(writer, payload)
            response = await read_frame(reader)
            if response.get("error") == "source_required":
                await write_frame(writer, {"source": script})
                response = await read_frame(reader)
            reusable = True
            if error := response.get("error"):
                raise TemplateError(error)
            result = response["result"]
            if response.get("bytes"):
                return b64decode(result, validate=True)
            return result
        finally:
            if reusable and not self._closed:
                self._idle.append((reader, writer))
            else:
                writer.close()

    async def _connection(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        while self._idle:
            reader, writer = self._idle.pop()
            if not reader.at_eof() and not writer.is_closing():
                return reader, writer
            writer.close()
        return await asyncio.open_unix_connection(self.socket_path)
