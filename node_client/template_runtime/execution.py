import inspect
from collections import OrderedDict
from collections.abc import Callable
from functools import lru_cache
from types import CodeType
from typing import Any

from node_client.api.sandbox.compiler import TemplateCompiler
from node_client.template_runtime.protocol import TemplateError

_COMPILE = lru_cache(maxsize=128)(TemplateCompiler._get_compiled_code)
_SUB_ARGS = ("user_obj", "config_link", "n_address", "n_title")
_SCOPES: OrderedDict[tuple[str, str, str | None], dict] = OrderedDict()


async def _call(function: Callable, args: list[Any]) -> Any:
    result = function(*args)
    if inspect.isawaitable(result):
        return await result
    return result


async def _legacy_subscription(code: CodeType, scope: dict, libraries: str | None, records: list) -> list:
    results = []
    for index, record in enumerate(records):
        try:
            if index:
                scope = _initialize(code, libraries)
            args = [record[name] for name in _SUB_ARGS]
            results.append(await _call(_entrypoint(scope, "prepare_sub"), args))
        except Exception:
            # Локация с ошибкой не отменяет выдачу остальных локаций.
            results.append(None)
    return results


def _initialize(code: CodeType, libraries: str | None) -> dict:
    scope = TemplateCompiler._prepare_globals(libraries)
    # Код запускается внутри процесса исполнителя, после проверки AST и допуска библиотек.
    exec(code, scope, scope)
    return scope


def _entrypoint(scope: dict, name: str) -> Callable:
    function = scope.get(name)
    if not callable(function):
        raise TemplateError("entrypoint_missing")
    return function


async def execute(
    source: str,
    entrypoint: str,
    args: list[Any],
    *,
    libraries: str | None,
    permitted: frozenset[str],
    batch: bool = False,
    return_state: bool = False,
    scope_id: str | None = None,
    validate: bool = False,
) -> Any:
    code = _COMPILE(source)
    declared = {name.strip().partition(".")[0] for name in (libraries or "").split(",") if name.strip()}
    if not declared <= (permitted | TemplateCompiler.allowed_packages):
        raise TemplateError("dependency_denied")
    if scope_id is None:
        scope = _initialize(code, libraries)
    else:
        key = (scope_id, source, libraries)
        cached_scope = _SCOPES.get(key)
        if cached_scope is None:
            cached_scope = _initialize(code, libraries)
            _SCOPES[key] = cached_scope
        _SCOPES.move_to_end(key)
        if len(_SCOPES) > 512:
            _SCOPES.popitem(last=False)
        scope = cached_scope
    if validate:
        if not batch or not callable(scope.get(f"{entrypoint}_batch")):
            _entrypoint(scope, entrypoint)
        return None
    if not batch:
        result = await _call(_entrypoint(scope, entrypoint), args)
        return {"value": result, "state": args[-1], "tuple": isinstance(result, tuple)} if return_state else result

    if entrypoint not in ("prepare_sub", "transform") or len(args) != 1 or not isinstance(args[0], list):
        raise TemplateError("invalid_batch")
    records = args[0]
    native = scope.get(f"{entrypoint}_batch")
    if callable(native):
        results = await _call(native, [records])
        if not isinstance(results, list) or len(results) != len(records):
            raise TemplateError("invalid_batch_result")
        return results
    if entrypoint == "prepare_sub":
        return await _legacy_subscription(code, scope, libraries, records)
    transform = _entrypoint(scope, entrypoint)
    return [await _call(transform, [record]) for record in records]
