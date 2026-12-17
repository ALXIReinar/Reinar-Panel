import asyncio
import math
from struct import Struct
from typing import Any

import orjson

MAX_FRAME_SIZE = 32 * 1024 * 1024
BASE_ALLOWED_PACKAGES = frozenset(
    {
        "json",
        "asyncio",
        "orjson",
        "re",
        "math",
        "jmespath",
        "flatten_json",
    }
)
_LENGTH = Struct("!I")
_INT64_MIN = -(1 << 63)
_UINT64_MAX = (1 << 64) - 1
_MAX_DIAGNOSE_DEPTH = 64
_SAFE_DIAGNOSTIC_KEYS = frozenset({"result", "value", "state", "tuple", "bytes", "error", "detail"})
_KNOWN_TYPE_NAMES: dict[type, str] = {
    type(None): "NoneType",
    bool: "bool",
    int: "int",
    float: "float",
    str: "str",
    bytes: "bytes",
    bytearray: "bytearray",
    memoryview: "memoryview",
    list: "list",
    tuple: "tuple",
    dict: "dict",
    set: "set",
    frozenset: "frozenset",
    complex: "complex",
    object: "object",
}


def _safe_type_name(obj: Any) -> str:
    """Возвращает фиксированное имя встроенного типа или нейтральную метку, чтобы не раскрывать имена классов скрипта."""
    return _KNOWN_TYPE_NAMES.get(type(obj), "custom_object")


class TemplateError(Exception):
    """Отказ исполнения или локального транспорта."""

    def __init__(self, code: str, *, detail: str | None = None):
        self.code = code
        self.detail = detail
        super().__init__(code)


def diagnose_json_error(
    obj: Any,
    path: str = "$",
    *,
    strict: bool = False,
    _seen: set[int] | None = None,
    _depth: int = 0,
) -> str | None:
    """
    Находит первый несовместимый с JSON-контрактом узел, не раскрывая пользовательских значений, ключей и типов.

    При strict=True допускаются только точные JSON-типы (None, bool, int64, конечный float, str, list, dict[str, ...]);
    кортежи и подклассы встроенных типов отклоняются до сериализации orjson.
    """
    if _depth > _MAX_DIAGNOSE_DEPTH:
        return f"{path}: превышена максимальная глубина вложенности"
    obj_type = type(obj)
    if obj is None or (obj_type is bool if strict else isinstance(obj, bool)):
        return None
    if obj_type is str if strict else isinstance(obj, str):
        return None
    if obj_type is int if strict else isinstance(obj, int):
        if not (_INT64_MIN <= obj <= _UINT64_MAX):
            return f"{path}: int вне 64-битного диапазона"
        return None
    if obj_type is float:
        if not math.isfinite(obj):
            return f"{path}: недопустимый float"
        return None
    is_dict = obj_type is dict if strict else isinstance(obj, dict)
    is_seq = obj_type is list if strict else isinstance(obj, (list, tuple))
    if is_dict or is_seq:
        seen = _seen if _seen is not None else set()
        obj_id = id(obj)
        if obj_id in seen:
            return f"{path}: циклическая ссылка ({_safe_type_name(obj)})"
        seen.add(obj_id)
        try:
            if is_dict:
                for key, value in obj.items():
                    if type(key) is not str:
                        return f"{path}: ключ типа {_safe_type_name(key)}, ожидается str"
                    safe_key = key if key in _SAFE_DIAGNOSTIC_KEYS else "<key>"
                    if problem := diagnose_json_error(
                        value, f"{path}.{safe_key}", strict=strict, _seen=seen, _depth=_depth + 1
                    ):
                        return problem
                return None
            for index, item in enumerate(obj):
                if problem := diagnose_json_error(
                    item, f"{path}[{index}]", strict=strict, _seen=seen, _depth=_depth + 1
                ):
                    return problem
            return None
        finally:
            seen.discard(obj_id)
    return f"{path}: неподдерживаемый тип {_safe_type_name(obj)}"


async def read_payload(reader: asyncio.StreamReader, *, frame_timeout: float | None = None) -> bytes:
    first = await reader.readexactly(1)
    if frame_timeout is None:
        rest = await reader.readexactly(_LENGTH.size - 1)
        size = _LENGTH.unpack(first + rest)[0]
        if not 0 < size <= MAX_FRAME_SIZE:
            raise TemplateError("invalid_frame")
        return await reader.readexactly(size)

    async with asyncio.timeout(frame_timeout):
        rest = await reader.readexactly(_LENGTH.size - 1)
        size = _LENGTH.unpack(first + rest)[0]
        if not 0 < size <= MAX_FRAME_SIZE:
            raise TemplateError("invalid_frame")
        return await reader.readexactly(size)


async def read_frame(reader: asyncio.StreamReader, *, frame_timeout: float | None = None) -> dict[str, Any]:
    try:
        value = orjson.loads(await read_payload(reader, frame_timeout=frame_timeout))
    except orjson.JSONDecodeError as exc:
        raise TemplateError("invalid_frame") from exc
    if not isinstance(value, dict):
        raise TemplateError("invalid_frame")
    return value


def encode(value: Any) -> bytes:
    try:
        return orjson.dumps(value)
    except orjson.JSONEncodeError as exc:
        detail = diagnose_json_error(value) or "ошибка сериализации JSON"
        raise TemplateError("invalid_value", detail=detail) from exc


async def write_payload(writer: asyncio.StreamWriter, payload: bytes) -> None:
    if len(payload) > MAX_FRAME_SIZE:
        raise TemplateError("frame_too_large")
    writer.write(_LENGTH.pack(len(payload)))
    writer.write(payload)
    await writer.drain()


async def write_frame(writer: asyncio.StreamWriter, value: dict[str, Any]) -> None:
    await write_payload(writer, encode(value))
