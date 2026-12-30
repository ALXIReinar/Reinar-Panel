"""Однократная подстановка плоских ключей. Аргументы выдачи остаются в тексте."""

import re

MAX_LENGTH = 65536
_MARKER = re.compile(r'{{\s*(\w+)\s*}}|{{|}}|{%|%}|{#|#}')


class LinkTemplateError(ValueError):
    """Ошибка в заготовке ссылки без содержимого конфига."""


def render_link(template: str, values: dict) -> str:
    if len(template) > MAX_LENGTH:
        raise LinkTemplateError('Слишком длинный URL-шаблон')
    size = 0
    offset = 0
    parts: list[str] = []
    for match in _MARKER.finditer(template):
        key = match[1]
        if key is None:
            raise LinkTemplateError('В URL-шаблоне разрешена только подстановка {{ключ}}')
        value = values.get(key, '')
        if isinstance(value, (dict, list)):
            raise LinkTemplateError('Для подстановки требуется скалярное значение')
        text = '' if value is None else str(value)
        size += match.start() - offset + len(text)
        if size > MAX_LENGTH:
            raise LinkTemplateError('Слишком длинная конфиг-ссылка')
        parts.extend((template[offset : match.start()], text))
        offset = match.end()
    if size + len(template) - offset > MAX_LENGTH:
        raise LinkTemplateError('Слишком длинная конфиг-ссылка')
    parts.append(template[offset:])
    return ''.join(parts)
