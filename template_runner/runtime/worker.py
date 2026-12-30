import asyncio
import os
import socket
import sys
from base64 import b64encode
from contextlib import AsyncExitStack
from pathlib import Path
from typing import Any

import orjson

from template_runner.core import protocol
from template_runner.core.protocol import TemplateError, encode, read_frame, read_payload, write_frame, write_payload
from template_runner.runtime.execution import execute
from template_runner.runtime.process_limits import apply_resource_limits, restrict_process_creation
from template_runner.runtime.relay import CORE_SOCKET_DIR_ENV_VAR, loopback_relay, validate_core_socket_path

_CORE_HOST_POSITION = {"bulk_add_users": 1, "bulk_delete_users": 1, "get_metrics": 0}
_BATCH_PREFIX = b'{"result":['
_BATCH_SUFFIX = b"]}"
_BATCH_NULL = b"null"
_BATCH_WRAPPER_OVERHEAD = len(_BATCH_PREFIX) + len(_BATCH_SUFFIX)


def _encode_prepare_sub_batch(result: list[Any]) -> bytes:
    """Упаковывает результаты prepare_sub поэлементно с бюджетом MAX_FRAME_SIZE без полного промежуточного буфера."""
    count = len(result)
    base_size = _BATCH_WRAPPER_OVERHEAD + (count * len(_BATCH_NULL) + max(0, count - 1))
    if base_size > protocol.MAX_FRAME_SIZE:
        raise TemplateError("frame_too_large")
    current_size = base_size
    parts: list[bytes | memoryview] = [_BATCH_PREFIX]
    for index, item in enumerate(result):
        if index:
            parts.append(b",")
        if item is None:
            parts.append(_BATCH_NULL)
            continue
        try:
            # Кодируем один элемент в обёртке {"result":[item]}: проверяет глубину за один проход без двойной сериализации.
            wrapped = encode({"result": [item]})
        except TemplateError:
            parts.append(_BATCH_NULL)
            continue
        item_len = len(wrapped) - _BATCH_WRAPPER_OVERHEAD
        delta = item_len - len(_BATCH_NULL)
        if current_size + delta <= protocol.MAX_FRAME_SIZE:
            parts.append(memoryview(wrapped)[len(_BATCH_PREFIX) : -len(_BATCH_SUFFIX)])
            current_size += delta
        else:
            parts.append(_BATCH_NULL)
    parts.append(_BATCH_SUFFIX)
    return b"".join(parts)


def _encode_result(entrypoint: str, batch: bool, result: Any) -> bytes:
    if isinstance(result, bytes):
        encoded_bytes = encode({"result": b64encode(result).decode("ascii"), "bytes": True})
        if len(encoded_bytes) > protocol.MAX_FRAME_SIZE:
            raise TemplateError("frame_too_large")
        return encoded_bytes
    if batch and entrypoint == "prepare_sub" and isinstance(result, list):
        return _encode_prepare_sub_batch(result)
    encoded = encode({"result": result})
    if len(encoded) > protocol.MAX_FRAME_SIZE:
        raise TemplateError("frame_too_large")
    return encoded


async def main(fd: int, permitted: frozenset[str], core_socket_dir: Path | None = None) -> None:
    reader, writer = await asyncio.open_connection(sock=socket.socket(fileno=fd))
    try:
        await write_frame(writer, {"ready": True})
        while True:
            request = await read_frame(reader)
            payload = await read_payload(reader)
            try:
                args = orjson.loads(payload)
                entrypoint = request["entrypoint"]
                batch = request.get("batch", False)
                async with AsyncExitStack() as resources:
                    path = request.get("core_socket")
                    if path is not None:
                        if entrypoint not in _CORE_HOST_POSITION:
                            raise TemplateError("invalid_core_socket")
                        validated_path = validate_core_socket_path(path, core_socket_dir)
                        index = _CORE_HOST_POSITION[entrypoint]
                        port = await resources.enter_async_context(
                            loopback_relay(validated_path, allowed_dir=core_socket_dir)
                        )
                        args[index : index + 2] = ["127.0.0.1", port]
                    execution = execute(
                        request["source"],
                        entrypoint,
                        args,
                        libraries=request["libraries"],
                        permitted=permitted,
                        batch=batch,
                        return_state=request.get("return_state", False),
                        scope_id=request.get("scope"),
                        validate=request.get("validate", False),
                    )
                    # Даже синхронный скрипт не должен задерживать свой сетевой прокси.
                    result = await asyncio.to_thread(asyncio.run, execution) if path is not None else await execution
                encoded_response = _encode_result(entrypoint, batch, result)
                await write_payload(writer, encoded_response)
            except TemplateError as exc:
                error_frame: dict[str, Any] = {"error": exc.code}
                if exc.detail:
                    error_frame["detail"] = exc.detail
                await write_frame(writer, error_frame)
            except KeyError:
                await write_frame(writer, {"error": "missing_input_key"})
            except Exception:
                # Исключения скриптов могут содержать данные пользователей и параметры ядра.
                await write_frame(writer, {"error": "script_failed"})
    except (EOFError, ConnectionError):
        pass
    finally:
        writer.close()
        await writer.wait_closed()


if __name__ == "__main__":
    apply_resource_limits()
    restrict_process_creation()
    raw_core_dir = os.environ.get(CORE_SOCKET_DIR_ENV_VAR)
    asyncio.run(main(int(sys.argv[1]), frozenset(sys.argv[2:]), Path(raw_core_dir) if raw_core_dir else None))
