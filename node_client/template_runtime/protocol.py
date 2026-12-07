import asyncio
from struct import Struct
from typing import Any

import orjson

MAX_FRAME_SIZE = 32 * 1024 * 1024
_LENGTH = Struct("!I")


class TemplateError(Exception):
    """Отказ исполнения или локального транспорта."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


async def read_payload(reader: asyncio.StreamReader) -> bytes:
    size = _LENGTH.unpack(await reader.readexactly(_LENGTH.size))[0]
    if not 0 < size <= MAX_FRAME_SIZE:
        raise TemplateError("invalid_frame")
    return await reader.readexactly(size)


async def read_frame(reader: asyncio.StreamReader) -> dict[str, Any]:
    try:
        value = orjson.loads(await read_payload(reader))
    except orjson.JSONDecodeError as exc:
        raise TemplateError("invalid_frame") from exc
    if not isinstance(value, dict):
        raise TemplateError("invalid_frame")
    return value


def encode(value: Any) -> bytes:
    try:
        return orjson.dumps(value)
    except orjson.JSONEncodeError as exc:
        raise TemplateError("invalid_value") from exc


async def write_payload(writer: asyncio.StreamWriter, payload: bytes) -> None:
    if len(payload) > MAX_FRAME_SIZE:
        raise TemplateError("frame_too_large")
    writer.write(_LENGTH.pack(len(payload)))
    writer.write(payload)
    await writer.drain()


async def write_frame(writer: asyncio.StreamWriter, value: dict[str, Any]) -> None:
    await write_payload(writer, encode(value))
