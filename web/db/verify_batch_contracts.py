"""
Проверка совместимости сохранённых скриптов шаблонов в БД с пакетным контрактом template_runner.

Использование перед обновлением:
    python -m web.db.verify_batch_contracts --pre-seed [--socket /run/reinar-template/runner.sock]
Без --pre-seed проверяется текущее состояние БД.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import os
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote

import orjson
from asyncpg import Connection, create_pool

from web.sub.template_inputs import urlsafe_address

if TYPE_CHECKING:
    from template_runner import TemplateClient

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
_PROBE_USERS = (
    ("00000000-0000-4000-8000-000000000001", "1"),
    ("00000000-0000-4000-8000-000000000002", "2"),
)


@dataclass(frozen=True)
class ContractViolation:
    table: str
    record_id: int
    template_id: int
    template_title: str
    cursor: str | None
    reason: str

    def format_line(self) -> str:
        target = f"{self.table}[id={self.record_id}]"
        cursor_part = f" cursor={self.cursor}" if self.cursor else ""
        return f"- {target} шаблон #{self.template_id} '{self.template_title}'{cursor_part}: {self.reason}"


@dataclass(frozen=True)
class ContractCheckReport:
    violations: list[ContractViolation]
    unverified: list[ContractViolation]
    verified_count: int
    missing_probe_data: list[ContractViolation] = field(default_factory=list)


_CONTRACT_VIOLATION_CODES = frozenset(
    {"invalid_batch_result", "invalid_signature", "entrypoint_missing", "invalid_batch", "invalid_value"}
)


def _declared_libraries(libs: str | None) -> set[str]:
    return {name.strip().partition(".")[0] for name in (libs or "").split(",") if name.strip()}


def _effective_template_field(seed_tpl: dict[str, Any] | None, field: str, db_value: Any) -> Any:
    if seed_tpl is not None and field in seed_tpl:
        return seed_tpl[field]
    return db_value


def _build_sub_plan_groups(
    locations: list[dict[str, Any]],
) -> tuple[dict[int, list[list[dict[str, Any]]]], dict[int, list[dict[str, Any]]]]:
    """
    Собирает пачки локаций по тем же фильтрам и ключу группировки, что у рабочего sub:
    видимые локации активных нод группируются по (sub_plan_id, eff_script, eff_libs) среди всех шаблонов;
    скрытые, неактивные и непривязанные локации проверяются одиночными пачками.
    """
    visible_by_key: dict[tuple[int, str | None, str | None], list[dict[str, Any]]] = {}
    visible_loc_ids: set[int] = set()
    by_tmp: dict[int, list[dict[str, Any]]] = {}
    for loc in locations:
        by_tmp.setdefault(loc["tmp_id"], []).append(loc)
        plan_id = loc["sub_plan_id"]
        if plan_id is not None and loc["user_visible"] and loc["node_is_active"] and loc["eff_script"] is not None:
            key = (plan_id, loc["eff_script"], loc["eff_libs"])
            visible_by_key.setdefault(key, []).append(loc)
            visible_loc_ids.add(loc["id"])

    groups_by_tmp: dict[int, list[list[dict[str, Any]]]] = {}
    seen_keys_by_tmp: dict[int, set[tuple[int, ...]]] = {}
    for group in visible_by_key.values():
        ordered = sorted(group, key=lambda item: item["id"])
        sig = tuple(item["id"] for item in ordered)
        for tmp_id in {item["tmp_id"] for item in ordered}:
            seen = seen_keys_by_tmp.setdefault(tmp_id, set())
            if sig not in seen:
                seen.add(sig)
                groups_by_tmp.setdefault(tmp_id, []).append(ordered)

    for tmp_id, tmp_locs in by_tmp.items():
        seen = seen_keys_by_tmp.setdefault(tmp_id, set())
        for loc in tmp_locs:
            if loc["id"] not in visible_loc_ids:
                sig = (loc["id"],)
                if sig not in seen:
                    seen.add(sig)
                    groups_by_tmp.setdefault(tmp_id, []).append([loc])

    return groups_by_tmp, by_tmp


def _seed_replaced_keys(seed_templates: list[dict[str, Any]] | None) -> tuple[set[str], set[tuple[str, str]]]:
    """Ключи исходников, которые сид заменяет: название шаблона и пара «название шаблона, курсор экстрактора»."""
    replaced_prepare = {template["title"] for template in seed_templates or [] if "sub_prepare_script" in template}
    replaced_extractors = {
        (template["title"], extractor["flatten_array_cursor"])
        for template in seed_templates or []
        for extractor in template.get("templates_users_extractors", [])
        if "extractor_script" in extractor
    }
    return replaced_prepare, replaced_extractors


def _first_invalid_prepare_sub_item(results: list[Any]) -> int | None:
    """Возвращает индекс первого не-None элемента, не соответствующего PreparedLocation, либо None."""
    from pydantic import ValidationError

    from web.sub.schemas.subscription_schema import PreparedLocation

    for index, item in enumerate(results):
        if item is None:
            continue
        try:
            PreparedLocation.model_validate(item)
        except ValidationError:
            return index
    return None


def _positional_arity(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> tuple[int, int, bool]:
    positional = len(fn.args.posonlyargs) + len(fn.args.args)
    required = positional - len(fn.args.defaults)
    has_vararg = fn.args.vararg is not None
    return required, positional, has_vararg


def _has_required_kwonly_args(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(default is None for default in fn.args.kw_defaults)


# Копия логики областей видимости из template_runner/execution.py: сид и стадия migrations работают без template_runner.
# Совпадение решений обеих реализаций проверяет web/tests/integrate/test_verify_batch_contracts.py.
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


def _top_level_entrypoint_def(tree: ast.Module, entrypoint: str) -> ast.FunctionDef | ast.AsyncFunctionDef | None:
    """Возвращает фактически действующее верхнеуровневое определение entrypoint (последнее без переопределения ниже)."""
    fn: ast.FunctionDef | ast.AsyncFunctionDef | None = None
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == entrypoint:
            fn = node
        elif fn is not None and _binds_in_own_scope([node], entrypoint):
            fn = None
    return fn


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


def _looks_like_single_user_dict_access(fn: ast.FunctionDef | ast.AsyncFunctionDef, param_name: str) -> bool:
    # Если параметр переназначается в теле (например, for users in users:), оставляем проверку типа элемента рантайму.
    if _binds_in_own_scope(fn.body, param_name, include_del=False):
        return False
    for node in _parameter_references(fn, param_name):
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) and node.value.id == param_name:
            if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                return True
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == param_name
            and node.func.attr in _LEGACY_DICT_METHODS
        ):
            return True
    return False


def _is_generator(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(isinstance(node, (ast.Yield, ast.YieldFrom)) for node in _own_scope_nodes(fn.body))


def _has_no_value_return(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return not any(isinstance(node, ast.Return) and node.value is not None for node in _own_scope_nodes(fn.body))


def _returns_only_non_list_literals(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    returns = [node for node in _own_scope_nodes(fn.body) if isinstance(node, ast.Return) and node.value is not None]
    if not returns:
        return False
    return all(isinstance(node.value, _NON_LIST_LITERAL_RETURNS) for node in returns)


def check_prepare_sub_source(source: str) -> str | None:
    """Проверяет, что sub_prepare_script совместим с пакетным контрактом prepare_sub(rows)."""
    try:
        tree = ast.parse(source)
        compile(tree, filename="<db_template>", mode="exec")
    except SyntaxError as exc:
        return f"синтаксическая ошибка ({exc.msg})"
    fn = _top_level_entrypoint_def(tree, "prepare_sub")
    if fn is None:
        return "не найдена функция prepare_sub(rows)"
    required, positional, has_vararg = _positional_arity(fn)
    if required > 1 or positional > 1 or (not has_vararg and positional != 1):
        return (
            f"устаревшая сигнатура prepare_sub (объявлено позиционных параметров: "
            f"{positional}, ожидается ровно 1 список rows)"
        )
    if _has_required_kwonly_args(fn):
        return "prepare_sub содержит обязательные именованные параметры, которым пакетный вызов не передаёт значений"
    first_arg = (fn.args.posonlyargs + fn.args.args)[0].arg if (fn.args.posonlyargs or fn.args.args) else None
    if first_arg and _looks_like_single_user_dict_access(fn, first_arg):
        return (
            f"устаревший однопользовательский контракт: параметр '{first_arg}' используется как dict вместо list[dict]"
        )
    if _is_generator(fn):
        return "prepare_sub не должна быть генератором (ожидается возврат списка)"
    if _has_no_value_return(fn):
        return "prepare_sub не возвращает список результатов"
    if _returns_only_non_list_literals(fn):
        return "устаревший однопользовательский контракт: prepare_sub возвращает не список"
    return None


def check_extractor_source(source: str) -> str | None:
    """Проверяет, что extractor_script совместим с пакетным контрактом transform(users)."""
    try:
        tree = ast.parse(source)
        compile(tree, filename="<db_template>", mode="exec")
    except SyntaxError as exc:
        return f"синтаксическая ошибка ({exc.msg})"
    fn = _top_level_entrypoint_def(tree, "transform")
    if fn is None:
        return "не найдена функция transform(users)"
    if isinstance(fn, ast.AsyncFunctionDef):
        return "transform должна быть синхронной (не async)"
    required, positional, has_vararg = _positional_arity(fn)
    if required > 1 or positional > 1 or (not has_vararg and positional != 1):
        return "transform должна принимать один позиционный аргумент (список users)"
    if _has_required_kwonly_args(fn):
        return "transform содержит обязательные именованные параметры, которым пакетный вызов не передаёт значений"
    first_arg = (fn.args.posonlyargs + fn.args.args)[0].arg if (fn.args.posonlyargs or fn.args.args) else None
    if first_arg and _looks_like_single_user_dict_access(fn, first_arg):
        return (
            f"устаревший однопользовательский контракт: параметр '{first_arg}' используется как dict вместо list[dict]"
        )
    if _is_generator(fn):
        return "transform не должна быть генератором (ожидается возврат списка)"
    if _has_no_value_return(fn):
        return "transform не возвращает список результатов"
    if _returns_only_non_list_literals(fn):
        return "устаревший однопользовательский контракт: transform возвращает не список"
    return None


def _decode_jsonb_mapping(raw: object) -> dict | None:
    """Декодирует JSONB-объект из asyncpg (dict или JSON-строка), сохраняя SQL NULL как None."""
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            parsed = orjson.loads(raw)
        except orjson.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, dict) else None
    return None


def _deduplicate_constant_sets(constant_sets: Iterable[dict]) -> list[dict]:
    unique: list[dict] = []
    seen: set[bytes] = set()
    for item in constant_sets:
        digest = orjson.dumps(item, option=orjson.OPT_SORT_KEYS)
        if digest not in seen:
            seen.add(digest)
            unique.append(item)
    return unique


def _extract_probe_data(raw: object) -> tuple[dict | None, str | None]:
    """Извлекает (constant_node_data_obj, config_link) из proto_templates.probe_data."""
    decoded = _decode_jsonb_mapping(raw)
    if decoded is None:
        return None, None
    node_constants = decoded.get("constant_node_data_obj")
    config_link = decoded.get("config_link")
    return (
        node_constants if isinstance(node_constants, dict) else None,
        config_link if isinstance(config_link, str) else None,
    )


async def check_template_contracts(
    conn: Connection,
    *,
    runner: TemplateClient | None = None,
    sub_runner: TemplateClient | None = None,
    node_runner: TemplateClient | None = None,
    deadline_seconds: float = 3.0,
    seed_templates: list[dict[str, Any]] | None = None,
) -> ContractCheckReport:
    """Проверяет скрипты шаблонов и экстракторов, разделяя нарушения, подтверждённые и непроверенные записи."""
    replaced_prepare, replaced_extractors = _seed_replaced_keys(seed_templates)
    seed_by_title = {template["title"]: template for template in (seed_templates or [])}
    violations: list[ContractViolation] = []
    unverified: list[ContractViolation] = []
    missing_probe_data: list[ContractViolation] = []
    verified_count = 0

    effective_sub_runner = sub_runner or runner
    effective_node_runner = node_runner or runner
    dedicated_sub_runner = sub_runner is not None
    dedicated_node_runner = node_runner is not None

    location_groups_by_tmp: dict[int, list[list[dict[str, Any]]]] = {}
    node_constants_by_tmp: dict[int, list[dict | None]] = {}
    sub_policy_libs: frozenset[str] = frozenset()
    node_policy_libs: frozenset[str] = frozenset()
    if effective_sub_runner is not None or effective_node_runner is not None:
        from template_runner import TemplateError, create_vpn_like_user, load_library_policy

        policy = load_library_policy()
        sub_env_libs = os.getenv("SUB_TEMPLATE_ALLOWED_LIBS")
        sub_policy_libs = (
            policy.base | frozenset(_declared_libraries(sub_env_libs))
            if sub_env_libs is not None
            else policy.role_allowed("sub")
        )
        node_env_libs = os.getenv("NODE_TEMPLATE_ALLOWED_LIBS")
        node_policy_libs = (
            policy.base | frozenset(_declared_libraries(node_env_libs))
            if node_env_libs is not None
            else policy.role_allowed("node")
        )
    if effective_sub_runner is not None:
        saved_locations = await conn.fetch(
            """
            SELECT np.id, np.tmp_id, np.config_link, np.constant_node_data_obj,
                   COALESCE(np.sub_node_address, n.ip) AS node_address, np.title,
                   np.user_visible, n.is_active AS node_is_active, vsp.sub_plan_id,
                   pt.title AS tmp_title, pt.sub_prepare_script, pt.sub_required_libs,
                   pt.required_user_data_obj, pt.constant_user_data_obj
            FROM nodes_protocols np
            JOIN nodes n ON n.id = np.node_id
            JOIN proto_templates pt ON pt.id = np.tmp_id
            LEFT JOIN vnodes_sub_plans vsp ON vsp.node_proto_id = np.id
            WHERE np.reg_status = 2
            ORDER BY np.tmp_id, vsp.sub_plan_id NULLS LAST, np.id
            """
        )
        enriched_locations: list[dict[str, Any]] = []
        for location in saved_locations:
            seed_tpl = seed_by_title.get(location["tmp_title"])
            enriched_locations.append(
                {
                    **dict(location),
                    "eff_script": _effective_template_field(
                        seed_tpl, "sub_prepare_script", location["sub_prepare_script"]
                    ),
                    "eff_libs": _effective_template_field(seed_tpl, "sub_required_libs", location["sub_required_libs"]),
                    "eff_required": _effective_template_field(
                        seed_tpl, "required_user_data_obj", location["required_user_data_obj"]
                    ),
                    "eff_constant_user": _effective_template_field(
                        seed_tpl, "constant_user_data_obj", location["constant_user_data_obj"]
                    ),
                }
            )
        location_groups_by_tmp, _ = _build_sub_plan_groups(enriched_locations)
    if effective_node_runner is not None:
        registered_nodes = await conn.fetch(
            """
            SELECT tmp_id, constant_node_data_obj
            FROM nodes_protocols
            WHERE reg_status = 2
            ORDER BY tmp_id, id
            """
        )
        for reg_node in registered_nodes:
            node_constants_by_tmp.setdefault(reg_node["tmp_id"], []).append(
                _decode_jsonb_mapping(reg_node["constant_node_data_obj"])
            )

    templates = await conn.fetch(
        """
        SELECT id, title, sub_prepare_script, sub_required_libs, required_user_data_obj, constant_user_data_obj, probe_data
        FROM proto_templates
        WHERE sub_prepare_script IS NOT NULL
        ORDER BY id
        """
    )
    for row in templates:
        if row["title"] in replaced_prepare:
            continue
        if reason := check_prepare_sub_source(row["sub_prepare_script"]):
            violations.append(
                ContractViolation(
                    table="proto_templates",
                    record_id=row["id"],
                    template_id=row["id"],
                    template_title=row["title"],
                    cursor=None,
                    reason=reason,
                )
            )
            continue
        if effective_sub_runner is None:
            unverified.append(
                ContractViolation(
                    table="proto_templates",
                    record_id=row["id"],
                    template_id=row["id"],
                    template_title=row["title"],
                    cursor=None,
                    reason="динамическая IPC-проверка не выполнялась (сокет исполнителя sub не подключён)",
                )
            )
            continue

        unconfirmed_sub_libs = (
            sorted(_declared_libraries(row["sub_required_libs"]) - sub_policy_libs) if not dedicated_sub_runner else []
        )
        location_groups = location_groups_by_tmp.get(row["id"], [])
        if location_groups:
            # Сохраняем SQL NULL как None и проверяем пачки по правилам рабочего sub (видимость + ключ группировки).
            failed_validation = False
            try:
                for group in location_groups:
                    own_confirmed = {loc["id"]: False for loc in group if loc["tmp_id"] == row["id"]}
                    for user_uuid, user_sub_id in _PROBE_USERS:
                        paired_rows: list[tuple[dict[str, Any], dict[str, Any]]] = []
                        for location in group:
                            is_peer = location["tmp_id"] != row["id"]
                            ok, user_obj = create_vpn_like_user(
                                user_uuid,
                                user_sub_id,
                                _decode_jsonb_mapping(location["eff_required"]),
                                _decode_jsonb_mapping(location["eff_constant_user"]),
                                _decode_jsonb_mapping(location["constant_node_data_obj"]),
                            )
                            if not ok:
                                if is_peer:
                                    continue
                                raise TemplateError("invalid_value")
                            paired_rows.append(
                                (
                                    location,
                                    {
                                        "user_obj": user_obj,
                                        "config_link": location["config_link"],
                                        "n_address": urlsafe_address(location["node_address"] or "vpn.example.test"),
                                        "n_title": quote(location["title"] or ""),
                                    },
                                )
                            )
                        batch_locs = [loc for loc, _ in paired_rows]
                        probe_rows = [payload for _, payload in paired_rows]
                        results = await effective_sub_runner.run(
                            row["sub_prepare_script"],
                            "prepare_sub",
                            [probe_rows],
                            libraries=row["sub_required_libs"],
                            deadline_seconds=deadline_seconds,
                            batch=True,
                        )
                        if (bad_index := _first_invalid_prepare_sub_item(results)) is not None:
                            bad_loc = batch_locs[bad_index]
                            violations.append(
                                ContractViolation(
                                    table="proto_templates",
                                    record_id=row["id"],
                                    template_id=row["id"],
                                    template_title=row["title"],
                                    cursor=None,
                                    reason=(
                                        f"IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт "
                                        f"(invalid_batch_result: элемент #{bad_index} локации #{bad_loc['id']} "
                                        f"'{bad_loc['title']}' не соответствует PreparedLocation)"
                                    ),
                                )
                            )
                            failed_validation = True
                            break
                        for index, item in enumerate(results):
                            if item is not None:
                                loc_id = batch_locs[index]["id"]
                                if loc_id in own_confirmed:
                                    own_confirmed[loc_id] = True
                    if failed_validation:
                        break
                    failed_locations = [
                        loc for loc in group if loc["id"] in own_confirmed and not own_confirmed[loc["id"]]
                    ]
                    if failed_locations:
                        labels = ", ".join(f"#{loc['id']} '{loc['title']}'" for loc in failed_locations)
                        violations.append(
                            ContractViolation(
                                table="proto_templates",
                                record_id=row["id"],
                                template_id=row["id"],
                                template_title=row["title"],
                                cursor=None,
                                reason=(
                                    f"IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт "
                                    f"(invalid_batch_result: локации {labels} вернули None во всех пробах)"
                                ),
                            )
                        )
                        failed_validation = True
                        break
            except TemplateError as error:
                if (
                    error.code in _CONTRACT_VIOLATION_CODES
                    or error.code in {"missing_input_key", "script_failed"}
                    or (error.code == "dependency_denied" and dedicated_sub_runner)
                ):
                    violations.append(
                        ContractViolation(
                            table="proto_templates",
                            record_id=row["id"],
                            template_id=row["id"],
                            template_title=row["title"],
                            cursor=None,
                            reason=f"IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт ({error.code})",
                        )
                    )
                else:
                    unverified.append(
                        ContractViolation(
                            table="proto_templates",
                            record_id=row["id"],
                            template_id=row["id"],
                            template_title=row["title"],
                            cursor=None,
                            reason=f"IPC-проверка пакетного вызова prepare_sub(rows) не завершена ({error.code})",
                        )
                    )
            else:
                if not failed_validation:
                    if unconfirmed_sub_libs:
                        unverified.append(
                            ContractViolation(
                                table="proto_templates",
                                record_id=row["id"],
                                template_id=row["id"],
                                template_title=row["title"],
                                cursor=None,
                                reason=(
                                    "проверка выполнена через нецелевой сокет (не --sub-socket): "
                                    f"политика sub для {', '.join(unconfirmed_sub_libs)} не подтверждена"
                                ),
                            )
                        )
                    else:
                        verified_count += 1
            continue

        seed_tpl = seed_by_title.get(row["title"])
        probe_node_constants, probe_config_link = _extract_probe_data(
            _effective_template_field(seed_tpl, "probe_data", row["probe_data"])
        )
        if probe_config_link is None:
            try:
                await effective_sub_runner.run(
                    row["sub_prepare_script"],
                    "prepare_sub",
                    [],
                    libraries=row["sub_required_libs"],
                    deadline_seconds=deadline_seconds,
                    batch=True,
                    validate=True,
                )
            except TemplateError as error:
                if (
                    error.code in _CONTRACT_VIOLATION_CODES
                    or error.code == "script_failed"
                    or (error.code == "dependency_denied" and dedicated_sub_runner)
                ):
                    violations.append(
                        ContractViolation(
                            table="proto_templates",
                            record_id=row["id"],
                            template_id=row["id"],
                            template_title=row["title"],
                            cursor=None,
                            reason=f"IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт ({error.code})",
                        )
                    )
                else:
                    unverified.append(
                        ContractViolation(
                            table="proto_templates",
                            record_id=row["id"],
                            template_id=row["id"],
                            template_title=row["title"],
                            cursor=None,
                            reason=f"IPC-проверка пакетного вызова prepare_sub(rows) не завершена ({error.code})",
                        )
                    )
            else:
                if unconfirmed_sub_libs:
                    unverified.append(
                        ContractViolation(
                            table="proto_templates",
                            record_id=row["id"],
                            template_id=row["id"],
                            template_title=row["title"],
                            cursor=None,
                            reason=(
                                "проверка выполнена через нецелевой сокет (не --sub-socket): "
                                f"политика sub для {', '.join(unconfirmed_sub_libs)} не подтверждена"
                            ),
                        )
                    )
                else:
                    missing_probe_data.append(
                        ContractViolation(
                            table="proto_templates",
                            record_id=row["id"],
                            template_id=row["id"],
                            template_title=row["title"],
                            cursor=None,
                            reason=(
                                "нет зарегистрированных локаций в nodes_protocols и не задан probe_data "
                                "для prepare_sub(rows)"
                            ),
                        )
                    )
            continue

        required_tpl = _decode_jsonb_mapping(
            _effective_template_field(seed_tpl, "required_user_data_obj", row["required_user_data_obj"])
        )
        constant_user = (
            _decode_jsonb_mapping(
                _effective_template_field(seed_tpl, "constant_user_data_obj", row["constant_user_data_obj"])
            )
            or {}
        )
        probe_results: list[Any] = []
        try:
            for user_uuid, user_sub_id in _PROBE_USERS:
                ok, user = create_vpn_like_user(
                    user_uuid,
                    user_sub_id,
                    required_tpl,
                    constant_user,
                    probe_node_constants or {},
                )
                if not ok:
                    raise TemplateError("invalid_value")
                # В рабочем sub один вызов получает локации одного подписчика, а не разных пользователей.
                probe_row = {
                    "user_obj": user,
                    "config_link": probe_config_link,
                    "n_address": "vpn.example.test",
                    "n_title": "Test",
                }
                batch_results = await effective_sub_runner.run(
                    row["sub_prepare_script"],
                    "prepare_sub",
                    [[probe_row]],
                    libraries=row["sub_required_libs"],
                    deadline_seconds=deadline_seconds,
                    batch=True,
                )
                probe_results.extend(batch_results)
        except TemplateError as error:
            if (
                error.code in _CONTRACT_VIOLATION_CODES
                or error.code in {"missing_input_key", "script_failed"}
                or (error.code == "dependency_denied" and dedicated_sub_runner)
            ):
                violations.append(
                    ContractViolation(
                        table="proto_templates",
                        record_id=row["id"],
                        template_id=row["id"],
                        template_title=row["title"],
                        cursor=None,
                        reason=f"IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт ({error.code})",
                    )
                )
            else:
                unverified.append(
                    ContractViolation(
                        table="proto_templates",
                        record_id=row["id"],
                        template_id=row["id"],
                        template_title=row["title"],
                        cursor=None,
                        reason=f"IPC-проверка пакетного вызова prepare_sub(rows) не завершена ({error.code})",
                    )
                )
        else:
            if (bad_index := _first_invalid_prepare_sub_item(probe_results)) is not None:
                violations.append(
                    ContractViolation(
                        table="proto_templates",
                        record_id=row["id"],
                        template_id=row["id"],
                        template_title=row["title"],
                        cursor=None,
                        reason=(
                            f"IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт "
                            f"(invalid_batch_result: элемент #{bad_index} не соответствует PreparedLocation)"
                        ),
                    )
                )
            elif all(item is None for item in probe_results):
                violations.append(
                    ContractViolation(
                        table="proto_templates",
                        record_id=row["id"],
                        template_id=row["id"],
                        template_title=row["title"],
                        cursor=None,
                        reason=(
                            "IPC-проверка пакетного вызова prepare_sub(rows) отклонила скрипт "
                            "(invalid_batch_result: проба по probe_data вернула None во всех пробах)"
                        ),
                    )
                )
            elif unconfirmed_sub_libs:
                unverified.append(
                    ContractViolation(
                        table="proto_templates",
                        record_id=row["id"],
                        template_id=row["id"],
                        template_title=row["title"],
                        cursor=None,
                        reason=(
                            "проверка выполнена через нецелевой сокет (не --sub-socket): "
                            f"политика sub для {', '.join(unconfirmed_sub_libs)} не подтверждена"
                        ),
                    )
                )
            else:
                verified_count += 1

    extractors = await conn.fetch(
        """
        SELECT tue.id, tue.tmp_id, pt.title, tue.flatten_array_cursor, tue.extractor_script, tue.libs,
               pt.required_user_data_obj, pt.constant_user_data_obj, pt.probe_data
        FROM templates_users_extractors tue
        JOIN proto_templates pt ON pt.id = tue.tmp_id
        WHERE tue.extractor_script IS NOT NULL
        ORDER BY tue.tmp_id, tue.id
        """
    )
    for row in extractors:
        if (row["title"], row["flatten_array_cursor"]) in replaced_extractors:
            continue
        if reason := check_extractor_source(row["extractor_script"]):
            violations.append(
                ContractViolation(
                    table="templates_users_extractors",
                    record_id=row["id"],
                    template_id=row["tmp_id"],
                    template_title=row["title"],
                    cursor=row["flatten_array_cursor"],
                    reason=reason,
                )
            )
            continue
        if effective_node_runner is None:
            unverified.append(
                ContractViolation(
                    table="templates_users_extractors",
                    record_id=row["id"],
                    template_id=row["tmp_id"],
                    template_title=row["title"],
                    cursor=row["flatten_array_cursor"],
                    reason="динамическая IPC-проверка не выполнялась (сокет исполнителя ноды не подключён)",
                )
            )
            continue
        unconfirmed_node_libs = (
            sorted(_declared_libraries(row["libs"]) - node_policy_libs) if not dedicated_node_runner else []
        )
        registered_constants = node_constants_by_tmp.get(row["tmp_id"], [])
        seed_tpl = seed_by_title.get(row["title"])
        probe_node_constants, _ = _extract_probe_data(
            _effective_template_field(seed_tpl, "probe_data", row["probe_data"])
        )
        has_user_probe_data = bool(registered_constants) or (probe_node_constants is not None)
        try:
            # Пустая пачка [] проверяется всегда: сбой на [] — нарушение пакетного контракта экстрактора.
            await effective_node_runner.run(
                row["extractor_script"],
                "transform",
                [[]],
                libraries=row["libs"],
                deadline_seconds=deadline_seconds,
                batch=True,
            )
            # В --pre-seed подставляем поля, которые перезапишет входящий сид, сохраняя реальные константы нод.
            effective_required_raw = _effective_template_field(
                seed_tpl, "required_user_data_obj", row["required_user_data_obj"]
            )
            effective_constant_user_raw = _effective_template_field(
                seed_tpl, "constant_user_data_obj", row["constant_user_data_obj"]
            )
            if has_user_probe_data:
                required_tpl = _decode_jsonb_mapping(effective_required_raw)
                # Как в ARQ (bulk_action_users_by_node): константы при SQL NULL подставляются как {},
                # а required_user_data_obj проверяется строго.
                constant_user = _decode_jsonb_mapping(effective_constant_user_raw) or {}
                if registered_constants:
                    constant_sets = _deduplicate_constant_sets([item or {} for item in registered_constants])
                else:
                    assert probe_node_constants is not None
                    constant_sets = [probe_node_constants]
                for node_constants in constant_sets:
                    probe_users = []
                    for user_uuid, user_sub_id in _PROBE_USERS:
                        ok, user_obj = create_vpn_like_user(
                            user_uuid,
                            user_sub_id,
                            required_tpl,
                            constant_user,
                            node_constants,
                        )
                        if not ok:
                            raise TemplateError("invalid_value")
                        probe_users.append(user_obj)
                    # Проверяем и одноэлементную пачку (1 пользователь в буфере ноды), и полную пачку.
                    for sample_users in (probe_users[:1], probe_users):
                        await effective_node_runner.run(
                            row["extractor_script"],
                            "transform",
                            [sample_users],
                            libraries=row["libs"],
                            deadline_seconds=deadline_seconds,
                            batch=True,
                        )
        except TemplateError as error:
            if (
                error.code in _CONTRACT_VIOLATION_CODES
                or error.code in {"script_failed", "missing_input_key"}
                or (error.code == "dependency_denied" and dedicated_node_runner)
            ):
                violations.append(
                    ContractViolation(
                        table="templates_users_extractors",
                        record_id=row["id"],
                        template_id=row["tmp_id"],
                        template_title=row["title"],
                        cursor=row["flatten_array_cursor"],
                        reason=f"IPC-проверка пакетного вызова transform(users) отклонила скрипт ({error.code})",
                    )
                )
            else:
                unverified.append(
                    ContractViolation(
                        table="templates_users_extractors",
                        record_id=row["id"],
                        template_id=row["tmp_id"],
                        template_title=row["title"],
                        cursor=row["flatten_array_cursor"],
                        reason=f"IPC-проверка пакетного вызова transform(users) не завершена ({error.code})",
                    )
                )
        else:
            if unconfirmed_node_libs:
                unverified.append(
                    ContractViolation(
                        table="templates_users_extractors",
                        record_id=row["id"],
                        template_id=row["tmp_id"],
                        template_title=row["title"],
                        cursor=row["flatten_array_cursor"],
                        reason=(
                            "проверка выполнена через нецелевой сокет (не --node-socket): "
                            f"политика ноды для {', '.join(unconfirmed_node_libs)} не подтверждена"
                        ),
                    )
                )
            elif not has_user_probe_data:
                missing_probe_data.append(
                    ContractViolation(
                        table="templates_users_extractors",
                        record_id=row["id"],
                        template_id=row["tmp_id"],
                        template_title=row["title"],
                        cursor=row["flatten_array_cursor"],
                        reason=(
                            "нет зарегистрированных локаций в nodes_protocols и не задан probe_data "
                            "для transform(users)"
                        ),
                    )
                )
            else:
                verified_count += 1

    return ContractCheckReport(
        violations=violations,
        unverified=unverified,
        verified_count=verified_count,
        missing_probe_data=missing_probe_data,
    )


async def verify_batch_template_contracts(
    conn: Connection,
    *,
    runner: TemplateClient | None = None,
    seed_templates: list[dict[str, Any]] | None = None,
) -> list[str]:
    """
    Прерывает обновление, если в БД остались пользовательские шаблоны на старом контракте.

    Возвращает список записей («шаблон» или «шаблон [курсор]»), для которых динамическая IPC-проверка
    не завершена. Без runner исключаются только исходники, которые заменил сид из seed_templates.
    """
    report = await check_template_contracts(conn, runner=runner)
    if report.violations:
        details = "\n".join(item.format_line() for item in report.violations)
        raise RuntimeError(
            f"Обнаружены несовместимые со строгим пакетным контрактом шаблоны ({len(report.violations)} шт.).\n"
            "Переведите перечисленные записи на prepare_sub(rows) -> list и transform(users) -> list перед обновлением:\n"
            f"{details}"
        )
    if runner is None and seed_templates is None:
        return []
    replaced_prepare, replaced_extractors = _seed_replaced_keys(seed_templates if runner is None else None)
    seen: list[str] = []
    for item in report.unverified:
        if item.table == "proto_templates":
            if item.template_title in replaced_prepare:
                continue
            label = item.template_title
        else:
            if (item.template_title, item.cursor) in replaced_extractors:
                continue
            label = f"{item.template_title} [{item.cursor}]"
        if label not in seen:
            seen.append(label)
    return seen


async def _main(
    socket_path: str | None,
    *,
    sub_socket_path: str | None = None,
    node_socket_path: str | None = None,
    pre_seed: bool = False,
) -> int:
    seed_templates = None
    if pre_seed:
        from web.db.seed_data import load_seed_data

        seed_templates = load_seed_data()["proto_templates"]

    user = os.getenv("PG_ADMIN") or os.getenv("PG_USER")
    database = os.getenv("PG_DB")
    password = os.getenv("PG_ADMIN_PASSWORD") or os.getenv("PG_PASSWORD")
    host = os.getenv("PG_HOST")
    port = os.getenv("PG_PORT")

    if not (user and database and password and host and port):
        from web.config_dir.config import env

        user = user or env.pg_admin
        password = password or env.pg_admin_password
        host = host or env.pg_host
        port = port or str(env.pg_port)
        database = database or env.pg_db

    resolved_socket = socket_path or os.getenv("TEMPLATE_RUNNER_SOCKET") or "/run/reinar-template/runner.sock"
    resolved_sub_socket = sub_socket_path or os.getenv("SUB_TEMPLATE_RUNNER_SOCKET")
    resolved_node_socket = node_socket_path or os.getenv("NODE_TEMPLATE_RUNNER_SOCKET")

    async def _open_client(path: str | None) -> TemplateClient | None:
        if not path or not await asyncio.to_thread(Path(path).is_socket):
            return None
        from template_runner import TemplateClient

        return TemplateClient(path)

    if resolved_sub_socket and not await asyncio.to_thread(Path(resolved_sub_socket).is_socket):
        print(f"⚠ Указанный сокет исполнителя sub недоступен: {resolved_sub_socket}")
        return 2
    if resolved_node_socket and not await asyncio.to_thread(Path(resolved_node_socket).is_socket):
        print(f"⚠ Указанный сокет исполнителя ноды недоступен: {resolved_node_socket}")
        return 2

    # Если целевые сокеты не заданы, используем общий --socket как fallback (с проверкой политики целевого сервиса).
    runner = await _open_client(resolved_socket) if not (resolved_sub_socket and resolved_node_socket) else None
    sub_runner = await _open_client(resolved_sub_socket)
    node_runner = await _open_client(resolved_node_socket)

    # Проверяем, что каждый подключённый сокет действительно обслуживается новым пакетным template_runner,
    # а не старым исполнителем (иначе старый исполнитель даст ложные нарушения вместо кода 2).
    if any(client is not None for client in (runner, sub_runner, node_runner)):
        from template_runner import TemplateError

        for label, path, client in (
            ("общего сокета", resolved_socket, runner),
            ("исполнителя sub", resolved_sub_socket, sub_runner),
            ("исполнителя ноды", resolved_node_socket, node_runner),
        ):
            if client is None:
                continue
            try:
                await client.check_ready(deadline_seconds=3.0)
            except TemplateError as error:
                for active in (runner, sub_runner, node_runner):
                    if active is not None:
                        await active.aclose()
                print(
                    f"⚠ Исполнитель {label} ({path}) несовместим с пакетным контрактом ({error.code}).\n"
                    "Запустите обновлённый template_runner (отдельно от потребителей) и повторите проверку."
                )
                return 2

    assert port is not None
    pool = await create_pool(user=user, password=password, host=host, port=int(port), database=database)
    try:
        async with pool.acquire() as conn:
            report = await check_template_contracts(
                conn,
                runner=runner,
                sub_runner=sub_runner,
                node_runner=node_runner,
                seed_templates=seed_templates,
            )
    finally:
        for client in (runner, sub_runner, node_runner):
            if client is not None:
                await client.aclose()
        await pool.close()

    if report.violations:
        print(
            f"❌ Найдено несовместимых записей: {len(report.violations)}. "
            "Переведите их на пакетный контракт prepare_sub(rows) / transform(users):"
        )
        for item in report.violations:
            print(item.format_line())
        return 1

    if runner is None and sub_runner is None and node_runner is None and report.unverified:
        print(
            f"⚠ Статическая проверка пройдена, но сокеты template_runner недоступны ({resolved_socket}) — "
            f"динамическая форма результата через IPC не подтверждена (непроверенных записей: {len(report.unverified)}).\n"
            f"Повторите с целевыми сокетами: python -m web.db.verify_batch_contracts"
            f"{' --pre-seed' if pre_seed else ''} --sub-socket <sub.sock> --node-socket <node.sock>"
        )
        return 2

    if report.unverified:
        print(
            f"⚠ Статическая проверка пройдена, через IPC подтверждено {report.verified_count}, "
            f"но не завершена динамическая проверка для записей: {len(report.unverified)}:"
        )
        for item in report.unverified:
            print(item.format_line())
        return 2

    scope = "скрипты, которые сохранятся после сида" if pre_seed else "скрипты в текущей БД"
    print(f"✅ Проверка пакетного контракта завершена. Область — {scope}. Проверено: {report.verified_count}.")
    if report.missing_probe_data:
        print(
            f"ℹ Без подходящих сохранённых данных локаций "
            f"(форма результата не подтверждена на пробе, записей: {len(report.missing_probe_data)}):"
        )
        for item in report.missing_probe_data:
            print(item.format_line())
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверка пакетного контракта скриптов шаблонов в БД")
    parser.add_argument("--pre-seed", action="store_true", help="Пропустить исходники, которые перезапишет сид")
    parser.add_argument(
        "--socket",
        help="Общий Unix-сокет template_runner (fallback, если не заданы --sub-socket / --node-socket)",
    )
    parser.add_argument(
        "--sub-socket",
        help="Unix-сокет исполнителя sub для проверки prepare_sub по его фактической политике библиотек",
    )
    parser.add_argument(
        "--node-socket",
        help="Unix-сокет исполнителя ноды для проверки transform(users) по его фактической политике библиотек",
    )
    parsed_args = parser.parse_args()
    sys.exit(
        asyncio.run(
            _main(
                parsed_args.socket,
                sub_socket_path=parsed_args.sub_socket,
                node_socket_path=parsed_args.node_socket,
                pre_seed=parsed_args.pre_seed,
            )
        )
    )
