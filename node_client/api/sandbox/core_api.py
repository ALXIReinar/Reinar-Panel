from inspect import iscoroutine
from typing import Any

from node_client.config import env


async def call_core_api(script, *args, custom_params: dict | None = None) -> Any:
    """Вызывает скрипт шаблона с настройками операции ядра."""
    params = {"command_timeout": env.command_timeout, **(custom_params or {})}
    result = script(*args, params)
    if iscoroutine(result):
        return await result
    return result
