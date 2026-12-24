import ast
import inspect
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from functools import lru_cache
from types import CodeType
from typing import Any

from template_runner.core.protocol import TemplateError, diagnose_json_error
from template_runner.runtime.compiler import TemplateCompiler

_COMPILE = lru_cache(maxsize=128)(TemplateCompiler._get_compiled_code)
_SCOPES: OrderedDict[tuple[str, str, str | None], dict] = OrderedDict()
_LEGACY_DICT_METHODS = frozenset({"get", "keys", "items", "values", "setdefault", "popitem"})
_NON_LIST_LITERAL_RETURNS = (
    ast.Dict,
    ast.Constant,
    ast.Set,
    ast.JoinedStr,
    ast.Tuple,
    ast.DictComp,
    ast.SetComp,
    ast.GeneratorExp,
)
_FUNCTION_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_NESTED_SCOPES = (*_FUNCTION_SCOPES, ast.ClassDef, *_COMPREHENSIONS)


# Та же логика областей видимости продублирована в web/db/verify_batch_contracts.py: сид работает без template_runner.
def _enclosing_parts(node: ast.AST) -> list[ast.AST]:
    """Части вложенной области, которые вычисляются в объемлющей области."""
    if isinstance(node, _COMPREHENSIONS):
        return [node.generators[0].iter]
    if isinstance(node, ast.ClassDef):
        return [*node.decorator_list, *node.bases, *node.keywords]
    if isinstance(node, _FUNCTION_SCOPES):
        parts: list[ast.AST] = [*node.args.defaults, *(item for item in node.args.kw_defaults if item is not None)]
        if not isinstance(node, ast.Lambda):
            parts.extend(node.decorator_list)
        return parts
    return []


def _own_scope_nodes(roots: Iterable[ast.AST]) -> Iterator[ast.AST]:
    """Обходит узлы одной области видимости, не заходя в тела вложенных функций, классов и генераторов."""
    stack = list(roots)
    while stack:
        node = stack.pop()
        yield node
        stack.extend(_enclosing_parts(node) if isinstance(node, _NESTED_SCOPES) else ast.iter_child_nodes(node))


def _binds_in_own_scope(roots: Iterable[ast.AST], name: str, *, include_del: bool = True) -> bool:
    """Проверяет, связывает ли текущая область имя новой привязкой без global/nonlocal."""
    bound = False
    for child in _own_scope_nodes(roots):
        if isinstance(child, (ast.Global, ast.Nonlocal)) and name in child.names:
            return False
        if isinstance(child, ast.Name) and child.id == name:
            if isinstance(child.ctx, ast.Store) or (include_del and isinstance(child.ctx, ast.Del)):
                bound = True
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and child.name == name:
            bound = True
        elif isinstance(child, ast.alias) and (child.asname or child.name.partition(".")[0]) == name:
            bound = True
        elif isinstance(child, ast.ExceptHandler) and child.name == name:
            bound = True
        elif isinstance(child, (ast.MatchAs, ast.MatchStar)) and child.name == name:
            bound = True
        elif isinstance(child, ast.MatchMapping) and child.rest == name:
            bound = True
    return bound


def _scope_binds(node: ast.AST, name: str) -> bool:
    """Проверяет, связывает ли вложенная область имя собственной локальной переменной."""
    if isinstance(node, _COMPREHENSIONS):
        return any(
            isinstance(target, ast.Name) and target.id == name
            for generator in node.generators
            for target in ast.walk(generator.target)
        )
    if isinstance(node, _FUNCTION_SCOPES):
        args = node.args
        params = [*args.posonlyargs, *args.args, *args.kwonlyargs, args.vararg, args.kwarg]
        if any(param is not None and param.arg == name for param in params):
            return True
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return False
    return _binds_in_own_scope(node.body, name)


def _parameter_references(fn: ast.FunctionDef | ast.AsyncFunctionDef, name: str) -> Iterator[ast.AST]:
    """Обходит тело fn, пропуская вложенные области, где name связано собственной переменной."""
    stack: list[ast.AST] = list(fn.body)
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, _NESTED_SCOPES) and _scope_binds(node, name):
            stack.extend(_enclosing_parts(node))
        else:
            stack.extend(ast.iter_child_nodes(node))


async def _call(function: Callable, args: list[Any]) -> Any:
    result = function(*args)
    if inspect.isawaitable(result):
        return await result
    return result


def _initialize(code: CodeType, libraries: str | None) -> dict:
    scope = TemplateCompiler._prepare_globals(libraries)
    try:
        # Код запускается внутри процесса исполнителя после проверки AST и допуска библиотек.
        exec(code, scope, scope)
    except TemplateError:
        raise
    except Exception as exc:
        # Ошибка инициализации верхнего уровня (включая KeyError) не должна маскироваться под missing_input_key.
        raise TemplateError("script_failed") from exc
    return scope


def _entrypoint(scope: dict, name: str) -> Callable:
    function = scope.get(name)
    if not callable(function):
        raise TemplateError("entrypoint_missing")
    return function


def _validate_batch_signature(function: Callable, entrypoint: str) -> None:
    if entrypoint == "transform" and inspect.iscoroutinefunction(function):
        raise TemplateError("invalid_signature")
    try:
        signature = inspect.signature(function)
        signature.bind([])
    except (TypeError, ValueError) as exc:
        raise TemplateError("invalid_signature") from exc
    positional = sum(
        param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        for param in signature.parameters.values()
    )
    has_vararg = any(param.kind is inspect.Parameter.VAR_POSITIONAL for param in signature.parameters.values())
    if positional > 1 or (not has_vararg and positional != 1):
        raise TemplateError("invalid_signature")


def _top_level_entrypoint_def(tree: ast.Module, entrypoint: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """Возвращает фактически действующее верхнеуровневое определение entrypoint (последнее без переопределения ниже)."""
    fn: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == entrypoint:
            fn = node
        elif fn is not None and _binds_in_own_scope([node], entrypoint):
            fn = None
    return fn


def _validate_static_batch_body(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
    """Отклоняет явные однопользовательские обращения к аргументу и отсутствие возврата списка."""
    first_arg = (fn.args.posonlyargs + fn.args.args)[0].arg if (fn.args.posonlyargs or fn.args.args) else None
    # Если параметр переназначается в теле (например, for users in users:), оставляем проверку типа элемента рантайму.
    if first_arg and not _binds_in_own_scope(fn.body, first_arg, include_del=False):
        for node in _parameter_references(fn, first_arg):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == first_arg:
                if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                    raise TemplateError("invalid_batch_result")
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == first_arg
                and node.func.attr in _LEGACY_DICT_METHODS
            ):
                raise TemplateError("invalid_batch_result")
    if any(isinstance(node, (ast.Yield, ast.YieldFrom)) for node in _own_scope_nodes(fn.body)):
        raise TemplateError("invalid_batch_result")
    returns = [node for node in _own_scope_nodes(fn.body) if isinstance(node, ast.Return) and node.value is not None]
    if not returns or all(isinstance(node.value, _NON_LIST_LITERAL_RETURNS) for node in returns):
        raise TemplateError("invalid_batch_result")


def _validate_static_batch_contract(source: str, entrypoint: str) -> None:
    """Проверяет AST и пакетный контракт без импорта node-only библиотек."""
    tree = ast.parse(source)
    fn = _top_level_entrypoint_def(tree, entrypoint)
    if fn is None:
        raise TemplateError("entrypoint_missing")
    if entrypoint == "transform" and isinstance(fn, ast.AsyncFunctionDef):
        raise TemplateError("invalid_signature")
    positional = len(fn.args.posonlyargs) + len(fn.args.args)
    required = positional - len(fn.args.defaults)
    has_vararg = fn.args.vararg is not None
    has_required_kwonly = any(default is None for default in fn.args.kw_defaults)
    if required > 1 or positional > 1 or (not has_vararg and positional != 1) or has_required_kwonly:
        raise TemplateError("invalid_signature")
    _validate_static_batch_body(fn)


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
    validate: bool | str = False,
) -> Any:
    code = _COMPILE(source)
    if validate == "static":
        if batch:
            if entrypoint not in ("prepare_sub", "transform"):
                raise TemplateError("invalid_batch")
            _validate_static_batch_contract(source, entrypoint)
        return None
    declared = {name.strip().partition(".")[0] for name in (libraries or "").split(",") if name.strip()}
    if not declared <= (permitted | TemplateCompiler.allowed_packages):
        raise TemplateError("dependency_denied")
    if scope_id is None or validate:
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
        function = _entrypoint(scope, entrypoint)
        if batch:
            if entrypoint not in ("prepare_sub", "transform"):
                raise TemplateError("invalid_batch")
            _validate_batch_signature(function, entrypoint)
            if (fn := _top_level_entrypoint_def(ast.parse(source), entrypoint)) is not None:
                _validate_static_batch_body(fn)
        return None
    if not batch:
        result = await _call(_entrypoint(scope, entrypoint), args)
        if return_state:
            state = args[-1]
            if type(state) is not dict:
                detail = diagnose_json_error(state, "$.result.state", strict=True) or "$.result.state: ожидается dict"
                raise TemplateError("invalid_value", detail=detail)
            if problem := diagnose_json_error(state, "$.result.state", strict=True):
                raise TemplateError("invalid_value", detail=problem)
            return {"value": result, "state": state, "tuple": isinstance(result, tuple)}
        return result

    if entrypoint not in ("prepare_sub", "transform") or len(args) != 1 or not isinstance(args[0], list):
        raise TemplateError("invalid_batch")
    function = _entrypoint(scope, entrypoint)
    _validate_batch_signature(function, entrypoint)
    records = args[0]
    expected_len = len(records)
    results = await _call(function, [records])
    if not isinstance(results, list) or len(results) != expected_len:
        raise TemplateError("invalid_batch_result")
    return results
