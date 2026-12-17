import ast
import asyncio
import importlib
import json
import math
import re
from collections import defaultdict
from collections.abc import Callable
from typing import Any

import flatten_json
import jmespath
import orjson

from template_runner.core.protocol import BASE_ALLOWED_PACKAGES
from template_runner.runtime.ast_validator import CodeSandboxValidator

# Принудительная очистка кэша - для библиотек из шаблонов-скриптов
importlib.invalidate_caches()


class TemplateCompiler:
    """Компиляция функций шаблона в изолированном окружении."""

    allowed_packages = set(BASE_ALLOWED_PACKAGES)

    base_globals = {
        # Доступные модули по умолчанию
        "json": json,
        "asyncio": asyncio,
        "orjson": orjson,
        "re": re,
        "math": math,
        "defaultdict": defaultdict,
        "jmespath": jmespath,
        "flatten_json": flatten_json,
    }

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
        libraries = [name.strip() for name in (lib_names or '').split(',') if name.strip()]

        # Shallow copy предотвращает загрязнение базового скоупа между запусками
        g_scope = cls.base_globals.copy()
        g_scope["__builtins__"] = cls.safe_builtins.copy()
        inner_allowed_packages = cls.allowed_packages.copy()

        # Добавляем объявленные библиотеки в g_scope, чтобы были доступны без явного import
        for lib in libraries:
            g_scope[lib] = importlib.import_module(lib)
            inner_allowed_packages.add(lib.split('.')[0])

        # Подменяем __import__ на ограниченную версию
        g_scope['__builtins__']['__import__'] = cls._create_restricted_import(inner_allowed_packages)
        return g_scope

    @classmethod
    def _create_restricted_import(cls, allowed_libs: set[str]):
        """Создает безопасную функцию __import__, разрешающую импорт только из allowed_libs."""

        def restricted_import(name, globals=None, locals=None, fromlist=(), level=0):
            root_package = name.split('.')[0]
            if root_package not in allowed_libs:
                raise ImportError(f"Импорт модуля '{name}' запрещен в песочнице.")
            return __import__(name, globals, locals, fromlist, level)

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
