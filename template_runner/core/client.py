import argparse
import asyncio
import sys
import time
from base64 import b64decode
from collections.abc import Sequence
from hashlib import sha256
from os import PathLike
from typing import Any

from template_runner.core.protocol import TemplateError, encode, read_frame, write_frame, write_payload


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
        validate: bool | str = False,
        core_socket: str | None = None,
    ) -> Any:
        """В режиме batch args содержит один элемент со списком записей."""
        return await self._call(
            script,
            {
                "script_id": sha256(script.encode()).hexdigest(),
                "entrypoint": entrypoint,
                "libraries": libraries,
                "batch": batch,
                "return_state": return_state,
                "scope": scope,
                "validate": validate,
                "core_socket": core_socket,
            },
            args,
            deadline_seconds,
        )

    async def allowed_packages(self, *, deadline_seconds: float) -> list[str]:
        """Возвращает действующий список разрешённых пакетов исполнителя."""
        return await self._call("", {"operation": "allowed_packages"}, [], deadline_seconds)

    async def check_ready(self, *, deadline_seconds: float = 5.0) -> list[str]:
        """Проверяет, что по сокету отвечает новый пакетный исполнитель template_runner."""
        end = time.monotonic() + deadline_seconds
        packages = await self.allowed_packages(deadline_seconds=deadline_seconds)
        if not isinstance(packages, list) or "json" not in packages:
            raise TemplateError("invalid_value", detail="allowed_packages")
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise TemplateError("timeout")
        probe = "def transform(users):\n    return [len(users) for _ in users]\n"
        result = await self.run(
            probe,
            "transform",
            [[{"user_uuid": "a"}, {"user_uuid": "b"}]],
            deadline_seconds=remaining,
            batch=True,
        )
        if result != [2, 2]:
            raise TemplateError("invalid_batch_result", detail="пакетный контракт transform(users) не подтверждён")
        return packages

    async def _call(self, script: str, request: dict[str, Any], args: Sequence[Any], deadline_seconds: float) -> Any:
        deadline = time.monotonic() + deadline_seconds
        if self._closed:
            raise TemplateError("unavailable")
        try:
            async with asyncio.timeout(deadline_seconds), self._slots:
                request["deadline"] = deadline
                return await self._request(script, request, encode(list(args)))
        except TimeoutError as exc:
            raise TemplateError("timeout") from exc
        except (OSError, EOFError) as exc:
            raise TemplateError("unavailable") from exc

    async def _request(self, script: str, request: dict[str, Any], payload: bytes) -> Any:
        force_new = False
        while True:
            reader, writer, reused = await self._connection(force_new=force_new)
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
                    raise TemplateError(error, detail=response.get("detail"))
                result = response["result"]
                if response.get("bytes"):
                    return b64decode(result, validate=True)
                return result
            except (EOFError, OSError):
                if not reused or force_new:
                    raise
                force_new = True
            finally:
                if reusable and not self._closed:
                    self._idle.append((reader, writer))
                else:
                    writer.close()

    async def _connection(self, *, force_new: bool = False) -> tuple[asyncio.StreamReader, asyncio.StreamWriter, bool]:
        if not force_new:
            while self._idle:
                reader, writer = self._idle.pop()
                if not reader.at_eof() and not writer.is_closing():
                    return reader, writer, True
                writer.close()
        reader, writer = await asyncio.open_unix_connection(self.socket_path)
        return reader, writer, False


async def _run_readiness_check(socket_path: str, deadline_seconds: float) -> int:
    client = TemplateClient(socket_path)
    try:
        await client.check_ready(deadline_seconds=deadline_seconds)
    except TemplateError as error:
        detail = f" ({error.detail})" if error.detail else ""
        print(f"template_runner не готов на {socket_path}: {error.code}{detail}", file=sys.stderr)
        return 1
    finally:
        await client.aclose()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверка готовности исполнителя template_runner")
    parser.add_argument("--check", dest="socket", required=True, help="Путь к Unix-сокету template_runner")
    parser.add_argument("--deadline", type=float, default=5.0, help="Таймаут проверки в секундах")
    parsed_args = parser.parse_args()
    sys.exit(asyncio.run(_run_readiness_check(parsed_args.socket, parsed_args.deadline)))
