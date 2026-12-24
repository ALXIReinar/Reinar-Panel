import orjson
from flatten_json import flatten

from template_runner.core.client import TemplateClient
from template_runner.core.link import render_link


async def generate_config_link_from_raw_content(
    raw_config_content: str,
    url_template: str,
    config2json_script: str | None = None,
    conf_converter_libs: str | None = None,
    *,
    runner: TemplateClient | None = None,
    script_deadline: float = 3.0,
) -> str:
    """Генерирует config_link из сырого содержимого конфиг-файла"""

    # 1. Конвертируем raw content в JSON dict
    if config2json_script is None:
        # Если скрипт не указан - это уже JSON
        config_dict = orjson.loads(raw_config_content)
    else:
        # Используем кастомный конвертер из шаблона
        if runner is None:
            raise RuntimeError("Исполнитель шаблонов не подключён")
        config_dict = await runner.run(
            config2json_script,
            'config2json',
            [raw_config_content],
            libraries=conf_converter_libs,
            deadline_seconds=script_deadline,
        )
        if not isinstance(config_dict, dict):
            raise ValueError("Конвертер должен вернуть объект JSON")

    # 2. Делаем все ключи плоскими (nested.key.path -> nested___key___path); None -> ""
    flat_config = {k: ('' if v is None else v) for k, v in flatten(config_dict, separator='___').items()}

    return render_link(url_template, flat_config)
