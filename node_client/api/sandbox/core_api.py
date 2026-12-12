from typing import Any

from node_client.api.sandbox.script_runner import TemplateScript, invoke_script
from node_client.config import env


async def call_core_api(script, *args, custom_params: dict | None = None) -> Any:
    """Вызывает скрипт шаблона с настройками операции ядра."""
    params = {"command_timeout": env.command_timeout, **(custom_params or {})}
    if isinstance(script, TemplateScript):
        return await script.call_core((*args, params), args[-1])
    return await invoke_script(script, *args, params)
