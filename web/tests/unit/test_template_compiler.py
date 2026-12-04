import pytest

from web.api.sandbox.hot_reload_executor import HotReloadExecutor


def test_web_converter_loads_library_declared_by_template():
    """Админка подгружает зависимость конвертера из метаданных шаблона."""
    script = """
from decimal import Decimal
def config2json(raw):
    return {"number": str(Decimal(raw))}
"""
    converter = HotReloadExecutor.get_compiled_func(script, "config2json", "decimal")

    assert converter("1.20") == {"number": "1.20"}


def test_web_converter_checks_syntax_before_import(monkeypatch):
    """Ошибочный скрипт отклоняется до загрузки объявленной зависимости."""
    imported = []
    monkeypatch.setattr("web.api.sandbox.hot_reload_executor.importlib.import_module", imported.append)

    with pytest.raises(SyntaxError):
        HotReloadExecutor.get_compiled_func("def config2json(", "config2json", "decimal")

    assert imported == []
