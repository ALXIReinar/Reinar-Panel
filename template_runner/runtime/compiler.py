import ast
import importlib
from collections import defaultdict
from collections.abc import Callable, Mapping
from types import MappingProxyType, ModuleType
from typing import Any

from template_runner.core.library_policy import (
    ModuleRestriction,
    ensure_packages_installed,
    load_library_policy,
)
from template_runner.runtime.ast_validator import CodeSandboxValidator

# Принудительная очистка кэша - для библиотек из шаблонов-скриптов
importlib.invalidate_caches()

# Универсальные системные атрибуты Python, через которые возможен выход из песочницы.
_BLOCKED_MODULE_ATTRS = frozenset(
    {
        "sys",
        "os",
        "subprocess",
        "importlib",
        "builtins",
        "io",
        "shutil",
        "pathlib",
        "ctypes",
        "signal",
        "inspect",
        "gc",
        "types",
        "codecs",
    }
)

# Защитный fallback для встроенного рантайма asyncio, если кастомная YAML-политика не задала module_restrictions.
_DEFAULT_ASYNCIO_RESTRICTION = ModuleRestriction(
    allowed_submodules=frozenset(),
    allowed_attrs=frozenset(
        {
            "to_thread",
            "sleep",
            "gather",
            "wait_for",
            "timeout",
            "Lock",
            "Event",
            "Semaphore",
            "Queue",
            "TimeoutError",
            "CancelledError",
        }
    ),
)


class _SafeModuleProxy:
    """Неизменяемая обёртка модуля песочницы с фильтрацией опасных атрибутов и подмодулей."""

    __slots__ = ("_name", "_attrs")

    def __init__(self, name: str, attrs: dict[str, Any]) -> None:
        object.__setattr__(self, "_name", name)
        object.__setattr__(self, "_attrs", MappingProxyType(attrs))

    def __getattr__(self, attr: str) -> Any:
        attrs = object.__getattribute__(self, "_attrs")
        if attr in attrs:
            return attrs[attr]
        name = object.__getattribute__(self, "_name")
        raise AttributeError(f"module '{name}' has no attribute '{attr}'")

    def __setattr__(self, name: str, value: Any) -> None:
        raise TypeError("Модуль песочницы доступен только для чтения")

    def __delattr__(self, name: str) -> None:
        raise TypeError("Модуль песочницы доступен только для чтения")

    def __dir__(self) -> list[str]:
        return sorted(object.__getattribute__(self, "_attrs").keys())

    def __repr__(self) -> str:
        return f"<sandbox module '{object.__getattribute__(self, '_name')}'>"


def _effective_restrictions() -> dict[str, ModuleRestriction]:
    """Читает ограничения модулей из текущей YAML-политики с обязательной защитой встроенного asyncio."""
    restrictions = dict(load_library_policy().module_restrictions)
    restrictions.setdefault("asyncio", _DEFAULT_ASYNCIO_RESTRICTION)
    return restrictions


def _matches_spec(name: str, spec: str) -> bool:
    return name == spec or name.startswith(f"{spec}.")


def _is_module_allowed(
    name: str,
    allowed_specs: set[str],
    restrictions: Mapping[str, ModuleRestriction],
) -> bool:
    """Проверяет полное имя модуля по объявленным путям (включая точечные) и правилам YAML-политики."""
    if not name or name.startswith(".") or name.endswith(".") or ".." in name:
        return False
    parts = name.split(".")
    if any(not part or part.startswith("_") for part in parts):
        return False
    if not any(_matches_spec(name, spec) for spec in allowed_specs):
        return False
    root = parts[0]
    restriction = restrictions.get(root)
    if restriction is not None and restriction.allowed_submodules is not None and name != root:
        return any(_matches_spec(name, sub) for sub in restriction.allowed_submodules)
    return True


def _wrap_module(
    module_name: str,
    module: ModuleType,
    allowed_specs: set[str],
    restrictions: Mapping[str, ModuleRestriction],
    _seen: dict[int, _SafeModuleProxy] | None = None,
) -> _SafeModuleProxy:
    """Создаёт read-only обёртку модуля, применяя ограничения из YAML-политики и фильтрацию системных ссылок."""
    seen = _seen if _seen is not None else {}
    mod_id = id(module)
    if mod_id in seen:
        return seen[mod_id]

    attrs: dict[str, Any] = {}
    proxy = _SafeModuleProxy(module_name, attrs)
    seen[mod_id] = proxy

    restriction = restrictions.get(module_name)
    blocked = _BLOCKED_MODULE_ATTRS | (restriction.blocked_attrs if restriction else frozenset())

    if restriction is not None and restriction.allowed_attrs is not None:
        for attr in restriction.allowed_attrs:
            if attr.startswith("_") or attr in blocked or not hasattr(module, attr):
                continue
            value = getattr(module, attr)
            if isinstance(value, ModuleType):
                sub_name = getattr(value, "__name__", "")
                if sub_name and _is_module_allowed(sub_name, allowed_specs, restrictions):
                    attrs[attr] = _wrap_module(sub_name, value, allowed_specs, restrictions, seen)
                continue
            attrs[attr] = value
    else:
        for attr, value in vars(module).items():
            if attr.startswith("_") or attr in blocked:
                continue
            if isinstance(value, ModuleType):
                sub_name = getattr(value, "__name__", "")
                if sub_name and _is_module_allowed(sub_name, allowed_specs, restrictions):
                    attrs[attr] = _wrap_module(sub_name, value, allowed_specs, restrictions, seen)
                continue
            attrs[attr] = value

    # Если политика явно разрешает прямые подмодули пакета (например, urllib.parse), прикрепляем их к прокси.
    if restriction is not None and restriction.allowed_submodules:
        prefix = f"{module_name}."
        for sub_name in sorted(restriction.allowed_submodules):
            if not sub_name.startswith(prefix):
                continue
            tail = sub_name[len(prefix) :]
            if "." in tail or tail in attrs or tail in blocked:
                continue
            if _is_module_allowed(sub_name, allowed_specs, restrictions):
                sub_mod = importlib.import_module(sub_name)
                attrs[tail] = _wrap_module(sub_name, sub_mod, allowed_specs, restrictions, seen)

    return proxy


def _load_safe_module(
    name: str,
    allowed_specs: set[str],
    restrictions: Mapping[str, ModuleRestriction],
) -> _SafeModuleProxy:
    module = importlib.import_module(name)
    return _wrap_module(name, module, allowed_specs, restrictions)


def _build_base_globals() -> tuple[set[str], dict[str, Any]]:
    """Загружает базовые библиотеки из YAML-политики и гарантирует их наличие в окружении."""
    policy = load_library_policy()
    ensure_packages_installed(policy.base, context=f"base ({policy.path})")
    allowed = set(policy.base)
    restrictions = _effective_restrictions()
    base_globals: dict[str, Any] = {"defaultdict": defaultdict}
    for pkg in sorted(policy.base):
        base_globals[pkg] = _load_safe_module(pkg, allowed, restrictions)
    return allowed, base_globals


_INITIAL_ALLOWED_PACKAGES, _INITIAL_BASE_GLOBALS = _build_base_globals()


class TemplateCompiler:
    """Компиляция функций шаблона в изолированном окружении."""

    allowed_packages = _INITIAL_ALLOWED_PACKAGES

    base_globals = _INITIAL_BASE_GLOBALS

    safe_builtins = {
        "int": int,
        "str": str,
        "float": float,
        "list": list,
        "dict": dict,
        "set": set,
        "len": len,
        "range": range,
        "round": round,
        "print": print,
        "enumerate": enumerate,
        "zip": zip,
        "map": map,
        "filter": filter,
        "isinstance": isinstance,
        "all": all,
        "any": any,
        "bool": bool,
        "bytes": bytes,
        "bytearray": bytearray,
        "Exception": Exception,
        "ValueError": ValueError,
        "KeyError": KeyError,
        "NameError": NameError,
        "TypeError": TypeError,
        "TimeoutError": TimeoutError,
        "AttributeError": AttributeError,
        "__name__": "__main__",  # Безопасный dunder атрибут
        "__doc__": None,  # Безопасный dunder атрибут
    }

    validator = CodeSandboxValidator()

    @classmethod
    def _prepare_globals(cls, lib_names: str | None = None) -> dict[str, Any]:
        """Формирует изолированный global_scope для конкретного запуска."""
        libraries = [name.strip() for name in (lib_names or "").split(",") if name.strip()]
        restrictions = _effective_restrictions()

        # Shallow copy предотвращает загрязнение базового скоупа между запусками
        g_scope = cls.base_globals.copy()
        g_scope["__builtins__"] = cls.safe_builtins.copy()
        inner_allowed_specs = cls.allowed_packages.copy()

        # Точечные пути (например, a.b.c) добавляются точно, не открывая весь корневой пакет a.
        for lib in libraries:
            inner_allowed_specs.add(lib)

        # Добавляем объявленные библиотеки в g_scope в виде read-only прокси.
        for lib in libraries:
            if not _is_module_allowed(lib, inner_allowed_specs, restrictions):
                raise ImportError(f"Импорт модуля '{lib}' запрещен в песочнице.")
            g_scope[lib] = _load_safe_module(lib, inner_allowed_specs, restrictions)

        # Подменяем __import__ на ограниченную версию
        g_scope["__builtins__"]["__import__"] = cls._create_restricted_import(inner_allowed_specs, restrictions)
        return g_scope

    @classmethod
    def _create_restricted_import(
        cls,
        allowed_specs: set[str],
        restrictions: Mapping[str, ModuleRestriction] | None = None,
    ):
        """Создает безопасную функцию __import__, разрешающую импорт только по объявленным путям и YAML-политике."""
        active_restrictions = restrictions if restrictions is not None else _effective_restrictions()

        def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
            if (
                level != 0
                or not isinstance(name, str)
                or not _is_module_allowed(name, allowed_specs, active_restrictions)
            ):
                raise ImportError(f"Импорт модуля '{name}' запрещен в песочнице.")

            leaf_proxy = _load_safe_module(name, allowed_specs, active_restrictions)
            if fromlist:
                extra_attrs: dict[str, Any] = dict(object.__getattribute__(leaf_proxy, "_attrs"))
                for item in fromlist:
                    if not isinstance(item, str) or not item or item == "*" or item.startswith("_"):
                        raise ImportError(f"Импорт '{name}.{item}' запрещен в песочнице.")
                    if item in _BLOCKED_MODULE_ATTRS:
                        raise ImportError(f"Импорт '{name}.{item}' запрещен в песочнице.")
                    if item in extra_attrs:
                        continue
                    sub_name = f"{name}.{item}"
                    if _is_module_allowed(sub_name, allowed_specs, active_restrictions):
                        extra_attrs[item] = _load_safe_module(sub_name, allowed_specs, active_restrictions)
                    else:
                        raise ImportError(f"Импорт '{sub_name}' запрещен в песочнице.")
                return _SafeModuleProxy(name, extra_attrs)

            if "." not in name:
                return leaf_proxy

            # Для `import a.b` Python связывает корневое имя `a` с возвращаемым объектом.
            # Если родитель `a` сам не разрешён (указан точечный путь `a.b`), создаём пустой контейнер только с `b`.
            parts = name.split(".")
            current: Any = leaf_proxy
            for idx in range(len(parts) - 1, 0, -1):
                parent_name = ".".join(parts[:idx])
                child_attr = parts[idx]
                if _is_module_allowed(parent_name, allowed_specs, active_restrictions):
                    parent_proxy = _load_safe_module(parent_name, allowed_specs, active_restrictions)
                    merged = dict(object.__getattribute__(parent_proxy, "_attrs"))
                else:
                    merged = {}
                merged[child_attr] = current
                current = _SafeModuleProxy(parent_name, merged)
            return current

        return restricted_import

    @classmethod
    def _get_compiled_code(cls, script_code: str):
        parsed_ast = ast.parse(script_code)
        cls.validator.visit(parsed_ast)
        return compile(parsed_ast, filename="<db_template>", mode="exec")

    @classmethod
    def get_compiled_func(cls, func_script: str, func_name: str, libs: str | None = None) -> Callable:
        compiled_code = cls._get_compiled_code(func_script)
        global_scope = cls._prepare_globals(libs)

        exec(compiled_code, global_scope, global_scope)

        compiled_func = global_scope.get(func_name)
        if not compiled_func:
            raise ValueError(f"Функция не найдена в скрипте: {func_name}")

        return compiled_func
