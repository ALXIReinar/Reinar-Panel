from __future__ import annotations

import importlib.util
import os
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType

import yaml

DEFAULT_POLICY_PATH = Path(__file__).with_name("library_policy.yaml")
POLICY_ENV_VAR = "TEMPLATE_LIBRARY_POLICY_FILE"


class MissingPolicyPackagesError(RuntimeError):
    """Исключение при старте, если объявленные в политике пакеты отсутствуют в Python-окружении."""

    def __init__(
        self,
        missing: Iterable[str],
        *,
        expected: Iterable[str],
        context: str | None = None,
    ) -> None:
        self.missing = tuple(sorted(set(missing)))
        self.expected = tuple(sorted(set(expected)))
        self.context = context
        super().__init__(self._format_message())

    def _format_message(self) -> str:
        header = (
            f"Запуск остановлен ({self.context}): в окружении Python отсутствуют библиотеки из политики"
            if self.context
            else "Запуск остановлен: в окружении Python отсутствуют библиотеки из политики"
        )
        diff_lines = "\n".join(f"  - {pkg}" for pkg in self.missing)
        return (
            f"{header}\n"
            f"Ожидалось пакетов: {len(self.expected)}, не найдено: {len(self.missing)}\n"
            f"Отсутствуют в Python-окружении:\n{diff_lines}"
        )


@dataclass(frozen=True)
class ModuleRestriction:
    """Декларативные ограничения песочницы для конкретного пакета из YAML-политики."""

    allowed_submodules: frozenset[str] | None = None
    allowed_attrs: frozenset[str] | None = None
    blocked_attrs: frozenset[str] = frozenset()


@dataclass(frozen=True)
class LibraryPolicy:
    """Кэшируемое представление политики библиотек из YAML."""

    path: Path
    base: frozenset[str]
    roles: Mapping[str, frozenset[str]]
    module_restrictions: Mapping[str, ModuleRestriction] = MappingProxyType({})

    def role_extra(self, role: str) -> frozenset[str]:
        if role not in self.roles:
            available = ", ".join(sorted(self.roles))
            raise ValueError(f"Неизвестная роль политики библиотек '{role}' (доступны: {available})")
        return self.roles[role]

    def role_allowed(self, role: str) -> frozenset[str]:
        return self.base | self.role_extra(role)


def _normalize_package_list(raw: object, section: str, path: Path) -> frozenset[str]:
    if not isinstance(raw, list) or not all(isinstance(item, str) and item.strip() for item in raw):
        raise ValueError(f"Некорректная секция '{section}' в {path}: ожидается список непустых строк")
    return frozenset(item.strip() for item in raw)


def _parse_module_restrictions(raw: object, path: Path) -> Mapping[str, ModuleRestriction]:
    if raw is None:
        return MappingProxyType({})
    if not isinstance(raw, dict):
        raise ValueError(f"Некорректная секция 'module_restrictions' в {path}: ожидается словарь")
    restrictions: dict[str, ModuleRestriction] = {}
    for module_name, cfg in raw.items():
        if not isinstance(module_name, str) or not module_name.strip() or not isinstance(cfg, dict):
            raise ValueError(f"Некорректная запись в 'module_restrictions' ({path}): {module_name!r}")
        key = module_name.strip()
        allowed_submodules: frozenset[str] | None = None
        if "allowed_submodules" in cfg:
            allowed_submodules = _normalize_package_list(
                cfg["allowed_submodules"], f"module_restrictions.{key}.allowed_submodules", path
            )
        allowed_attrs: frozenset[str] | None = None
        if "allowed_attrs" in cfg:
            allowed_attrs = _normalize_package_list(
                cfg["allowed_attrs"], f"module_restrictions.{key}.allowed_attrs", path
            )
        blocked_attrs: frozenset[str] = frozenset()
        if "blocked_attrs" in cfg:
            blocked_attrs = _normalize_package_list(
                cfg["blocked_attrs"], f"module_restrictions.{key}.blocked_attrs", path
            )
        restrictions[key] = ModuleRestriction(
            allowed_submodules=allowed_submodules,
            allowed_attrs=allowed_attrs,
            blocked_attrs=blocked_attrs,
        )
    return MappingProxyType(restrictions)


def resolve_policy_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path).resolve()
    env_path = os.getenv(POLICY_ENV_VAR)
    if env_path:
        return Path(env_path).resolve()
    return DEFAULT_POLICY_PATH.resolve()


@lru_cache(maxsize=16)
def _load_policy_cached(resolved_path: Path) -> LibraryPolicy:
    if not resolved_path.is_file():
        raise FileNotFoundError(f"Файл политики библиотек не найден: {resolved_path}")
    data = yaml.safe_load(resolved_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Некорректный YAML политики библиотек {resolved_path}: ожидается отображение верхнего уровня")
    base = _normalize_package_list(data.get("base"), "base", resolved_path)
    if not base:
        raise ValueError(f"Секция 'base' в {resolved_path} не может быть пустой")
    raw_roles = data.get("roles")
    if not isinstance(raw_roles, dict):
        raise ValueError(f"Некорректная секция 'roles' в {resolved_path}: ожидается словарь ролей")
    roles = {
        str(role_name): _normalize_package_list(pkgs, f"roles.{role_name}", resolved_path)
        for role_name, pkgs in raw_roles.items()
    }
    module_restrictions = _parse_module_restrictions(data.get("module_restrictions"), resolved_path)
    return LibraryPolicy(
        path=resolved_path,
        base=base,
        roles=MappingProxyType(roles),
        module_restrictions=module_restrictions,
    )


def load_library_policy(path: str | Path | None = None) -> LibraryPolicy:
    """Загружает политику библиотек из YAML с кэшированием через lru_cache."""
    return _load_policy_cached(resolve_policy_path(path))


def clear_library_policy_cache() -> None:
    """Очищает кэш политики библиотек (для тестов и перезагрузки)."""
    _load_policy_cached.cache_clear()


def find_missing_packages(packages: Iterable[str]) -> list[str]:
    """Возвращает отсортированный список пакетов, которых нет в текущем Python-окружении."""
    missing: list[str] = []
    for raw_name in sorted({name.strip() for name in packages if name and name.strip()}):
        root_name = raw_name.partition(".")[0]
        try:
            found = importlib.util.find_spec(root_name) is not None
        except (ImportError, ValueError, ModuleNotFoundError):
            found = False
        if not found:
            missing.append(raw_name)
    return missing


def ensure_packages_installed(packages: Iterable[str], *, context: str | None = None) -> None:
    """Проверяет наличие всех пакетов в Python-окружении; при нехватке поднимает MissingPolicyPackagesError с диффом."""
    expected = sorted({name.strip() for name in packages if name and name.strip()})
    missing = find_missing_packages(expected)
    if missing:
        raise MissingPolicyPackagesError(missing, expected=expected, context=context)
